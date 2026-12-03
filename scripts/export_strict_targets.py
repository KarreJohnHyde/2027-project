"""Export the current research target ledger. Stdout is the default destination."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services import model_registry  # noqa: E402
from app.services.strict_targets import EligibilityBenchmark, Evaluation, Protocol, catalogue, register_freeze  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Create a new JSON file; an existing artifact is preserved.")
    mode = parser.add_mutually_exclusive_group()
    schemas = {"protocol": Protocol, "evaluation": Evaluation, "eligibility": EligibilityBenchmark}
    mode.add_argument("--schema", choices=schemas, help="Print the input contract instead of the ledger.")
    mode.add_argument("--freeze", metavar="MODEL_ID", help="Enroll an already registered protocol before opening a fresh cohort.")
    args = parser.parse_args()
    if args.freeze:
        model = next((m for m in model_registry._load_registry()["models"] if m["model_id"] == args.freeze), None)
        if model is None:
            parser.error("Model ID is absent from the registry.")
        payload = register_freeze(model_registry.PROJECT_ROOT, model).model_dump(mode="json")
    else:
        payload = schemas[args.schema].model_json_schema() if args.schema else catalogue(details=True)
    serialized = json.dumps(payload, ensure_ascii=True, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x", encoding="utf-8") as target:
            target.write(serialized)
    else:
        sys.stdout.write(serialized)


if __name__ == "__main__":
    main()
