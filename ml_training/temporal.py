"""Evaluate frozen chronological baselines offline; creates no models or activations."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main():
    from app.services.temporal_evaluation import Protocol, evaluate
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError("NEW_OUTPUT_REQUIRED")
    if args.protocol.stat().st_size > 10*1024**2:
        raise ValueError("PROTOCOL_TOO_LARGE")
    protocol = Protocol.model_validate_json(args.protocol.read_bytes())
    if protocol.evidence_kind != "SYNTHETIC_SOFTWARE_TEST":
        from ml_training.volumetric_manifest import enforce_training_license
        enforce_training_license({"dataset_id": protocol.dataset_id})
    result = evaluate(protocol)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
        handle.write("\n")
    print(json.dumps({"status": result["status"], "n": result["n"], "live_forecast_eligible": False}))


if __name__ == "__main__":
    main()
