"""BiomedBERT Phase 1 runner (protocol docs/validation/protocols/biomedbert-phase1-v1.json): frozen encoder, cached
features, small task heads, selection on the development split, a budget ledger, and a once-only held-out pass.

Nothing here touches sealed data: development entry points take documents from ml_training.biomed_corpora, which refuses
sealed files. ``evaluate_held_out`` is the only path that scores held-out documents; it needs the frozen-candidate record
and writes a marker that blocks a second pass.
"""
from __future__ import annotations

import hashlib
import json
import random
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import torch
from torch import nn
from torch.nn.functional import cross_entropy

from ml_training.biomed_corpora import Document, Span
from ml_training.clinical_bert import _tokens, _windows

IGNORE = -100
SEED = 20261126
CANDIDATES = ({"head": "linear", "learning_rate": 1e-3}, {"head": "linear", "learning_rate": 3e-4},
              {"head": "mlp-256-dropout-0.1", "learning_rate": 1e-3}, {"head": "mlp-256-dropout-0.1", "learning_rate": 3e-4})
BUDGET_SECONDS = 4 * 3600


class BudgetExceeded(RuntimeError):
    pass


class Ledger:
    """Cumulative CPU-training wall-clock across every Phase 1 step, persisted so separate runs add up."""

    def __init__(self, path: Path, budget_seconds: float = BUDGET_SECONDS):
        self.path, self.budget = path, budget_seconds
        self.entries = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []

    @property
    def used(self) -> float:
        return sum(entry["seconds"] for entry in self.entries)

    def check(self) -> None:
        if self.used >= self.budget:
            raise BudgetExceeded(f"Phase 1 budget reached: {self.used:.0f} s of {self.budget:.0f} s")

    def record(self, step: str, seconds: float) -> None:
        self.entries.append({"step": step, "seconds": round(seconds, 1),
                             "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.entries, indent=2) + "\n", encoding="utf-8")


@dataclass
class Encoded:
    document: Document
    offsets: list[tuple[int, int]]
    features: torch.Tensor  # (tokens, hidden), float16 to halve the cache


CLINICAL_PAGE_LIMIT = 32_768


def document_tokens(tokenizer, text: str):
    """Whole-document WordPiece tokenisation exactly as registered: fast tokenizer, no special tokens, code-point
    offsets, no truncation.

    Documents of at most 32,768 characters go through ``clinical_bert._tokens`` unchanged, so every result produced
    before 27 Nov 2026 (NCBI Disease, BC5CDR: abstracts) is reproduced by construction. That function's
    32,768-character cap guards clinical report pages and is not part of the Phase 1 protocol. BioScope full papers
    are longer (up to about 70,000 characters), so longer documents get the identical tokenizer call without the cap.
    Added after the first bioscope-cues attempt stopped on that cap while encoding, before any training."""
    if len(text) <= CLINICAL_PAGE_LIMIT:
        return _tokens(tokenizer, text)
    if not tokenizer.is_fast or tokenizer.cls_token_id is None or tokenizer.sep_token_id is None:
        raise ValueError("A fast BERT tokenizer with CLS and SEP tokens is required.")
    encoded = tokenizer(text, add_special_tokens=False, return_offsets_mapping=True, truncation=False, verbose=False)
    if not encoded["input_ids"]:
        raise ValueError("Source document has no tokens.")
    return encoded["input_ids"], encoded["offset_mapping"]


@torch.inference_mode()
def encode(model, tokenizer, documents: list[Document], max_tokens: int = 256) -> list[Encoded]:
    """Frozen-encoder features for every source token; each token is taken from the window that owns it."""
    model.eval()
    encoded = []
    for document in documents:
        ids, offsets = document_tokens(tokenizer, document.text)
        rows = []
        for window, local, _ in _windows(ids, tokenizer, max_tokens):
            rows.append(model(input_ids=window).last_hidden_state[0, 1:-1][local])
        encoded.append(Encoded(document, offsets, torch.cat(rows).to(torch.float16)))
    return encoded


def bio_targets(item: Encoded, tags: tuple[str, ...]) -> tuple[torch.Tensor, dict]:
    """BIO targets; tokens of a gold span that does not fall on token boundaries are ignored in the loss (protocol)."""
    target = torch.zeros(len(item.offsets), dtype=torch.long)
    counts = {"misaligned": 0, "overlapping": 0}
    taken = torch.zeros(len(item.offsets), dtype=torch.bool)
    for span in sorted(item.document.spans, key=lambda s: (s.start, -(s.end - s.start))):
        tokens = [i for i, (left, right) in enumerate(item.offsets) if left < span.end and right > span.start]
        if not tokens:
            counts["misaligned"] += 1
            continue
        if item.offsets[tokens[0]][0] != span.start or item.offsets[tokens[-1]][1] != span.end:
            counts["misaligned"] += 1
            target[tokens] = IGNORE
            continue
        if taken[tokens].any():
            counts["overlapping"] += 1  # the longer span, sorted first, keeps the tokens
            continue
        target[tokens] = tags.index(f"I:{span.label}")
        target[tokens[0]] = tags.index(f"B:{span.label}")
        taken[tokens] = True
    return target, counts


def make_head(kind: str, inputs: int, outputs: int) -> nn.Module:
    if kind == "linear":
        return nn.Linear(inputs, outputs)
    if kind == "mlp-256-dropout-0.1":
        return nn.Sequential(nn.Linear(inputs, 256), nn.GELU(), nn.Dropout(0.1), nn.Linear(256, outputs))
    raise ValueError(f"Unregistered head {kind}")


def decode(document: Document, offsets: list[tuple[int, int]], tag_ids: list[int], tags: tuple[str, ...]) -> list[Span]:
    spans: list[list[Any]] = []
    current: list[Any] | None = None
    for tag_id, (left, right) in zip(tag_ids, offsets, strict=True):
        tag = tags[tag_id]
        if tag == "O":
            current = None
            continue
        prefix, label = tag.split(":", 1)
        if prefix == "I" and current is not None and current[2] == label:
            current[1] = right
            continue
        if prefix == "I":
            current = None
            continue
        current = [left, right, label]
        spans.append(current)
    return [Span(start, end, label) for start, end, label in spans]


def span_scores(gold: list[list[Span]], predicted: list[list[Span]], labels: tuple[str, ...]) -> dict:
    """Exact-match (start, end, label) precision, recall and F1, micro and per label. None when undefined, never 0."""
    def prf(tp, fp, fn):
        precision = tp / (tp + fp) if tp + fp else None
        recall = tp / (tp + fn) if tp + fn else None
        f1 = (2 * tp / (2 * tp + fp + fn)) if (2 * tp + fp + fn) else None
        return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1}

    result, totals = {}, [0, 0, 0]
    for label in labels:
        tp = fp = fn = 0
        for gold_spans, predicted_spans in zip(gold, predicted, strict=True):
            g = {(s.start, s.end) for s in gold_spans if s.label == label}
            p = {(s.start, s.end) for s in predicted_spans if s.label == label}
            tp, fp, fn = tp + len(g & p), fp + len(p - g), fn + len(g - p)
        result[label] = prf(tp, fp, fn)
        totals = [totals[0] + tp, totals[1] + fp, totals[2] + fn]
    result["micro"] = prf(*totals)
    return result


def bootstrap_f1(gold, predicted, labels, resamples: int = 2000, seed: int = SEED) -> dict:
    """95% percentile interval of micro F1, resampling documents with replacement."""
    rng = random.Random(seed)
    n = len(gold)
    values = []
    for _ in range(resamples):
        picks = [rng.randrange(n) for _ in range(n)]
        f1 = span_scores([gold[i] for i in picks], [predicted[i] for i in picks], labels)["micro"]["f1"]
        if f1 is not None:
            values.append(f1)
    if not values:
        return {"status": "NOT_ESTIMABLE"}
    values.sort()
    return {"status": "COMPUTED", "low": values[int(0.025 * len(values))], "high": values[int(0.975 * len(values)) - 1],
            "resamples": resamples, "unit": "document", "seed": seed}


def train_candidate(train: list[Encoded], selection: list[Encoded], tags: tuple[str, ...], labels: tuple[str, ...],
                    candidate: dict, ledger: Ledger, *, max_epochs: int = 30, patience: int = 5, batch_size: int = 32):
    torch.manual_seed(SEED)
    order_rng = random.Random(SEED)
    hidden = train[0].features.shape[1]
    head = make_head(candidate["head"], hidden, len(tags))
    optimizer = torch.optim.AdamW(head.parameters(), lr=candidate["learning_rate"], weight_decay=0.01)
    targets = [bio_targets(item, tags)[0] for item in train]
    best: dict[str, Any] = {"f1": None, "epoch": 0, "state": None}
    history = []
    for epoch in range(1, max_epochs + 1):
        ledger.check()
        started = time.monotonic()
        head.train()
        order = list(range(len(train)))
        order_rng.shuffle(order)
        losses = []
        for begin in range(0, len(order), batch_size):
            chosen = order[begin:begin + batch_size]
            features = torch.cat([train[i].features for i in chosen]).float()
            labels_ = torch.cat([targets[i] for i in chosen])
            loss = cross_entropy(head(features), labels_, ignore_index=IGNORE)
            if not torch.isfinite(loss):
                raise FloatingPointError(f"Non-finite loss for {candidate}")
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        f1 = span_scores([item.document.spans for item in selection], predict(head, selection, tags), labels)["micro"]["f1"]
        ledger.record(f"train {candidate['head']} lr={candidate['learning_rate']} epoch {epoch}", time.monotonic() - started)
        history.append({"epoch": epoch, "loss": sum(losses) / len(losses), "selection_micro_f1": f1})
        if f1 is not None and (best["f1"] is None or f1 > best["f1"]):
            best = {"f1": f1, "epoch": epoch, "state": {k: v.detach().clone() for k, v in head.state_dict().items()}}
        elif epoch - best["epoch"] >= patience:
            break
    if best["state"] is not None:
        head.load_state_dict(best["state"])
    return head, {"candidate": candidate, "best_epoch": best["epoch"], "selection_micro_f1": best["f1"], "history": history}


@torch.inference_mode()
def predict(head: nn.Module, items: list[Encoded], tags: tuple[str, ...]) -> list[list[Span]]:
    head.eval()
    return [decode(item.document, item.offsets, head(item.features.float()).argmax(dim=-1).tolist(), tags) for item in items]


def tags_for(labels: tuple[str, ...]) -> tuple[str, ...]:
    return ("O", *(f"{prefix}:{label}" for label in labels for prefix in ("B", "I")))


def head_sha256(head: nn.Module) -> str:
    digest = hashlib.sha256()
    for key, value in sorted(head.state_dict().items()):
        digest.update(key.encode())
        digest.update(value.detach().cpu().contiguous().numpy().tobytes())
    return digest.hexdigest()


def select(results: list[dict], metric: str = "selection_micro_f1") -> int:
    """Highest selection score (micro F1; PCS for bioscope-scope); ties go to the earlier registered candidate."""
    scored = [(r[metric], -i) for i, r in enumerate(results) if r.get(metric) is not None]
    if not scored:
        raise ValueError("No candidate produced a selection score")
    return -max(scored)[1]


def write_freeze_record(directory: Path, task_id: str, protocol_sha256: str, result: dict, head: nn.Module) -> dict:
    """Written before any held-out document is opened for this task."""
    directory.mkdir(parents=True, exist_ok=True)
    weights = directory / "frozen-head.pt"
    torch.save(head.state_dict(), weights)
    record = {"task_id": task_id, "protocol_sha256": protocol_sha256, "candidate": result["candidate"],
              "best_epoch": result["best_epoch"],
              "selection_score": {key: result[key] for key in ("selection_micro_f1", "selection_pcs") if key in result},
              "head_state_sha256": head_sha256(head), "weights_file_sha256": hashlib.sha256(weights.read_bytes()).hexdigest(),
              "frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    path = directory / "frozen-candidate.json"
    if path.exists():
        raise FileExistsError(f"{path} already exists: a frozen candidate is never replaced")
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return record


def verify_data_files(corpus_root: Path, expected_sha256: dict[str, str], *, include_sealed: bool = False) -> dict[str, str]:
    """Re-hash every corpus file the protocol pins; any difference stops the run before training. Sealed files are only
    hashed here when the held-out step asks for it, and never opened for reading otherwise."""
    checked = {}
    for relative, expected in expected_sha256.items():
        if "/sealed/" in f"/{relative}" and not include_sealed:
            continue
        path = corpus_root / relative
        actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        if actual != expected:
            raise ValueError(f"DATA_HASH_MISMATCH: {relative}")
        checked[relative] = actual
    return checked


CACHE_SCHEMA = "medtwin.biomedbert-feature-cache.v1"


def save_cache(path: Path, items: list[Encoded], *, encoder_sha256: str, data_sha256: dict[str, str]) -> dict:
    """Persist features with the encoder and dataset hashes they came from; the manifest pins the cache file's SHA-256."""
    payload = {"schema": CACHE_SCHEMA, "encoder_sha256": encoder_sha256, "data_sha256": dict(data_sha256),
               "documents": [{"document_id": item.document.document_id, "offsets": [list(pair) for pair in item.offsets],
                              "features": item.features} for item in items]}
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    torch.save(payload, temporary)
    temporary.replace(path)
    manifest = {"schema": CACHE_SCHEMA, "cache_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "encoder_sha256": encoder_sha256, "data_sha256": dict(data_sha256), "documents": len(items)}
    path.with_suffix(".manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest


def load_cache(path: Path, documents: list[Document], *, encoder_sha256: str, data_sha256: dict[str, str]) -> list[Encoded]:
    """Refuse a cache whose bytes, encoder, dataset files or document list differ from what is expected now."""
    manifest = json.loads(path.with_suffix(".manifest.json").read_text(encoding="utf-8"))
    if hashlib.sha256(path.read_bytes()).hexdigest() != manifest["cache_sha256"]:
        raise ValueError("FEATURE_CACHE_CHANGED")
    if manifest["encoder_sha256"] != encoder_sha256:
        raise ValueError("FEATURE_CACHE_ENCODER_MISMATCH")
    if manifest["data_sha256"] != data_sha256:
        raise ValueError("FEATURE_CACHE_DATA_MISMATCH")
    payload = torch.load(path, map_location="cpu", weights_only=True)
    by_id = {document.document_id: document for document in documents}
    if [entry["document_id"] for entry in payload["documents"]] != [document.document_id for document in documents]:
        raise ValueError("FEATURE_CACHE_DOCUMENTS_MISMATCH")
    return [Encoded(by_id[entry["document_id"]], [tuple(pair) for pair in entry["offsets"]], entry["features"])
            for entry in payload["documents"]]


@dataclass
class ScopeExample:
    document_id: str
    cue: Span
    tokens: list[int]          # token indices of the cue's sentence
    features: torch.Tensor     # (tokens, hidden)
    cue_vector: torch.Tensor   # mean of the cue's token features
    labels: torch.Tensor       # 1 = inside the cue's gold scope


def scope_examples(item: Encoded) -> tuple[list[ScopeExample], dict]:
    """One example per gold cue that has a scope (protocol: scope is resolved for gold cues)."""
    examples, counts = [], {"cues_without_scope": 0, "cue_outside_sentence": 0}
    document = item.document
    for cue, scope in document.cue_scopes:
        if scope is None:
            counts["cues_without_scope"] += 1
            continue
        sentence = next((s for s in document.sentences if s[0] <= cue.start and cue.end <= s[1]), None)
        tokens = [i for i, (left, right) in enumerate(item.offsets) if sentence and left >= sentence[0] and right <= sentence[1]]
        cue_tokens = [i for i in tokens if item.offsets[i][0] < cue.end and item.offsets[i][1] > cue.start]
        if not tokens or not cue_tokens:
            counts["cue_outside_sentence"] += 1
            continue
        labels = torch.tensor([int(scope[0] <= item.offsets[i][0] and item.offsets[i][1] <= scope[1]) for i in tokens])
        examples.append(ScopeExample(document.document_id, cue, tokens, item.features[tokens].float(),
                                     item.features[cue_tokens].float().mean(dim=0), labels))
    return examples, counts


def scope_inputs(example: ScopeExample) -> torch.Tensor:
    cue = example.cue_vector.expand_as(example.features)
    return torch.cat([example.features, cue, example.features * cue], dim=1)


def scope_scores(examples: list[ScopeExample], predicted: list[torch.Tensor]) -> dict:
    """Token-level in-scope precision, recall, F1 and the share of cues whose whole scope is exactly right (PCS)."""
    tp = fp = fn = exact = 0
    for example, prediction in zip(examples, predicted, strict=True):
        gold = example.labels.bool()
        guess = prediction.bool()
        tp += int((gold & guess).sum())
        fp += int((~gold & guess).sum())
        fn += int((gold & ~guess).sum())
        exact += int(torch.equal(gold, guess))
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    f1 = 2 * tp / (2 * tp + fp + fn) if (2 * tp + fp + fn) else None
    return {"tp": tp, "fp": fp, "fn": fn, "precision": precision, "recall": recall, "f1": f1,
            "pcs": exact / len(examples) if examples else None, "cues": len(examples)}


@torch.inference_mode()
def predict_scopes(head: nn.Module, examples: list[ScopeExample]) -> list[torch.Tensor]:
    head.eval()
    return [head(scope_inputs(example)).argmax(dim=-1) for example in examples]


def train_scope_candidate(train: list[ScopeExample], selection: list[ScopeExample], candidate: dict, ledger: Ledger, *,
                          max_epochs: int = 30, patience: int = 5, batch_size: int = 32):
    """Same recipe as the span heads; selection on PCS (protocol), the earlier epoch kept on ties."""
    torch.manual_seed(SEED)
    order_rng = random.Random(SEED)
    head = make_head(candidate["head"], 3 * train[0].features.shape[1], 2)
    optimizer = torch.optim.AdamW(head.parameters(), lr=candidate["learning_rate"], weight_decay=0.01)
    best: dict[str, Any] = {"pcs": None, "epoch": 0, "state": None}
    history = []
    for epoch in range(1, max_epochs + 1):
        ledger.check()
        started = time.monotonic()
        head.train()
        order = list(range(len(train)))
        order_rng.shuffle(order)
        losses = []
        for begin in range(0, len(order), batch_size):
            chosen = [train[i] for i in order[begin:begin + batch_size]]
            loss = cross_entropy(head(torch.cat([scope_inputs(e) for e in chosen])), torch.cat([e.labels for e in chosen]))
            if not torch.isfinite(loss):
                raise FloatingPointError(f"Non-finite loss for {candidate}")
            optimizer.zero_grad()
            loss.backward()
            optimizer.step()
            losses.append(loss.item())
        pcs = scope_scores(selection, predict_scopes(head, selection))["pcs"]
        ledger.record(f"scope {candidate['head']} lr={candidate['learning_rate']} epoch {epoch}", time.monotonic() - started)
        history.append({"epoch": epoch, "loss": sum(losses) / len(losses), "selection_pcs": pcs})
        if pcs is not None and (best["pcs"] is None or pcs > best["pcs"]):
            best = {"pcs": pcs, "epoch": epoch, "state": {k: v.detach().clone() for k, v in head.state_dict().items()}}
        elif epoch - best["epoch"] >= patience:
            break
    if best["state"] is not None:
        head.load_state_dict(best["state"])
    return head, {"candidate": candidate, "best_epoch": best["epoch"], "selection_pcs": best["pcs"], "history": history}


APPROVAL_FILE = "held-out-approval.json"


def _file_sha256(path: Path) -> str | None:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def held_out_refusals(record: dict, approval: dict | None, development_report_sha256: str | None) -> list[str]:
    """Reasons the sealed held-out set may NOT be opened for this frozen candidate (empty list = allowed).

    The approval file is written only after the owner has seen the development report and approved, in chat, this exact
    frozen candidate. It binds the task, the protocol, the frozen head and the development report the owner saw, so an
    approval cannot be carried over to a different candidate or to a report that changed afterwards."""
    if approval is None:
        return ["NO_OWNER_APPROVAL"]
    reasons = [f"APPROVAL_{key.upper()}_MISMATCH" for key in ("task_id", "protocol_sha256", "head_state_sha256")
               if approval.get(key) != record.get(key)]
    if development_report_sha256 is None or approval.get("development_report_sha256") != development_report_sha256:
        reasons.append("APPROVAL_NOT_FOR_THIS_DEVELOPMENT_REPORT")
    if approval.get("approved_by") != "owner" or not str(approval.get("approval_source", "")).strip():
        reasons.append("APPROVAL_NOT_RECORDED_AS_THE_OWNERS")
    return reasons


def held_out_preflight(directory: Path, head: nn.Module) -> dict:
    """Every check that must pass BEFORE a sealed file is read. Writes nothing."""
    record = json.loads((directory / "frozen-candidate.json").read_text(encoding="utf-8"))
    if head_sha256(head) != record["head_state_sha256"]:
        raise ValueError("The head to evaluate is not the frozen candidate")
    approval_path = directory / APPROVAL_FILE
    approval = json.loads(approval_path.read_text(encoding="utf-8")) if approval_path.is_file() else None
    refusals = held_out_refusals(record, approval, _file_sha256(directory / "development-report.json"))
    if refusals:
        raise PermissionError(f"HELD_OUT_NOT_APPROVED: {refusals}")
    marker = directory / "held-out-started.json"
    if marker.exists():
        raise PermissionError(f"{marker} exists: the held-out set was already opened for this frozen candidate")
    return record


def _begin_held_out(directory: Path, head: nn.Module) -> dict:
    record = held_out_preflight(directory, head)
    (directory / "held-out-started.json").write_text(json.dumps({
        "started_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "approval_sha256": _file_sha256(directory / APPROVAL_FILE)}) + "\n", encoding="utf-8")
    return record


def boundary_analysis(gold: list[list[Span]], predicted: list[list[Span]], labels: tuple[str, ...]) -> dict:
    """Each gold span is EXACT (same start, end, label), BOUNDARY (same label, overlapping, different extent), TYPE
    (overlapping a prediction of another label only) or MISSED; each prediction overlapping no gold span is SPURIOUS."""
    def overlaps(a, b):
        return a.start < b.end and b.start < a.end

    rows = {label: {"gold": 0, "exact": 0, "boundary": 0, "type": 0, "missed": 0, "spurious": 0} for label in labels}
    for gold_spans, predicted_spans in zip(gold, predicted, strict=True):
        exact = {(p.start, p.end, p.label) for p in predicted_spans}
        for g in gold_spans:
            row = rows[g.label]
            row["gold"] += 1
            if (g.start, g.end, g.label) in exact:
                row["exact"] += 1
            elif any(overlaps(g, p) and p.label == g.label for p in predicted_spans):
                row["boundary"] += 1
            elif any(overlaps(g, p) for p in predicted_spans):
                row["type"] += 1
            else:
                row["missed"] += 1
        for p in predicted_spans:
            if p.label in rows and not any(overlaps(p, g) for g in gold_spans):
                rows[p.label]["spurious"] += 1
    total = {key: sum(row[key] for row in rows.values()) for key in ("gold", "exact", "boundary", "type", "missed", "spurious")}
    return {**rows, "all": total}


def span_confusion(gold: list[list[Span]], predicted: list[list[Span]], labels: tuple[str, ...]) -> dict:
    """Span-level confusion: each gold span against the label of the predicted span overlapping it most ("MISSED" if
    none); each predicted span overlapping no gold span is counted under gold "NONE"."""
    def overlap(a, b):
        return max(0, min(a.end, b.end) - max(a.start, b.start))

    columns = (*labels, "MISSED")
    matrix = {row: {column: 0 for column in columns} for row in (*labels, "NONE")}
    for gold_spans, predicted_spans in zip(gold, predicted, strict=True):
        for g in gold_spans:
            best = max(predicted_spans, key=lambda p: overlap(g, p), default=None)
            column = best.label if best is not None and overlap(g, best) > 0 and best.label in labels else "MISSED"
            matrix[g.label][column] += 1
        for p in predicted_spans:
            if p.label in labels and not any(overlap(p, g) > 0 for g in gold_spans):
                matrix["NONE"][p.label] += 1
    return matrix


def descriptive_spans(gold: list[list[Span]], predicted: list[list[Span]], labels: tuple[str, ...]) -> dict:
    """Additional descriptive analyses (not registered metrics): support, macro averages over labels (None when any
    label's value is undefined), boundary breakdown and span confusion."""
    scores = span_scores(gold, predicted, labels)
    macro = {}
    for key in ("precision", "recall", "f1"):
        values = [scores[label][key] for label in labels]
        macro[key] = None if any(v is None for v in values) else sum(values) / len(values)
    return {"label": "DESCRIPTIVE_NOT_REGISTERED",
            "support": {label: scores[label]["tp"] + scores[label]["fn"] for label in labels},
            "predicted": {label: scores[label]["tp"] + scores[label]["fp"] for label in labels},
            "macro": macro, "boundaries": boundary_analysis(gold, predicted, labels),
            "confusion": span_confusion(gold, predicted, labels)}


def bootstrap_scope(examples: list[ScopeExample], predicted: list[torch.Tensor], resamples: int = 2000, seed: int = SEED) -> dict:
    """Registered for bioscope-scope: 95% percentile intervals of token F1 and PCS, resampling documents."""
    by_document: dict[str, list[int]] = {}
    for index, example in enumerate(examples):
        by_document.setdefault(example.document_id, []).append(index)
    documents = sorted(by_document)
    if not documents:
        return {"status": "NOT_ESTIMABLE"}
    rng = random.Random(seed)
    f1s, pcs = [], []
    for _ in range(resamples):
        chosen = [i for _d in range(len(documents)) for i in by_document[documents[rng.randrange(len(documents))]]]
        scores = scope_scores([examples[i] for i in chosen], [predicted[i] for i in chosen])
        if scores["f1"] is not None:
            f1s.append(scores["f1"])
        if scores["pcs"] is not None:
            pcs.append(scores["pcs"])

    def interval(values):
        if not values:
            return {"status": "NOT_ESTIMABLE"}
        values.sort()
        return {"status": "COMPUTED", "low": values[int(0.025 * len(values))], "high": values[int(0.975 * len(values)) - 1]}

    return {"token_f1": interval(f1s), "pcs": interval(pcs), "resamples": resamples, "unit": "document", "seed": seed,
            "documents": len(documents)}


def evaluate_held_out(directory: Path, head: nn.Module, held_out: list[Encoded], tags, labels) -> dict:
    """The once-only held-out pass for span tasks: requires the frozen record, matching weights and the owner's approval
    bound to that candidate; writes a marker first, so a crash still counts as the one opening. The registered fields
    (``scores``, ``micro_f1_ci95``, ``predictions``) are computed as registered; ``descriptive`` is computed in the same
    pass so that no second opening is ever needed for it."""
    record = _begin_held_out(directory, head)
    predicted = predict(head, held_out, tags)
    gold = [item.document.spans for item in held_out]
    report = {"task_id": record["task_id"], "documents": len(held_out), "scores": span_scores(gold, predicted, labels),
              "micro_f1_ci95": bootstrap_f1(gold, predicted, labels),
              "predictions": [[s.__dict__ for s in spans] for spans in predicted],
              "document_ids": [item.document.document_id for item in held_out],
              "descriptive": descriptive_spans(gold, predicted, labels)}
    (directory / "held-out-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


def evaluate_held_out_scope(directory: Path, head: nn.Module, examples: list[ScopeExample], counts: dict | None = None) -> dict:
    """The once-only held-out pass for cue-conditioned scopes, under the same gate as ``evaluate_held_out``. Registered:
    token-level scores, PCS and document-bootstrap 95% intervals; raw per-cue predictions are kept."""
    record = _begin_held_out(directory, head)
    predicted = predict_scopes(head, examples)
    report = {"task_id": record["task_id"], "cues": len(examples), "documents": len({e.document_id for e in examples}),
              "scores": scope_scores(examples, predicted), "ci95": bootstrap_scope(examples, predicted),
              "cue_counts": counts or {},
              "predictions": [{"document_id": e.document_id, "cue": e.cue.__dict__, "tokens": e.tokens,
                               "predicted_in_scope": p.int().tolist(), "gold_in_scope": e.labels.int().tolist()}
                              for e, p in zip(examples, predicted, strict=True)]}
    (directory / "held-out-report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
