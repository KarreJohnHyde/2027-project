"""BiomedBERT Phase 1: development summary from the registered outputs (selection split only; held-out never read).

    python scripts/biomedbert_phase1_summary.py [--markdown out.md] [--json out.json]

For each task with a ``development-report.json``:
- the four registered candidates with best epoch, epochs run, stopping reason and selection score, and the chosen one;
- the frozen head's hashes, re-verified against ``frozen-head.pt``;
- for the chosen head, recomputed on the SELECTION split from the cached encodings: per-label exact-match precision,
  recall and F1 and a boundary breakdown (exact, boundary error, type error, missed, spurious) for span tasks, or
  token-level scope precision, recall, F1 and PCS for bioscope-scope. The recomputed micro F1 (or PCS) must equal the
  selection score the trainer recorded, or the script stops: a mismatch means the frozen head or cache is not what
  was selected;
- the comparator (scispaCy or medSpaCy ConText) on the same split, as the trainer recorded it;
- the CPU seconds each task charged to the shared 4-hour ledger.

The selection split chose the candidate and its epoch, so every figure here is optimistic development evidence, not
an estimate of performance on unseen text. No held-out document is opened: the documents come from the same
``held_out=False`` reader the trainer used.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

OUT = ROOT / "_derived/experiments/biomedbert-phase1-v1"
TASKS = ("ncbi-disease-ner", "bc5cdr-ner", "bioscope-cues", "bioscope-scope")
MAX_EPOCHS = 30


from ml_training.biomedbert_phase1 import boundary_analysis, span_confusion  # noqa: E402  (one implementation, shared)


def candidate_rows(report: dict) -> list[dict]:
    metric = "selection_pcs" if report["task_id"] == "bioscope-scope" else "selection_micro_f1"
    rows = []
    for index, result in enumerate(report["candidates"]):
        epochs = len(result.get("history") or [])
        score = result.get(metric)
        rows.append({"index": index, "head": result["candidate"]["head"], "learning_rate": result["candidate"]["learning_rate"],
                     "best_epoch": result.get("best_epoch"), "epochs_run": epochs, "metric": metric,
                     "selection_score": score,
                     "stopping": ("no selection score" if score is None else
                                  "max epochs" if epochs >= MAX_EPOCHS else "early stop (patience 5)"),
                     "outcome": ("FAILED_NO_SCORE" if score is None else "FAILED_ZERO_SCORE" if score == 0 else
                                 # early-stopped with its best at epoch 1: patience ran from a degenerate (near-empty) start
                                 "FAILED_EARLY_STOP_FROM_DEGENERATE_START" if epochs < MAX_EPOCHS and (result.get("best_epoch") or 0) <= 1
                                 else "INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS"
                                 if epochs >= MAX_EPOCHS and (result.get("best_epoch") or 0) >= MAX_EPOCHS - 1
                                 else "COMPLETED"),
                     "chosen": index == report["chosen_index"]})
    return rows


def task_seconds(reports: dict[str, dict]) -> dict[str, float]:
    """Each report records the ledger total when it was written; consecutive differences are per-task seconds."""
    ordered = sorted(reports.items(), key=lambda item: item[1]["budget_seconds_used"])
    seconds, previous = {}, 0.0
    for task, report in ordered:
        seconds[task] = round(report["budget_seconds_used"] - previous, 1)
        previous = report["budget_seconds_used"]
    return seconds


def recompute(task: str, report: dict, record: dict) -> dict:
    """The chosen head on the selection split, from the trainer's cache; must reproduce the recorded selection score."""
    from ml_training import biomedbert_phase1 as phase1
    from scripts import run_biomedbert_phase1 as runner

    protocol, protocol_sha = runner._protocol()
    if record["protocol_sha256"] != protocol_sha:
        raise SystemExit(f"{task}: PROTOCOL_CHANGED_SINCE_FREEZE")
    source = "bioscope-cues" if task == "bioscope-scope" else task
    train_docs, selection_docs = runner._documents(source, held_out=False, protocol=protocol)
    counts = {"train_documents": len(train_docs), "selection_documents": len(selection_docs)}
    items = phase1.load_cache(OUT / "cache" / f"{source}-selection.pt", selection_docs,
                              encoder_sha256=protocol["encoder"]["safetensors_sha256"], data_sha256=protocol["data"]["files_sha256"])
    hidden = items[0].features.shape[1]
    directory = OUT / task
    if task == "bioscope-scope":
        head = runner._frozen_head(directory, record, 3 * hidden, 2)
        examples = [e for item in items for e in phase1.scope_examples(item)[0]]
        scores = phase1.scope_scores(examples, phase1.predict_scopes(head, examples))
        if abs((scores["pcs"] or 0) - (record["selection_score"].get("selection_pcs") or 0)) > 1e-9:
            raise SystemExit(f"{task}: RECOMPUTED_PCS_DIFFERS_FROM_THE_RECORDED_SELECTION_SCORE")
        return {**counts, "selection_cues": len(examples), "scope": scores}
    labels = runner.SPAN_TASKS[task][1]
    tags = phase1.tags_for(labels)
    head = runner._frozen_head(directory, record, hidden, len(tags))
    predicted = phase1.predict(head, items, tags)
    gold = [item.document.spans for item in items]
    scores = phase1.span_scores(gold, predicted, labels)
    if abs((scores["micro"]["f1"] or 0) - (record["selection_score"].get("selection_micro_f1") or 0)) > 1e-9:
        raise SystemExit(f"{task}: RECOMPUTED_F1_DIFFERS_FROM_THE_RECORDED_SELECTION_SCORE")
    return {**counts, "selection_gold_spans": sum(len(g) for g in gold), "spans": scores,
            "boundaries": boundary_analysis(gold, predicted, labels), "confusion": span_confusion(gold, predicted, labels),
            "micro_f1_ci95": phase1.bootstrap_f1(gold, predicted, labels)}


