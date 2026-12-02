"""Evaluate local binary prediction receipts and sign privacy-bounded site aggregates.

No patient rows are transmitted. The coordinator key must be obtained separately.
Existing keys are read from local files; this command never creates credentials.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.schemas.research_lab import BinaryOutcome, SiteAggregate  # noqa: E402


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def read_json(path, limit):
    if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= limit:
        raise ValueError("BOUNDED_REGULAR_INPUT_REQUIRED")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def evaluate(package, coordinator_key, site_id, rows, signing_key):
    public = Ed25519PublicKey.from_public_bytes(coordinator_key)
    payload = package["package"]
    public.verify(bytes.fromhex(package["signature"]), canonical(payload))
    if package["sha256"] != hashlib.sha256(canonical(payload)).hexdigest():
        raise ValueError("PACKAGE_DIGEST_MISMATCH")
    if payload.get("schema_version") != "medtwin.site-evaluation-package.v1" or payload.get("task") != "binary_classification" or payload.get("clinical_activation") is not False:
        raise ValueError("UNSUPPORTED_EVALUATION_PACKAGE")
    if site_id not in payload["site_ids"]:
        raise ValueError("SITE_NOT_AUTHORIZED_BY_PACKAGE")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 2000:
        raise ValueError("ONE_TO_2000_LOCAL_PREDICTION_ROWS_REQUIRED")
    parsed = [BinaryOutcome.model_validate(row) for row in rows]
    if len({r.subject for r in parsed}) != len(parsed):
        raise ValueError("DUPLICATE_LOCAL_SUBJECT")
    counts = dict(true_positive=0, true_negative=0, false_positive=0, false_negative=0, refused=0)
    for row in parsed:
        if row.refused:
            counts["refused"] += 1
            continue
        if row.outcome is None:
            raise ValueError("ADJUDICATED_OUTCOMES_REQUIRED_FOR_AGGREGATE")
        key = ("true_positive" if row.prediction else "false_negative") if row.outcome else ("false_positive" if row.prediction else "true_negative")
        counts[key] += 1
    floor = payload["minimum_cell_size"]
    if type(floor) is not int or not 5 <= floor <= 100 or sum(counts.values()) < floor or any(0 < n < floor for n in counts.values()):
        raise ValueError("RARE_CELLS_REFUSED_KEEP_DATA_LOCAL")
    aggregate = SiteAggregate.model_validate({"schema_version": "medtwin.site-aggregate.v1", "network_id": payload["network_id"],
        "site_id": site_id, "checkpoint_sha256": payload["checkpoint_sha256"], "protocol_sha256": payload["protocol_sha256"], **counts}).model_dump()
    signature = Ed25519PrivateKey.from_private_bytes(signing_key).sign(canonical(aggregate)).hex()
    return {"aggregate": aggregate, "signature": signature}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--coordinator-public-key", type=Path, required=True, help="Trusted 32-byte raw Ed25519 public key")
    parser.add_argument("--site-private-key", type=Path, required=True, help="Existing 32-byte raw Ed25519 private key")
    parser.add_argument("--site-id", required=True)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument("--authorized-deidentified-input", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.authorized_deidentified_input or args.output.exists():
        parser.error("Authorized de-identified local input and a new output path are required")
    try:
        for key in [args.coordinator_public_key, args.site_private_key]:
            if key.is_symlink() or not key.is_file() or key.stat().st_size != 32:
                raise ValueError("KEY_FILE_MUST_CONTAIN_32_RAW_BYTES")
        result = evaluate(read_json(args.package, 65536), args.coordinator_public_key.read_bytes(), args.site_id,
                          read_json(args.predictions, 512*1024), args.site_private_key.read_bytes())
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(result, handle, indent=2)
    except (ValueError, KeyError, OSError, InvalidSignature):
        parser.exit(2, "Local site evaluation refused: check signatures, schema, keys and minimum cell sizes.\n")
    print(json.dumps({"state": "LOCAL_AGGREGATE_SIGNED", "raw_rows_transmitted": False,
                      "aggregate_sha256": hashlib.sha256(canonical(result["aggregate"])).hexdigest()}))


if __name__ == "__main__":
    main()
