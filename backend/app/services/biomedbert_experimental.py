"""Experimental, opt-in serving of the frozen BiomedBERT Phase 1 candidates. Research only; not validated.

What a served task runs is exactly the evaluated pipeline:
- the owner-approved encoder bundle, whose converted files are re-hashed against their receipt and against the
  protocol before the first load;
- whole-document tokenisation with 256-token windows (``ml_training.biomedbert_phase1.encode``);
- the frozen head, whose file hash and state hash must match its freeze record;
- BIO decoding (``predict``).
Nothing here trains, calibrates or applies thresholds, and the output carries no score or probability.

Status: ``EXPERIMENTAL_NOT_VALIDATED``. Each candidate was evaluated once, on biomedical literature corpora (NCBI
Disease, BC5CDR, BioScope). That is not evidence of accuracy on hospital reports. This module does not replace or feed
the scispaCy or medSpaCy adapters, the rule extractor or any report label. It is off unless
``MEDTWIN_BIOMEDBERT_EXPERIMENTAL=on``, and promotion needs a separate owner decision.

The scope candidate is not served: it was evaluated with gold cues only, and a scope pipeline driven by predicted cues
has never been evaluated.
"""
from __future__ import annotations

import hashlib
import json
import os
import threading
from collections.abc import Callable
from functools import lru_cache
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[3]
EXPERIMENT = PROJECT / "_derived" / "experiments" / "biomedbert-phase1-v1"
PROTOCOL = PROJECT / "docs" / "validation" / "protocols" / "biomedbert-phase1-v1.json"
BUNDLE = PROJECT / "_derived" / "models" / "biomedbert-abstract-fulltext-e1354b7"
SWITCH = "MEDTWIN_BIOMEDBERT_EXPERIMENTAL"
LIFECYCLE = "EXPERIMENTAL_NOT_VALIDATED"
OUTPUT_STATUS = "EXPERIMENTAL_RESEARCH_OUTPUT_NOT_VALIDATED"
MAX_CHARACTERS = 32_768  # the clinical page cap; longer text was never served or evaluated through this path
MIN_AVAILABLE_GIB = 2.0  # the encoder run peaked at about 1.2 GiB working set in the held-out pass
SERVED_TASKS: dict[str, tuple[str, ...]] = {
    "ncbi-disease-ner": ("DISEASE",),
    "bc5cdr-ner": ("CHEMICAL", "DISEASE"),
    "bioscope-cues": ("NEGATION_CUE", "SPECULATION_CUE"),
}
NOT_SERVED = {
    "bioscope-scope": ("Evaluated with gold cues only. Serving scope needs an independently evaluated end-to-end pipeline "
                       "on predicted cues, including the effect of upstream cue errors."),
}
# There is no applicability gate for text. Any text is accepted, but only the evaluated domain has any evidence.
DOMAIN = {
    "evaluated_domain": "English biomedical literature: PubMed abstracts (NCBI Disease, BC5CDR) and BioScope abstracts and papers",
    "applicability_gate": "NONE",
    "outside_evaluated_domain": "Hospital reports, clinical notes and OCR text have no evaluation; spans on such text are unsupported.",
}
LIMITATIONS = [
    "Frozen-encoder probe heads (Phase 1). This is not full BiomedBERT fine-tuning.",
    "Each candidate was evaluated once on a biomedical literature test set. No hospital-report accuracy is known.",
    "Every task is below the strict > 0.98 research target.",
    "The output is spans without scores. It is not a diagnosis, and it does not change any report label.",
    "This does not replace or feed scispaCy, medSpaCy or the rule extractor.",
]