def _f(value) -> str:
    return "n/a" if value is None else f"{value:.3f}"


def render(summary: dict) -> str:
    lines = ["# BiomedBERT Phase 1 development summary (selection split only)", "",
             "Every figure is on the selection split that chose the candidate and its epoch: optimistic development "
             "evidence, not performance on unseen text. Held-out data was not opened.", ""]
    for task, entry in summary["tasks"].items():
        result = entry["recomputed"]
        counted = ", ".join(f"{k.replace('_', ' ')} {result[k]}" for k in ("train_documents", "selection_documents",
                                                                           "selection_gold_spans", "selection_cues") if k in result)
        lines += [f"## {task}", "", f"CPU seconds charged to the ledger: {entry['seconds']}. Counts: {counted}.", "",
                  "| # | Head | LR | Best epoch | Epochs run | Stopping | Outcome | Selection score | Chosen |",
                  "|---|---|---|---|---|---|---|---|---|"]
        lines += [f"| {r['index']} | {r['head']} | {r['learning_rate']} | {r['best_epoch']} | {r['epochs_run']} | {r['stopping']} | "
                  f"{r['outcome']} | {_f(r['selection_score'])} ({r['metric']}) | {'yes' if r['chosen'] else ''} |"
                  for r in entry["candidates"]]
        frozen = entry["frozen"]
        lines += ["", f"Frozen head: `frozen-head.pt` SHA-256 `{frozen['weights_file_sha256']}`; state SHA-256 "
                      f"`{frozen['head_state_sha256']}`; protocol `{frozen['protocol_sha256']}`.", ""]
        if "spans" in result:
            lines += ["| Label | Precision | Recall | F1 | TP | FP | FN |", "|---|---|---|---|---|---|---|"]
            lines += [f"| {label} | {_f(s['precision'])} | {_f(s['recall'])} | {_f(s['f1'])} | {s['tp']} | {s['fp']} | {s['fn']} |"
                      for label, s in result["spans"].items()]
            ci = result["micro_f1_ci95"]
            lines += ["", f"Micro F1 95 % interval (document bootstrap): "
                          f"{_f(ci.get('low'))} to {_f(ci.get('high'))}" if ci.get("status") == "COMPUTED" else "", "",
                      "| Label | Gold spans | Exact | Boundary error | Type error | Missed | Spurious predictions |", "|---|---|---|---|---|---|---|"]
            lines += [f"| {label} | {b['gold']} | {b['exact']} | {b['boundary']} | {b['type']} | {b['missed']} | {b['spurious']} |"
                      for label, b in result["boundaries"].items()]
            matrix = result["confusion"]
            columns = list(next(iter(matrix.values())))
            lines += ["", "Span confusion (rows: gold label, or NONE for predictions overlapping no gold span; columns: label "
                          "of the most-overlapping prediction, or MISSED):", "",
                      "| Gold \\ predicted | " + " | ".join(columns) + " |", "|---|" + "---|" * len(columns)]
            lines += [f"| {row} | " + " | ".join(str(matrix[row][c]) for c in columns) + " |" for row in matrix]
        else:
            s = result["scope"]
            lines += [f"Scope tokens: precision {_f(s['precision'])}, recall {_f(s['recall'])}, F1 {_f(s['f1'])}; "
                      f"PCS (whole scope exactly right) {_f(s['pcs'])} over {s['cues']} cues."]
        comparator = entry["comparator"]
        lines += ["", f"Comparator on the same split: {comparator.get('name')} ({comparator.get('tool')}).", "",
                  "```json", json.dumps(comparator.get("selection"), indent=1, default=str)[:3000], "```", ""]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--markdown", type=Path)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args(argv)
    reports = {task: json.loads((OUT / task / "development-report.json").read_text(encoding="utf-8"))
               for task in TASKS if (OUT / task / "development-report.json").is_file()}
    seconds = task_seconds(reports)
    tasks: dict[str, dict] = {}
    summary = {"split": "selection", "held_out_opened": False, "tasks": tasks}
    for task, report in reports.items():
        record = json.loads((OUT / task / "frozen-candidate.json").read_text(encoding="utf-8"))
        if hashlib.sha256((OUT / task / "frozen-head.pt").read_bytes()).hexdigest() != record["weights_file_sha256"]:
            raise SystemExit(f"{task}: FROZEN_HEAD_FILE_CHANGED")
        tasks[task] = {"seconds": seconds[task], "candidates": candidate_rows(report), "frozen": record,
                                  "comparator": report["comparator_on_selection"], "recomputed": recompute(task, report, record)}
    if args.json:
        args.json.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    text = render(summary)
    if args.markdown:
        args.markdown.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
