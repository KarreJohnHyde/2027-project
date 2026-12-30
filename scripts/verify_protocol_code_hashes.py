#!/usr/bin/env python3
"""Pre-launch check: do the trainer files match the protocol's current receipt, byte for byte?

A V9 protocol records ``pre_run_receipts.training_code_sha256``, a map from repository-relative trainer files to the
SHA-256 of their working-tree bytes when the run was approved. The trainers themselves do not check it, so a launch
script calls this first and stops on any exit code other than 0.

Exit codes: 0 MATCH, 1 MISMATCH (a file changed or is missing), 2 REFUSED (no usable receipt, or an unsafe path).
Line endings count: the receipt is over the exact bytes, so a CRLF/LF rewrite is a mismatch.
Read-only: nothing is written.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

SHA256 = re.compile(r"[0-9a-f]{64}")


def _sha256(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _refused(protocol: Path, reason: str) -> dict:
    return {"protocol": str(protocol), "verdict": "REFUSED", "reason": reason, "mismatches": []}


def check(protocol: Path, root: Path, arm: str | None = None) -> dict:
    """Check the protocol's current receipt; with ``arm``, the ``arm_receipts`` entry whose candidate is ``arm``."""
    try:
        data = json.loads(protocol.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _refused(protocol, "PROTOCOL_UNREADABLE")
    if not isinstance(data, dict):
        return _refused(protocol, "PROTOCOL_UNREADABLE")
    if arm is None:
        receipts = data.get("pre_run_receipts")
    else:
        arms = [row for row in data.get("arm_receipts") or [] if isinstance(row, dict) and row.get("candidate") == arm]
        if len(arms) != 1:
            return _refused(protocol, f"ARM_RECEIPT_NOT_FOUND:{arm}")
        receipts = arms[0]
    bound = receipts.get("training_code_sha256") if isinstance(receipts, dict) else None
    if not isinstance(bound, dict) or not bound:
        return _refused(protocol, "TRAINING_CODE_RECEIPT_MISSING")
    base = root.resolve()
    rows = []
    for rel, digest in sorted(bound.items()):
        pure = PurePosixPath(str(rel))
        if (not isinstance(digest, str) or not SHA256.fullmatch(digest) or pure.is_absolute() or ".." in pure.parts
                or re.match(r"^[A-Za-z]:", str(rel)) or "\\" in str(rel)):
            return _refused(protocol, f"TRAINING_CODE_RECEIPT_INVALID:{rel}")
        target = (base / pure).resolve()
        if not target.is_relative_to(base):
            return _refused(protocol, f"TRAINING_CODE_RECEIPT_INVALID:{rel}")
        actual = _sha256(target)
        if actual != digest:
            rows.append({"file": str(rel), "bound": digest, "actual": actual})
    return {"protocol": str(protocol), "verdict": "MISMATCH" if rows else "MATCH", "files": len(bound),
            "mismatches": rows}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check trainer files against a protocol's training-code receipt.")
    parser.add_argument("--protocol", required=True, type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--arm", help="check the arm_receipts entry for this candidate instead of pre_run_receipts")
    args = parser.parse_args(argv)
    result = check(args.protocol, args.root, arm=args.arm)
    print(json.dumps(result, indent=1))
    return {"MATCH": 0, "MISMATCH": 1}.get(result["verdict"], 2)


if __name__ == "__main__":
    sys.exit(main())