class ExperimentalUnavailable(RuntimeError):
    """A refusal with a stable code; nothing was run."""

    def __init__(self, code: str, detail: str = "") -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def enabled() -> bool:
    return os.getenv(SWITCH, "off").strip().lower() == "on"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def candidate_integrity(task: str, *, experiment: Path = EXPERIMENT, protocol: Path = PROTOCOL) -> dict[str, Any]:
    """Checks a frozen candidate against its freeze record by file hash only. The state hash is checked at load."""
    record = _json(experiment / task / "frozen-candidate.json")
    if record is None:
        return {"status": "FROZEN_RECORD_MISSING"}
    weights = experiment / task / "frozen-head.pt"
    if not weights.is_file():
        return {"status": "HEAD_FILE_MISSING", "record": record}
    if _sha256(weights) != record.get("weights_file_sha256"):
        return {"status": "HEAD_FILE_CHANGED", "record": record}
    if not protocol.is_file() or _sha256(protocol) != record.get("protocol_sha256"):
        return {"status": "PROTOCOL_CHANGED_SINCE_FREEZE", "record": record}
    return {"status": "VERIFIED", "record": record}


@lru_cache(maxsize=8)
def _held_out_cached(path: str, _mtime_ns: int) -> dict | None:
    return _json(Path(path))


def held_out_summary(task: str, *, experiment: Path = EXPERIMENT) -> dict[str, Any]:
    """The recorded one-time held-out result, as written by the evaluation (no recomputation, no raw predictions)."""
    path = experiment / task / "held-out-report.json"
    if not path.is_file():
        return {"status": "NOT_EVALUATED"}
    report = _held_out_cached(str(path), path.stat().st_mtime_ns)
    if report is None:
        return {"status": "REPORT_UNREADABLE"}
    scores = report.get("scores") or {}
    summary: dict[str, Any] = {"status": "EVALUATED_ONCE", "documents": report.get("documents"),
                               "data": "biomedical literature test set (not clinical reports)"}
    if task == "bioscope-scope":
        summary.update(token_f1=scores.get("f1"), pcs=scores.get("pcs"), cues=scores.get("cues"), ci95=report.get("ci95"))
    else:
        micro = scores.get("micro") or {}
        summary.update(micro={key: micro.get(key) for key in ("precision", "recall", "f1")},
                       per_label_f1={label: (scores.get(label) or {}).get("f1") for label in SERVED_TASKS.get(task, ())},
                       micro_f1_ci95=report.get("micro_f1_ci95"))
    return summary


def status(*, experiment: Path = EXPERIMENT, protocol: Path = PROTOCOL) -> dict[str, Any]:
    """Read-only description of every Phase 1 candidate. Hashes the small head files; never loads a model."""
    tasks = []
    for task in (*SERVED_TASKS, *NOT_SERVED):
        integrity = candidate_integrity(task, experiment=experiment, protocol=protocol)
        record = integrity.get("record") or {}
        tasks.append({
            "task_id": task,
            "served": task in SERVED_TASKS,
            "not_served_reason": NOT_SERVED.get(task),
            "labels": list(SERVED_TASKS.get(task, ())),
            "candidate": record.get("candidate"),
            "frozen_at": record.get("frozen_at"),
            "head_state_sha256": record.get("head_state_sha256"),
            "integrity": integrity["status"],
            "held_out": held_out_summary(task, experiment=experiment),
        })
    return {
        "schema_version": "1.0.0",
        "lifecycle": LIFECYCLE,
        "serving_enabled": enabled(),
        "switch": f"{SWITCH}=on",
        "output_kind": "SPANS_WITHOUT_SCORES",
        "domain": DOMAIN,
        "replaces": [],
        "feeds_reports": False,
        "promotion": "REQUIRES_SEPARATE_OWNER_APPROVAL",
        "tasks": tasks,
        "limitations": LIMITATIONS,
    }


def verify_encoder_bundle(bundle: Path = BUNDLE, protocol: Path = PROTOCOL) -> None:
    """The converted files that the loader reads must match the conversion receipt, and the weights must match the
    protocol's encoder hash. The publisher's original file is never read by the application, so it is not re-hashed."""
    receipt = _json(bundle / "receipt.json")
    registered = _json(protocol)
    if receipt is None or registered is None:
        raise ExperimentalUnavailable("ENCODER_RECEIPT_OR_PROTOCOL_MISSING")
    files = (receipt.get("conversion") or {}).get("files") or {}
    if (files.get("model.safetensors") or {}).get("sha256") != (registered.get("encoder") or {}).get("safetensors_sha256"):
        raise ExperimentalUnavailable("ENCODER_NOT_THE_REGISTERED_ONE")
    for name, entry in files.items():
        path = bundle / "safetensors" / name
        if not path.is_file() or _sha256(path) != entry.get("sha256"):
            raise ExperimentalUnavailable("ENCODER_FILE_CHANGED", name)


