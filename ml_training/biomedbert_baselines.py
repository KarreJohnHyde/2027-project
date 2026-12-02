"""Registered comparators for BiomedBERT Phase 1 (protocol biomedbert-phase1-v1): scispaCy en_ner_bc5cdr_md for the
entity tasks and medSpaCy ConText for BioScope cues and scopes. Scored with the same exact-match functions and document
bootstrap as the BiomedBERT heads, on the selection splits (and, at the registered held-out step, once on held-out data).

The tools run in their WSL environments through the batch workers in scripts/nlp_baselines/. Scheme differences are
reported, not adjusted away: ConText cues are phrases ("no evidence of") where BioScope marks a word ("no"), and ConText
scopes start after the cue while BioScope scopes include it. For scope scoring the baseline scope is therefore the cue
phrase plus ConText's scope window, a mapping fixed before any score was seen. ConText has no rule for most literature
speculation wording ("suggest", "may"), so its cue recall there is expected to be low; that is the comparator as it is.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import torch

from ml_training.biomed_corpora import Document, Span
from ml_training.biomedbert_phase1 import Encoded, ScopeExample, document_tokens, scope_examples

WORKERS = Path(__file__).resolve().parents[1] / "scripts" / "nlp_baselines"
NLP_PYTHON = os.getenv("MEDTWIN_NLP_PYTHON", "~/.medtwin/venv-nlp/bin/python")
CLINICAL_PYTHON = os.getenv("MEDTWIN_CLINICAL_PYTHON", "~/.medtwin/venv-clinical/bin/python")
CONTEXT_CUES = {"NEGATED_EXISTENCE": "NEGATION_CUE", "POSSIBLE_EXISTENCE": "SPECULATION_CUE"}


def _wsl(python: str, worker: str, payload: dict, timeout: int = 1800) -> dict:
    script = f"/mnt/{str(WORKERS)[0].lower()}/{WORKERS.as_posix()[3:]}/{worker}"
    shell_python = '"$HOME"/' + python[2:] if python.startswith("~/") else python
    command = ["wsl.exe", "-d", os.getenv("MEDTWIN_WSL_DISTRO", "Ubuntu"), "--", "bash", "-lc", f"{shell_python} {script}"]
    done = subprocess.run(command, input=json.dumps(payload).encode("utf-8"), capture_output=True, timeout=timeout)
    if done.returncode != 0:
        raise RuntimeError(f"{worker} exited with {done.returncode}")  # stderr can quote input text: not echoed
    return json.loads(done.stdout.decode("utf-8"))


def scispacy_spans(reply: dict, documents: list[Document], labels: tuple[str, ...]) -> list[list[Span]]:
    by_id = {item["id"]: item["entities"] for item in reply["documents"]}
    return [sorted((Span(e["start"], e["end"], e["label"]) for e in by_id[d.document_id] if e["label"] in labels),
                   key=lambda s: (s.start, s.end)) for d in documents]


def context_cue_spans(reply: dict, documents: list[Document]) -> list[list[Span]]:
    by_id = {item["id"]: item["modifiers"] for item in reply["documents"]}
    return [sorted({Span(m["start"], m["end"], CONTEXT_CUES[m["category"]]) for m in by_id[d.document_id]
                    if m["category"] in CONTEXT_CUES}, key=lambda s: (s.start, s.end)) for d in documents]


def offsets_only(tokenizer, documents: list[Document]) -> list[Encoded]:
    """Token offsets without running the encoder: enough to score a baseline on the same token units."""
    items = []
    for document in documents:
        _ids, offsets = document_tokens(tokenizer, document.text)  # same units as the encoder, long documents included
        items.append(Encoded(document, offsets, torch.zeros(len(offsets), 1)))
    return items


def context_scope_predictions(reply: dict, items: list[Encoded]) -> tuple[list[ScopeExample], list[torch.Tensor]]:
    """For each gold cue with a scope: tokens inside (ConText cue phrase + scope window) of the first ConText modifier of
    the matching cue type that overlaps the gold cue; no matching modifier means no scope predicted."""
    by_id = {item["id"]: item["modifiers"] for item in reply["documents"]}
    all_examples, predictions = [], []
    for item in items:
        examples, _counts = scope_examples(item)
        modifiers = by_id[item.document.document_id]
        for example in examples:
            match = next((m for m in modifiers if CONTEXT_CUES.get(m["category"]) == example.cue.label
                          and m["start"] < example.cue.end and m["end"] > example.cue.start), None)
            inside = torch.zeros(len(example.tokens), dtype=torch.long)
            if match is not None:
                low, high = min(match["start"], match["scope_start"]), max(match["end"], match["scope_end"])
                for position, token in enumerate(example.tokens):
                    left, right = item.offsets[token]
                    inside[position] = int(low <= left and right <= high)
            all_examples.append(example)
            predictions.append(inside)
    return all_examples, predictions


def run_scispacy(documents: list[Document], model: str = "en_ner_bc5cdr_md") -> dict:
    return _wsl(NLP_PYTHON, "scispacy_batch_worker.py",
                {"model": model, "documents": [{"id": d.document_id, "text": d.text} for d in documents]})


def run_context(documents: list[Document]) -> dict:
    return _wsl(CLINICAL_PYTHON, "medspacy_cue_worker.py",
                {"documents": [{"id": d.document_id, "text": d.text} for d in documents]})
