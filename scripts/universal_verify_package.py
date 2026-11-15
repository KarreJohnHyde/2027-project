"""Verify the 2026-11-13 universal requirement/evidence package without producing clinical claims (version-aware).

Earlier versions delegated to the completion verifier whenever the completion package existed, so the universal
package itself was never checked. This verifies the universal package: its recorded verification results and
requirement records (semantic checks), and its source and registry hashes against its recorded revision
(scripts/evidence_packages.py, historical mode). Files changed since the package are reported separately. The
result is written to artifacts/evidence-verifications/ (or --output), never into the package directory.
Exit 0 VERIFIED, 2 HISTORICAL_REPRODUCTION_UNAVAILABLE as the only gap, 1 otherwise.
"""
import argparse
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import evidence_packages  # noqa: E402

OUT = ROOT / "artifacts/universal-2026-11-13"


def semantic_checks(manifest: dict) -> list[dict]:
    checks = []
    def check(name, passed):
        checks.append({"name": name, "passed": bool(passed)})
    check("No clinical activation or publication claimed", manifest["clinical_activation"] is False and manifest["published"] is False)
    with (ROOT / "docs/universal/requirements.csv").open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    check("All24 requirements present exactly once", sorted(r["id"] for r in rows) == [f"U-{n:03d}" for n in range(1, 25)])
    for row in rows:
        for column in ("implementation_paths", "test_paths", "evidence_paths"):
            check(f"{row['id']} {column} resolve", all((ROOT / name).exists() for name in row[column].split(";")))
        check(f"{row['id']} has explicit scope or blocker", bool(row["blocker"].strip()))
    backend = manifest["verification"]["backend"]
    check("Recorded full backend suite completed without failures", backend["complete"] and backend["failed"] == 0 and backend["passed"] == 1014 and backend["skipped"] == 5)
    for key in ("browser", "imaging_browser", "live_api"):
        result = manifest["verification"][key]
        check(f"Recorded {key} checks all passed", result["status"] == "VERIFIED" and result["passed"] == result["total"] and not result["failure"])
    check("Recorded registry hash is the preserved 2026-11-13 registry", manifest["registry_sha256_preserved"] == evidence_packages.REVIEW_REGISTRY_SHA256)
    return checks


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    manifest = json.loads((OUT / "run-manifest.json").read_text(encoding="utf-8"))
    checks = semantic_checks(manifest)
    historical = evidence_packages.verify_historical(OUT)
    status, code = evidence_packages.combine(checks, historical)
    report = {"schema_version": "medtwin.universal-package-verification.v2", "package": "artifacts/universal-2026-11-13", "status": status,
              "scope": "HISTORICAL_EVIDENCE_MANIFEST_NOT_CLINICAL_VALIDATION", "passed": sum(c["passed"] for c in checks), "total": len(checks),
              "checks": checks, "historical": evidence_packages.historical_summary(historical)}
    target = evidence_packages.write_result(report, args.output, "universal-2026-11-13-package")
    print(json.dumps({k: v for k, v in report.items() if k not in ("checks", "historical")} | {"historical_status": historical["status"], "output": str(target)}))
    failed = [c for c in checks if not c["passed"]]
    if failed:
        print(json.dumps(failed))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