def _available_gib() -> float:
    import psutil

    return psutil.virtual_memory().available / 2**30


_LOCK = threading.Lock()
_LOADED: dict[str, Any] = {}


def _encoder() -> tuple[Any, Any]:
    if "encoder" not in _LOADED:
        from ml_training.clinical_bert import load_local_backbone

        verify_encoder_bundle()
        _LOADED["encoder"] = load_local_backbone(BUNDLE / "safetensors")
    return _LOADED["encoder"]


def _head(task: str, hidden: int, experiment: Path = EXPERIMENT, protocol: Path = PROTOCOL):
    key = f"head:{task}"
    if key not in _LOADED:
        import torch

        from ml_training import biomedbert_phase1 as phase1

        integrity = candidate_integrity(task, experiment=experiment, protocol=protocol)
        if integrity["status"] != "VERIFIED":
            raise ExperimentalUnavailable(integrity["status"], task)
        record = integrity["record"]
        head = phase1.make_head(record["candidate"]["head"], hidden, len(phase1.tags_for(SERVED_TASKS[task])))
        head.load_state_dict(torch.load(experiment / task / "frozen-head.pt", map_location="cpu", weights_only=True))
        if phase1.head_sha256(head) != record["head_state_sha256"]:
            raise ExperimentalUnavailable("HEAD_STATE_CHANGED", task)
        head.eval()
        _LOADED[key] = head
    return _LOADED[key]


def extract(task: str, text: str, *, encoder: Callable[[], tuple[Any, Any]] | None = None,
            head_loader: Callable[[str, int], Any] | None = None,
            available_gib: Callable[[], float] | None = None) -> dict[str, Any]:
    """Spans for one text. Every refusal raises ExperimentalUnavailable before any model is loaded or run.

    The text is processed in memory and is neither stored nor logged."""
    if not enabled():
        raise ExperimentalUnavailable("DISABLED", f"set {SWITCH}=on to run experimental BiomedBERT candidates")
    if task in NOT_SERVED:
        raise ExperimentalUnavailable("TASK_NOT_SERVED", NOT_SERVED[task])
    if task not in SERVED_TASKS:
        raise ExperimentalUnavailable("UNKNOWN_TASK", task)
    if not text.strip() or len(text) > MAX_CHARACTERS:
        raise ExperimentalUnavailable("TEXT_LENGTH", f"1 to {MAX_CHARACTERS} characters with content are required")
    with _LOCK:  # one model run at a time; loads happen once per process
        if "encoder" not in _LOADED and encoder is None:
            free = (available_gib or _available_gib)()
            if free < MIN_AVAILABLE_GIB:
                raise ExperimentalUnavailable("MEMORY_BELOW_FLOOR", f"{free:.2f} GiB available, {MIN_AVAILABLE_GIB} required")
        import torch

        from ml_training import biomedbert_phase1 as phase1
        from ml_training.biomed_corpora import Document

        model, tokenizer = (encoder or _encoder)()
        head = (head_loader or _head)(task, model.config.hidden_size)
        tags = phase1.tags_for(SERVED_TASKS[task])
        with torch.inference_mode():
            items = phase1.encode(model, tokenizer, [Document("request", text)])
            (spans,) = phase1.predict(head, items, tags)
    return {
        "task_id": task,
        "output_status": OUTPUT_STATUS,
        "lifecycle": LIFECYCLE,
        "spans": [{"start": span.start, "end": span.end, "label": span.label, "text": text[span.start:span.end]} for span in spans],
        "scores": None,
        "domain": DOMAIN,
        "limitations": LIMITATIONS,
    }
