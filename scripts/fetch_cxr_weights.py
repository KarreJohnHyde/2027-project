"""Verify existing TorchXRayVision v1 weights without loading them. Acquisition is on hold."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.services.cxr_weights import WEIGHT_FILES, WEIGHT_SHA256, checkpoint_sha256  # noqa: E402


def verify(directory: Path) -> dict:
    files = {}
    for role, name in WEIGHT_FILES.items():
        try:
            actual = checkpoint_sha256(directory / name)
            status = "MATCH" if actual == WEIGHT_SHA256[role] else "MISMATCH"
        except FileNotFoundError:
            actual, status = None, "MISSING"
        except OSError:
            actual, status = None, "UNREADABLE"
        files[role] = {"filename": name, "sha256": actual, "expected": WEIGHT_SHA256[role], "status": status}
    return {"files": files, "integrity_verified": all(f["status"] == "MATCH" for f in files.values()),
            "strict_open_acquisition": "BLOCKED_UPSTREAM_RIGHTS"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--weights-dir", type=Path, default=ROOT / "artifacts/third_party/torchxrayvision")
    parser.add_argument("--verify-only", action="store_true", help="Return success only if all three local hashes match.")
    args = parser.parse_args(argv)
    result = verify(args.weights_dir)
    print(json.dumps(result, indent=2))
    if args.verify_only:
        return 0 if result["integrity_verified"] else 1
    print("Acquisition blocked. See docs/validation/CHEST_RADIOGRAPH_RESEARCH_MODEL.md for the lineage review.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
