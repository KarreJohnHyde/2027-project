"""Seal a new candidate directory or verify one. Never modifies a model registry."""
import argparse
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ml_training.candidate_bundle import seal, verify


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--expected-bundle-sha256", help="Expected manifest hash from a separate review record")
    parser.add_argument("--sources", type=Path, help="JSON object: exact role names to local source paths")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model-id")
    parser.add_argument("--version")
    args = parser.parse_args()
    if args.verify:
        if args.sources or args.output: parser.error("Verify mode takes no mutation arguments")
        result = verify(args.verify, args.expected_bundle_sha256)
    else:
        if not all((args.sources, args.output, args.model_id, args.version)): parser.error("Provide sources, output, model-id and version")
        if args.sources.stat().st_size > 128*1024: parser.error("Source manifest exceeds budget")
        result = seal(json.loads(args.sources.read_text(encoding="utf-8-sig")), args.output, model_id=args.model_id, version=args.version)
    print(json.dumps(result))


if __name__ == "__main__": main()
