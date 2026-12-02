"""Judge a development run's final held-out test against its predeclared protocol (write-once verdict).

Supports the two protocol-bound trainers with a once-only final test:
  segmentation  (ml_training/segment.py --final-test): primary = test mean foreground Dice per image
  classification (ml_training/classification_development.py --final-test): primary = test accuracy
The protocol must declare `baseline` and its numeric success thresholds under `decision` (target and baseline value);
this script never infers a threshold from the result.

Usage: python scripts/judge_development_run.py --run <run dir> --protocol <protocol json> --output <verdict json>
"""
from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

PRIMARY = {"segmentation": ("mean_foreground_dice_per_image", "mean_foreground_dice_per_image"),
           "classification": ("accuracy", "accuracy")}


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def judge(report: dict, protocol: dict, *, target: float, baseline: float) -> dict:
    test = report.get("held_out_test") or {}
    if test.get("status") != "EVALUATED_ONCE":
        return {"verdict": "NOT_EVALUABLE", "reason": "NO_ONCE_ONLY_TEST_RESULT"}
    kind = "segmentation" if "mean_foreground_dice_per_image" in test else "classification"
    metric, interval_key = PRIMARY[kind]
    value = test[metric]
    interval = (test.get("confidence_intervals_95") or {}).get(interval_key) or {}
    lower = interval.get("low") if interval.get("status") == "COMPUTED" else None
    target_met = value >= target
    improvement = lower is not None and lower > baseline
    if target_met and improvement:
        verdict = "PASSED_DECLARED_TARGET"
    elif improvement:
        verdict = "IMPROVED_BUT_BELOW_TARGET"
    elif target_met:
        verdict = "TARGET_MET_IMPROVEMENT_NOT_ESTABLISHED"
    else:
        verdict = "FAILED_DECLARED_TARGET"
    return {"verdict": verdict, "task": kind, "metric": metric, "value": value, "interval_95": interval,
            "target": target, "target_met": target_met, "baseline": baseline, "improvement_over_baseline_established": improvement,
            "n_test": test.get("n_images"), "protocol_id": protocol.get("protocol_id")}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", type=float, required=True, help="The protocol's declared target for the primary metric")
    parser.add_argument("--baseline", type=float, required=True, help="The protocol's declared baseline value")
    args = parser.parse_args(argv)
    if args.output.exists():
        raise SystemExit("Verdicts are write-once; choose a new output path.")
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    snapshot = json.loads((args.run / "source-snapshot.json").read_text(encoding="utf-8"))
    bound = snapshot.get("protocol") or (snapshot.get("initialization") or {}).get("protocol") or {}
    if bound.get("sha256") != sha256(args.protocol):
        raise SystemExit("PROTOCOL_HASH_DOES_NOT_MATCH_THE_RUN")
    report = json.loads((args.run / "report.json").read_text(encoding="utf-8"))
    verdict = judge(report, protocol, target=args.target, baseline=args.baseline)
    verdict.update(judged_at=datetime.now(timezone.utc).isoformat(timespec="seconds"), run=str(args.run),
                   report_sha256=sha256(args.run / "report.json"), protocol_sha256=bound["sha256"],
                   registry_promotion="NOT_PERFORMED; requires the owner's decision")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(verdict, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: verdict[k] for k in ("verdict", "metric", "value", "interval_95", "target", "baseline") if k in verdict}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
