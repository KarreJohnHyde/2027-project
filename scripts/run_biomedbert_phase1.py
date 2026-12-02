"""Run BiomedBERT Phase 1 as registered (docs/validation/protocols/biomedbert-phase1-v1.json).

    python scripts/run_biomedbert_phase1.py admit                 # resource admission only
    python scripts/run_biomedbert_phase1.py develop <task>        # train, select, freeze; comparator on the selection split
    python scripts/run_biomedbert_phase1.py record-approval <task> --source "chat <date>"   # ONLY after the owner approves
    python scripts/run_biomedbert_phase1.py held-out <task>       # once, after develop froze a candidate and approval

Tasks: ncbi-disease-ner, bc5cdr-ner, bioscope-cues, bioscope-scope. Admission: no trainer running, at least 6 GiB
memory and 5 GiB disk free. Every step is charged to one budget ledger (4 CPU-training hours in total). The held-out
step is the only code that opens sealed files, after checking their pinned hashes, and only once per frozen candidate.
It refuses before reading anything sealed unless the owner's approval file binds this task, protocol, frozen head and
the exact development report the owner reviewed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import time
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

PROTOCOL = ROOT / "docs/validation/protocols/biomedbert-phase1-v1.json"
CORPORA = ROOT / "_derived/nlp-corpora"
OUT = ROOT / "_derived/experiments/biomedbert-phase1-v1"
MIN_FREE_GIB, MIN_DISK_GIB, THREADS = 6.0, 5.0, 6
TRAINER_MARKERS = ("ml_training.segment", "gpu_guard", "volumetric_multichannel", "segment.py", "run_biomedbert_phase1")
SPAN_TASKS = {
    "ncbi-disease-ner": ("ncbi", ("DISEASE",), {"train": "ncbi-disease/download/NCBItrainset_corpus.zip",
                                                "selection": "ncbi-disease/download/NCBIdevelopset_corpus.zip",
                                                "held_out": "ncbi-disease/sealed/NCBItestset_corpus.zip"}),
    "bc5cdr-ner": ("cdr", ("CHEMICAL", "DISEASE"), {"train": "bc5cdr/download/CDR_TrainingSet.PubTator.txt",
                                                    "selection": "bc5cdr/download/CDR_DevelopmentSet.PubTator.txt",
                                                    "held_out": "bc5cdr/sealed/CDR_TestSet.PubTator.txt"}),
    "bioscope-cues": ("bioscope", ("NEGATION_CUE", "SPECULATION_CUE"), {}),
}
TASKS = (*SPAN_TASKS, "bioscope-scope")


def admission(processes: list[str], free_gib: float, disk_gib: float, own_pid_cmdline: str = "") -> list[str]:
    """Refusal reasons (empty list = admitted)."""
    reasons = []
    busy = [cmd for cmd in processes if cmd != own_pid_cmdline and any(marker in cmd for marker in TRAINER_MARKERS)]
    if busy:
        reasons.append(f"TRAINER_RUNNING: {len(busy)} process(es)")
    if free_gib < MIN_FREE_GIB:
        reasons.append(f"MEMORY_BELOW_{MIN_FREE_GIB}_GIB: {free_gib:.2f}")
    if disk_gib < MIN_DISK_GIB:
        reasons.append(f"DISK_BELOW_{MIN_DISK_GIB}_GIB: {disk_gib:.1f}")
    return reasons


def live_admission() -> list[str]:
    import os

    import psutil

    me = psutil.Process(os.getpid())
    own = {me.pid, *(parent.pid for parent in me.parents())}
    commands = []
    for process in psutil.process_iter(["pid", "cmdline"]):
        if process.info["pid"] in own or not process.info["cmdline"]:
            continue
        commands.append(" ".join(process.info["cmdline"]))
    return admission(commands, psutil.virtual_memory().available / 2**30, shutil.disk_usage(ROOT).free / 2**30)


def _protocol() -> tuple[dict, str]:
    raw = PROTOCOL.read_bytes()
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def _documents(task: str, *, held_out: bool, protocol: dict):
    from ml_training import biomed_corpora as corpora

    if task.startswith("bioscope"):
        splits, _ = corpora.read_bioscope_split(CORPORA / "bioscope/download/bioscope.zip", include_held_out=held_out)
        return (splits["held_out"],) if held_out else (splits["train"], splits["selection"])
    kind, _labels, files = SPAN_TASKS[task]
    labels = corpora.NCBI_LABELS if kind == "ncbi" else corpora.CDR_LABELS
    if not held_out:
        return tuple(corpora.read_pubtator_file(CORPORA / files[split], labels)[0] for split in ("train", "selection"))
    sealed = CORPORA / files["held_out"]  # the guarded path: pinned hash first, then the one read
    if hashlib.sha256(sealed.read_bytes()).hexdigest() != protocol["data"]["sealed_sha256"][files["held_out"]]:
        raise SystemExit(f"SEALED_FILE_HASH_MISMATCH: {files['held_out']}")
    if sealed.suffix == ".zip":
        import zipfile

        with zipfile.ZipFile(sealed) as archive:
            (member,) = [name for name in archive.namelist() if name.endswith(".txt")]
            content = archive.read(member).decode("utf-8")
    else:
        content = sealed.read_text(encoding="utf-8")
    return (corpora.read_pubtator(content, labels)[0],)


def _encoder(protocol: dict):
    from ml_training.clinical_bert import load_local_backbone
    from scripts import biomedbert_bundle as bundle

    bundle.verify()
    return load_local_backbone(bundle.CONVERTED)


def _encode(model, tokenizer, documents, name: str, ledger, protocol: dict, encoder_sha: str):
    from ml_training.biomedbert_phase1 import encode, load_cache, save_cache

    path = OUT / "cache" / f"{name}.pt"
    data_sha = protocol["data"]["files_sha256"]
    if path.is_file():
        return load_cache(path, documents, encoder_sha256=encoder_sha, data_sha256=data_sha)
    ledger.check()
    started = time.monotonic()
    items = encode(model, tokenizer, documents, max_tokens=protocol["training"]["tokenization"]["max_tokens"])
    ledger.record(f"encode {name} ({len(documents)} documents)", time.monotonic() - started)
    save_cache(path, items, encoder_sha256=encoder_sha, data_sha256=data_sha)
    return items


def develop(task: str) -> dict:
    import torch

    from ml_training import biomedbert_baselines as baselines
    from ml_training import biomedbert_phase1 as phase1

    refusals = live_admission()
    if refusals:
        raise SystemExit(f"NOT_ADMITTED: {refusals}")
    torch.set_num_threads(THREADS)
    protocol, protocol_sha = _protocol()
    phase1.verify_data_files(CORPORA, protocol["data"]["files_sha256"])
    model, tokenizer = _encoder(protocol)
    encoder_sha = protocol["encoder"]["safetensors_sha256"]
    ledger = phase1.Ledger(OUT / "ledger.json")
    source = "bioscope-cues" if task == "bioscope-scope" else task
    train_docs, selection_docs = _documents(source, held_out=False, protocol=protocol)
    train = _encode(model, tokenizer, train_docs, f"{source}-train", ledger, protocol, encoder_sha)
    selection = _encode(model, tokenizer, selection_docs, f"{source}-selection", ledger, protocol, encoder_sha)
    directory = OUT / task
    results = []
    if task == "bioscope-scope":
        train_examples = [e for item in train for e in phase1.scope_examples(item)[0]]
        selection_examples = [e for item in selection for e in phase1.scope_examples(item)[0]]
        heads = []
        for candidate in phase1.CANDIDATES:
            head, result = phase1.train_scope_candidate(train_examples, selection_examples, candidate, ledger)
            heads.append(head)
            results.append(result)
        chosen = phase1.select(results, "selection_pcs")
        reply = baselines.run_context(selection_docs)
        offsets = baselines.offsets_only(tokenizer, selection_docs)
        examples, scope_predicted = baselines.context_scope_predictions(reply, offsets)
        comparator = {"name": "medSpaCy ConText scope window", "tool": reply["tool"],
                      "selection": phase1.scope_scores(examples, scope_predicted)}
    else:
        _kind, labels, _files = SPAN_TASKS[task]
        tags = phase1.tags_for(labels)
        heads = []
        for candidate in phase1.CANDIDATES:
            head, result = phase1.train_candidate(train, selection, tags, labels, candidate, ledger)
            heads.append(head)
            results.append(result)
        chosen = phase1.select(results)
        gold = [d.spans for d in selection_docs]
        if task == "bioscope-cues":
            reply = baselines.run_context(selection_docs)
            predicted = baselines.context_cue_spans(reply, selection_docs)
            name, tool = "medSpaCy ConText cues", reply["tool"]
        else:
            reply = baselines.run_scispacy(selection_docs)
            predicted = baselines.scispacy_spans(reply, selection_docs, labels)
            name, tool = "scispaCy en_ner_bc5cdr_md", reply["model"]
        comparator = {"name": name, "tool": tool, "selection": phase1.span_scores(gold, predicted, labels),
                      "selection_micro_f1_ci95": phase1.bootstrap_f1(gold, predicted, labels)}
    record = phase1.write_freeze_record(directory, task, protocol_sha, results[chosen], heads[chosen])
    report = {"task_id": task, "protocol_sha256": protocol_sha, "candidates": results, "chosen_index": chosen,
              "frozen": record, "comparator_on_selection": comparator, "budget_seconds_used": ledger.used}
    (directory / "development-report.json").write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8")
    return report


def record_approval(task: str, source: str) -> dict:
    """Write the owner's held-out approval for this task's frozen candidate.

    Run ONLY after the owner has read this task's development report and approved, in chat, opening its held-out set
    once. ``source`` names where that approval was given (for example "chat 2026-11-28"). The file binds the task,
    protocol, frozen head and the exact development report; any later change to them invalidates it."""
    from ml_training import biomedbert_phase1 as phase1

    directory = OUT / task
    record = json.loads((directory / "frozen-candidate.json").read_text(encoding="utf-8"))
    report = directory / "development-report.json"
    if not report.is_file() or not source.strip():
        raise SystemExit("APPROVAL_NEEDS_A_DEVELOPMENT_REPORT_AND_A_SOURCE")
    path = directory / phase1.APPROVAL_FILE
    if path.exists():
        raise SystemExit(f"{path} already exists")
    approval = {key: record[key] for key in ("task_id", "protocol_sha256", "head_state_sha256")}
    approval.update(development_report_sha256=hashlib.sha256(report.read_bytes()).hexdigest(), approved_by="owner",
                    approval_source=source.strip(), recorded_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
    path.write_text(json.dumps(approval, indent=2) + "\n", encoding="utf-8")
    return approval


def _frozen_head(directory: Path, record: dict, inputs: int, outputs: int):
    import torch

    from ml_training import biomedbert_phase1 as phase1

    weights = directory / "frozen-head.pt"
    if hashlib.sha256(weights.read_bytes()).hexdigest() != record["weights_file_sha256"]:
        raise SystemExit("FROZEN_HEAD_FILE_CHANGED")
    head = phase1.make_head(record["candidate"]["head"], inputs, outputs)
    head.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    return head


def held_out(task: str) -> dict:
    """The one held-out pass for a frozen candidate. Every check that can refuse (resources, protocol, frozen weights,
    the owner's approval bound to this candidate and report, the once-only marker) runs before any sealed file is read."""
    import torch

    from ml_training import biomedbert_phase1 as phase1

    refusals = live_admission()
    if refusals:
        raise SystemExit(f"NOT_ADMITTED: {refusals}")
    torch.set_num_threads(THREADS)
    protocol, protocol_sha = _protocol()
    directory = OUT / task
    record = json.loads((directory / "frozen-candidate.json").read_text(encoding="utf-8"))
    if record["protocol_sha256"] != protocol_sha:
        raise SystemExit("PROTOCOL_CHANGED_SINCE_FREEZE")
    model, tokenizer = _encoder(protocol)
    hidden = model.config.hidden_size
    if task == "bioscope-scope":
        head = _frozen_head(directory, record, 3 * hidden, 2)
    else:
        head = _frozen_head(directory, record, hidden, len(phase1.tags_for(SPAN_TASKS[task][1])))
    phase1.held_out_preflight(directory, head)  # refuses here, before the sealed read, if anything is missing
    source = "bioscope-cues" if task == "bioscope-scope" else task
    (documents,) = _documents(source, held_out=True, protocol=protocol)
    ledger = phase1.Ledger(OUT / "ledger.json")
    ledger.check()
    started = time.monotonic()
    items = phase1.encode(model, tokenizer, documents, max_tokens=protocol["training"]["tokenization"]["max_tokens"])
    encode_seconds = time.monotonic() - started
    ledger.record(f"encode {task} held-out ({len(documents)} documents)", encode_seconds)
    evaluated = time.monotonic()
    if task == "bioscope-scope":
        examples, counts = [], {"cues_without_scope": 0, "cue_outside_sentence": 0}
        for item in items:
            built, item_counts = phase1.scope_examples(item)
            examples += built
            for key, value in item_counts.items():
                counts[key] += value
        report = phase1.evaluate_held_out_scope(directory, head, examples, counts)
    else:
        labels = SPAN_TASKS[task][1]
        report = phase1.evaluate_held_out(directory, head, items, phase1.tags_for(labels), labels)
    _held_out_run_record(directory, task, documents, encode_seconds, time.monotonic() - evaluated)
    _held_out_comparator(directory, task, documents, tokenizer)  # descriptive, separate file; never alters the report
    return report


COMPARATOR_EXPOSURE = {
    "ncbi-disease-ner": "scispaCy en_ner_bc5cdr_md was trained on BC5CDR (train; devel for model selection), never on "
                        "NCBI Disease: no exposure to this held-out set; cross-corpus, so disease definitions differ.",
    "bc5cdr-ner": "scispaCy en_ner_bc5cdr_md was trained on BC5CDR train.tsv with devel.tsv for model selection; its "
                  "project.yml uses test.tsv for its published evaluation only, not for training. No training exposure "
                  "to this held-out set is recorded, but its developers have reported results on it.",
    "bioscope-cues": "medSpaCy ConText is a rule system with no training data; its lexicon targets clinical negation "
                     "and uncertainty, not BioScope's speculation-cue guidelines (definition mismatch).",
    "bioscope-scope": "medSpaCy ConText scope window: rule-based, no training data; window heuristic, not BioScope's "
                      "syntactic scope definition.",
}


def _held_out_run_record(directory: Path, task: str, documents, encode_seconds: float, evaluate_seconds: float) -> None:
    import psutil

    record = {"task_id": task, "documents": len(documents), "encode_seconds": round(encode_seconds, 1),
              "evaluate_seconds": round(evaluate_seconds, 1), "threads": THREADS, "device": "cpu",
              "peak_working_set_mib": round(psutil.Process().memory_info().peak_wset / 2**20, 1)
              if hasattr(psutil.Process().memory_info(), "peak_wset") else None,
              "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    (directory / "held-out-run.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")


def _held_out_comparator(directory: Path, task: str, documents, tokenizer) -> None:
    """The registered comparator on the same held-out documents, in the same opening. Descriptive and separate: a
    comparator failure is recorded here and never changes the candidate's held-out report."""
    from ml_training import biomedbert_baselines as baselines
    from ml_training import biomedbert_phase1 as phase1

    out: dict[str, Any] = {"task_id": task, "label": "DESCRIPTIVE_COMPARATOR_ON_THE_SAME_HELD_OUT_DOCUMENTS",
                           "exposure": COMPARATOR_EXPOSURE[task]}
    try:
        if task == "bioscope-scope":
            reply = baselines.run_context(documents)
            examples, predicted = baselines.context_scope_predictions(reply, baselines.offsets_only(tokenizer, documents))
            out.update(name="medSpaCy ConText scope window", tool=reply["tool"], scores=phase1.scope_scores(examples, predicted),
                       ci95=phase1.bootstrap_scope(examples, predicted))
        else:
            gold = [d.spans for d in documents]
            if task == "bioscope-cues":
                reply = baselines.run_context(documents)
                predicted_spans = baselines.context_cue_spans(reply, documents)
                labels: tuple[str, ...] = ("NEGATION_CUE", "SPECULATION_CUE")
                out.update(name="medSpaCy ConText cues", tool=reply["tool"])
            else:
                labels = SPAN_TASKS[task][1]
                reply = baselines.run_scispacy(documents)
                predicted_spans = baselines.scispacy_spans(reply, documents, labels)
                out.update(name="scispaCy en_ner_bc5cdr_md", tool=reply["model"])
            out.update(scores=phase1.span_scores(gold, predicted_spans, labels),
                       micro_f1_ci95=phase1.bootstrap_f1(gold, predicted_spans, labels),
                       descriptive=phase1.descriptive_spans(gold, predicted_spans, labels))
        out["status"] = "COMPUTED"
    except Exception as error:  # noqa: BLE001 - recorded, not raised: the candidate's evaluation is already complete
        out.update(status="COMPARATOR_FAILED", error=f"{type(error).__name__}: {str(error)[:300]}")
    (directory / "held-out-comparator.json").write_text(json.dumps(out, indent=2, default=str) + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("step", choices=("admit", "develop", "record-approval", "held-out"))
    parser.add_argument("task", nargs="?", choices=TASKS)
    parser.add_argument("--source", default="", help="record-approval: where the owner approved (e.g. 'chat 2026-11-28')")
    args = parser.parse_args()
    if args.step == "admit":
        refusals = live_admission()
        print(json.dumps({"admitted": not refusals, "refusals": refusals}))
        return 0 if not refusals else 1
    if args.task is None:
        parser.error(f"{args.step} needs a task")
    if args.step == "develop":
        report = develop(args.task)
        print(json.dumps({"task": args.task, "chosen": report["chosen_index"], "frozen": report["frozen"]}, indent=2))
        return 0
    if args.step == "record-approval":
        print(json.dumps(record_approval(args.task, args.source), indent=2))
        return 0
    report = held_out(args.task)
    print(json.dumps({key: report[key] for key in report if key != "predictions"}, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
