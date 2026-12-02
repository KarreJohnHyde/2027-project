"""Offline evaluation; outputs aggregate scores, never reference values or transcriptions."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.document_field_evaluation import Artifact, evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gold", type=Path, required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists() or any(p.stat().st_size > 5*1024**2 for p in (args.gold, args.predictions)):
        parser.error("Use bounded inputs and a new output path")
    result = evaluate(Artifact.model_validate_json(args.gold.read_bytes()), Artifact.model_validate_json(args.predictions.read_bytes()))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    print(json.dumps({"status":result["status"], "documents":result["n"], "joint_precision":result["joint_precision"]}))


if __name__ == "__main__": main()
