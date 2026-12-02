"""Write the BiomedBERT Phase 1 research protocol (v1), taking every hash from the acquisition receipts.

    python scripts/register_biomedbert_protocol.py   # writes docs/validation/protocols/biomedbert-phase1-v1.json once

This is an ordinary experimental protocol registration, not a strict-target freeze: freezing a strict >98% protocol needs
the owner's explicit approval (and an owner signature where a key is available). The file is written only if absent, so
a registered protocol is never silently replaced; a change needs a new version.
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "docs" / "validation" / "protocols" / "biomedbert-phase1-v1.json"
RECEIPT = ROOT / "docs" / "research" / "biomedbert-phase1-acquisition-2026-11-26.json"


def build() -> dict:
    receipt = json.loads(RECEIPT.read_text(encoding="utf-8"))
    model, corpora = receipt["model"], receipt["corpora"]["files"]
    files = {item["file"]: item["sha256"] for item in corpora}
    sealed = {item["file"]: item["sha256"] for item in corpora if item["role"] == "sealed"}
    window = {"max_tokens": 256, "flank": "one quarter of the window on each side (ml_training.clinical_bert._windows)",
              "tokenizer": "BiomedBERT uncased WordPiece, fast tokenizer, offsets in code points"}
    heads = [{"head": "linear", "learning_rate": 1e-3}, {"head": "linear", "learning_rate": 3e-4},
             {"head": "mlp-256-dropout-0.1", "learning_rate": 1e-3}, {"head": "mlp-256-dropout-0.1", "learning_rate": 3e-4}]
    span_metrics = ["exact-match span precision, recall and F1 per label and micro over labels (start, end and label must "
                    "all match)", "support per label", "95% percentile bootstrap intervals over documents, 2,000 resamples, "
                    "seed 20261126"]
    return {
        "schema_version": "medtwin.research-protocol.v1",
        "protocol_id": "biomedbert-phase1-v1",
        "status": "REGISTERED_EXPERIMENTAL",
        "not_a_strict_target_freeze": "Strict >98% targets are recorded as research targets only. Freezing a strict-target "
                                      "protocol needs the owner's explicit approval and owner attestation (decision of 26 Nov 2026).",
        "approval": "Owner, in chat, 26 November 2026: BiomedBERT Phase 1, at most 4 CPU-training wall-clock hours, one "
                    "registered held-out evaluation per frozen task candidate, no automatic promotion.",
        "encoder": {"repository": model["repository"], "revision": model["revision"], "licence": model["licence"],
                    "publisher_weights_sha256": model["publisher_files"]["pytorch_model.bin"]["sha256"],
                    "safetensors_sha256": model["conversion"]["files"]["model.safetensors"]["sha256"],
                    "loader": "ml_training.clinical_bert.load_local_backbone (safetensors only, local files only, no remote code)",
                    "frozen": True, "reason": "Phase 1 trains task heads only; full fine-tuning needs a separate approval."},
        "data": {"files_sha256": files, "sealed_sha256": sealed,
                 "sealed_rule": "Sealed files are not opened, parsed or counted before a candidate for that task is frozen "
                                "and recorded. Each is evaluated once per frozen candidate; a failed result is recorded, "
                                "never re-tuned against."},
        "tasks": [
            {"task_id": "ncbi-disease-ner", "corpus": "NCBI Disease", "labels": ["DISEASE"],
             "label_mapping": "SpecificDisease, DiseaseClass, Modifier and CompositeMention all map to DISEASE",
             "split": {"train": "NCBItrainset_corpus.txt", "selection": "NCBIdevelopset_corpus.txt",
                       "held_out": "NCBItestset_corpus.txt (sealed)"}, "grouping": "PubMed abstract (document)",
             "metrics": span_metrics, "comparators": ["scispaCy en_ner_bc5cdr_md DISEASE entities (cross-corpus: trained on BC5CDR)"]},
            {"task_id": "bc5cdr-ner", "corpus": "BC5CDR", "labels": ["CHEMICAL", "DISEASE"],
             "label_mapping": "PubTator types Chemical and Disease", "split": {
                 "train": "CDR_TrainingSet.PubTator.txt", "selection": "CDR_DevelopmentSet.PubTator.txt",
                 "held_out": "CDR_TestSet.PubTator.txt (sealed)"}, "grouping": "PubMed abstract (document)",
             "metrics": span_metrics, "comparators": ["scispaCy en_ner_bc5cdr_md (trained on BC5CDR train; same label scheme)"],
             "relations": "Chemical-induced-disease relation extraction is NOT part of v1: document-level relations need a "
                          "separate head, protocol and budget. Entity co-occurrence is never reported as a relation."},
            {"task_id": "bioscope-cues", "corpus": "BioScope (abstracts and full papers; literature only)",
             "labels": ["NEGATION_CUE", "SPECULATION_CUE"], "split": {
                 "rule": "document-level, fixed before any annotation is read: bucket = int(sha256('bioscope:' + DocID), 16) "
                         "% 10; bucket 0 = held_out, bucket 1 = selection, buckets 2-9 = train",
                 "held_out": "bucket 0 (sealed by rule: not scored before the candidate is frozen)"},
             "grouping": "document (DocID); sentences never cross the split", "metrics": span_metrics,
             "comparators": ["medSpaCy ConText negation and uncertainty cues (via the WSL bridge)", "rule-based NegEx-style cue lexicon"]},
            {"task_id": "bioscope-scope", "corpus": "BioScope (same split as bioscope-cues)",
             "labels": ["IN_SCOPE"], "formulation": "for each gold cue, classify every token of its sentence as in or out of "
                                                     "that cue's scope; features = [token, cue, token*cue] from the frozen encoder",
             "metrics": ["token-level in-scope precision, recall and F1", "percentage of cues with an exactly correct scope (PCS)",
                         "95% document bootstrap intervals"], "comparators": ["medSpaCy ConText scope window"]},
        ],
        "not_in_scope": ["clinical report text: none is available (BioScope's clinical subcorpus is not distributed with the "
                         "archive; its merge tool is not run)", "RadGraph: radiology entity and relation schema, not comparable "
                         "to these label sets", "any claim about accuracy on MedTwin uploads or hospital reports"],
        "training": {
            "tokenization": window, "features": "frozen encoder last hidden state, computed once per window and cached",
            "candidates_per_task": heads, "optimizer": "AdamW, weight decay 0.01, constant learning rate", "batch_size": 32,
            "seed": 20261126, "max_epochs": 30, "early_stopping": "stop after 5 epochs without selection-split micro F1 gain",
            "selection": "highest selection-split micro F1 (PCS for bioscope-scope); ties go to the earlier candidate in the list",
            "decoding": "BIO; an I tag without a matching open span is dropped (ml_training.clinical_bert.predict)",
            "misaligned_gold_spans": "gold spans that do not fall on token boundaries are counted and reported; their tokens are "
                                     "ignored in the training loss and remain false negatives in evaluation",
            "overlapping_gold_spans": "counted and reported; the longer span is kept for training, all are scored"},
        "resources": {"budget": "at most 4 CPU-training wall-clock hours in total across all tasks (feature extraction, head "
                                "training, selection-split scoring), recorded in a run ledger; stop when reached",
                      "admission": "start only when no SYNTAX or other trainer runs, free memory >= 6 GiB and disk >= 5 GiB",
                      "threads": "torch threads <= 6 of 16 logical CPUs", "gpu": "not used"},
        "preservation": {"artifacts": "_derived/experiments/biomedbert-phase1-v1/<task>/ : feature cache hashes, every candidate's "
                                      "head weights with SHA-256, selection scores, frozen-candidate record",
                         "freeze_record": "written and hashed before the held-out file is opened; a test-started marker blocks "
                                          "a second held-out pass",
                         "held_out_outputs": "raw predictions and the evaluation report are kept unchanged"},
        "failure_and_rollback": ["budget reached: stop, record partial results, no held-out evaluation for unfinished tasks",
                                 "integrity mismatch of any pinned file: stop before training",
                                 "non-finite loss: stop that candidate and record it",
                                 "held-out result below expectations: record it; no re-tuning, no second opening"],
        "research_targets": {"strict": "> 0.98 on every required higher-is-better metric (micro and per-label F1, precision, "
                                       "recall); exactly 0.98 fails; recorded as a research target, not expected to be met",
                             "point_vs_interval": "point-estimate and CI-supported achievement are reported separately"},
    }


if __name__ == "__main__":
    if TARGET.exists():
        raise SystemExit(f"{TARGET} is already registered; create a new version instead of replacing it.")
    TARGET.write_text(json.dumps(build(), indent=2) + "\n", encoding="utf-8", newline="\n")
    print(TARGET)
