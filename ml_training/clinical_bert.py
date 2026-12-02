"""Offline BERT span and context experiments with code-point offsets."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import torch
from torch import nn
from torch.nn.functional import cross_entropy
from transformers import AutoTokenizer, BertModel


CONTEXT = {
    "assertion": ("CERTAIN", "UNCERTAIN", "HYPOTHETICAL"),
    "negation": ("AFFIRMED", "NEGATED"),
    "temporality": ("CURRENT", "HISTORICAL"),
}
LOCAL_BACKBONES = ("bioclinicalbert", "biobert", "biomedbert")
IGNORE = -100


@dataclass(frozen=True)
class Page:
    document_id: str
    patient_id: str
    text: str
    spans: tuple[dict, ...] = ()


def verify_patient_split(training: list[Page], held_out: list[Page]) -> None:
    if not training or not held_out:
        raise ValueError("Training and held-out documents are required.")
    pages = training + held_out
    if len({page.document_id for page in pages}) != len(pages):
        raise ValueError("Document IDs must be unique across splits.")
    if {page.patient_id for page in training} & {page.patient_id for page in held_out}:
        raise ValueError("Patient overlap across splits.")
    if {page.text for page in training} & {page.text for page in held_out}:
        raise ValueError("Identical text occurs across splits.")


class BertClinicalTagger(nn.Module):
    def __init__(self, backbone: BertModel, labels: tuple[str, ...], *, freeze_encoder: bool = True):
        super().__init__()
        if not labels or len(set(labels)) != len(labels):
            raise ValueError("Provide a unique, nonempty entity taxonomy.")
        self.backbone = backbone
        self.tags = ("O", *(f"{prefix}:{label}" for label in labels for prefix in ("B", "I")))
        self.tag_head = nn.Linear(backbone.config.hidden_size, len(self.tags))
        self.context_heads = nn.ModuleDict({
            field: nn.Linear(backbone.config.hidden_size, len(values)) for field, values in CONTEXT.items()
        })
        self.freeze_encoder = freeze_encoder
        self.backbone.requires_grad_(not freeze_encoder)

    def forward(self, ids: torch.Tensor) -> dict[str, torch.Tensor]:
        if self.freeze_encoder:
            self.backbone.eval()
        features = self.backbone(input_ids=ids).last_hidden_state[0, 1:-1]
        return {"tag": self.tag_head(features), **{key: head(features) for key, head in self.context_heads.items()}}


def load_local_backbone(path: Path) -> tuple[BertModel, object]:
    """Load a pre-reviewed local BERT bundle. The caller authorizes its exact bytes."""
    if not path.is_dir():
        raise ValueError("A local model directory is required.")
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True, use_fast=True, trust_remote_code=False)
    model, info = BertModel.from_pretrained(path, local_files_only=True, use_safetensors=True,
                                           add_pooling_layer=False, output_loading_info=True)
    if any(info.get(key) for key in ("missing_keys", "mismatched_keys", "error_msgs")):
        raise ValueError("Local weights must supply the full BERT encoder.")
    return model, tokenizer


def _tokens(tokenizer, text: str):
    if not tokenizer.is_fast or tokenizer.cls_token_id is None or tokenizer.sep_token_id is None:
        raise ValueError("A fast BERT tokenizer with CLS and SEP tokens is required.")
    if not text.strip() or len(text) > 32_768:
        raise ValueError("A nonempty source page of at most 32768 characters is required.")
    encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, truncation=False, verbose=False)
    if not encoded["input_ids"]:
        raise ValueError("Source page has no tokens.")
    return encoded["input_ids"], encoded["offset_mapping"]


def _windows(ids, tokenizer, max_tokens):
    budget = max_tokens - 2
    if budget < 8:
        raise ValueError("Window must allow at least eight source tokens.")
    flank = budget // 4
    owned = budget - 2 * flank
    for start in range(0, len(ids), owned):
        stop = min(start + owned, len(ids))
        first, last = max(0, start - flank), min(len(ids), stop + flank)
        window = torch.tensor([[tokenizer.cls_token_id, *ids[first:last], tokenizer.sep_token_id]])
        yield window, slice(start - first, stop - first), slice(start, stop)


def _targets(page, offsets, tags):
    targets = {"tag": torch.zeros(len(offsets), dtype=torch.long)}
    targets.update({key: torch.full((len(offsets),), IGNORE, dtype=torch.long) for key in CONTEXT})
    for span in page.spans:
        start, end = span["start"], span["end"]
        matches = [i for i, (left, right) in enumerate(offsets) if left < end and right > start]
        if not matches or offsets[matches[0]][0] != start or offsets[matches[-1]][1] != end:
            raise ValueError("A gold span does not align with source token boundaries.")
        if torch.any(targets["tag"][matches] != 0):
            raise ValueError("Overlapping gold spans require a different tagging architecture.")
        label = span["label"]
        targets["tag"][matches] = tags.index(f"I:{label}")
        first = matches[0]
        targets["tag"][first] = tags.index(f"B:{label}")
        for key, values in CONTEXT.items():
            targets[key][first] = values.index(span[key])
    return targets


def fit(model, tokenizer, training: list[Page], *, epochs: int, max_tokens: int = 128, learning_rate: float = 0.003):
    if not training or epochs < 1 or max_tokens > model.backbone.config.max_position_embeddings:
        raise ValueError("Training pages, positive epochs and an encoder-compatible window are required.")
    batches = []
    for page in training:
        ids, offsets = _tokens(tokenizer, page.text)
        targets = _targets(page, offsets, model.tags)
        batches.extend((window, local, {key: value[original] for key, value in targets.items()})
                       for window, local, original in _windows(ids, tokenizer, max_tokens))
    optimizer = torch.optim.AdamW((p for p in model.parameters() if p.requires_grad), lr=learning_rate)
    history = []
    model.train()
    for _ in range(epochs):
        losses = []
        for index in torch.randperm(len(batches)).tolist():
            ids, local, targets = batches[index]
            output = model(ids)
            loss = sum(cross_entropy(logits[local], targets[key], ignore_index=IGNORE)
                       for key, logits in output.items() if (targets[key] != IGNORE).any())
            if not torch.isfinite(loss):
                raise ValueError("Nonfinite BERT training loss.")
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.detach().item())
        history.append(sum(losses) / len(losses))
    return history


@torch.inference_mode()
def predict(model, tokenizer, page: Page, *, max_tokens: int = 128) -> list[dict]:
    if max_tokens > model.backbone.config.max_position_embeddings:
        raise ValueError("Window exceeds encoder position limit.")
    ids, offsets = _tokens(tokenizer, page.text)
    model.eval()
    decisions = {key: [] for key in ("tag", *CONTEXT)}
    for ids_window, local, _ in _windows(ids, tokenizer, max_tokens):
        for key, output in model(ids_window).items():
            decisions[key].extend(output[local].argmax(dim=-1).tolist())
    spans = []
    current = None
    for index, (tag_id, (left, right)) in enumerate(zip(decisions["tag"], offsets, strict=True)):
        tag = model.tags[tag_id]
        if tag == "O":
            current = None
            continue
        prefix, label = tag.split(":", 1)
        if prefix == "I" and current is not None and current["label"] == label:
            current["end"] = right
            continue
        if prefix == "I":
            current = None
            continue
        current = {"document_id": page.document_id, "start": left, "end": right, "label": label}
        current.update({key: values[decisions[key][index]] for key, values in CONTEXT.items()})
        spans.append(current)
    return spans
