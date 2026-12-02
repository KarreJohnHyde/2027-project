"""Vercel Blob pilot for the three owner-approved anatomy assets (owner decision of 2026-11-16). Nothing else can be uploaded.

    python scripts/anatomy_blob_pilot.py                                      # plan only (default)
    python scripts/anatomy_blob_pilot.py --upload --prefix v2026-11-16        # upload with the Vercel CLI, then validate
    python scripts/anatomy_blob_pilot.py --validate --base-url https://<store>.public.blob.vercel-storage.com/v2026-11-16

The plan verifies each approved file against public/anatomy/manifest.json (SHA-256) and the licence inventory
(public-with-attribution only), and reports whether BLOB_READ_WRITE_TOKEN is configured; the token's value is never
read into output or passed on a command line (the Vercel CLI reads it from the environment). The token must belong to
a separate public store: the backend's private store holds encrypted upload copies and must never receive public files.

Validation of the uploaded files: HEAD and GET status, content type, Cache-Control, CORS for the site's origin, served
SHA-256 against the manifest, repeated download timings, and a 404 for a path that was not uploaded. With
--pricing (a JSON file of rates the owner confirmed from Vercel's current price list) a cost projection is added.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "public/anatomy/manifest.json"
INVENTORY = ROOT / "docs/implementation/2026-11-15/ANATOMY_ASSET_INVENTORY.json"
APPROVED = (
    "/anatomy/derived/heart-interior-dundee/preview.glb",
    "/anatomy/derived/brain-budi/standard.glb",
    "/anatomy/derived/liver-9darsh/standard.glb",
)
NOT_UPLOADED = "/anatomy/derived/heart-interior-dundee/standard.glb"  # redistributable, but not part of the pilot
PUBLIC_CLASSES = {"PUBLIC_WITH_ATTRIBUTION", "PUBLIC_WITH_ATTRIBUTION_SHARE_ALIKE"}
CACHE_SECONDS = 31_536_000  # one year; paths are versioned, so a changed file gets a new path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def plan() -> dict:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    recorded = {tier["url"]: (variant, tier) for variant in manifest["variants"].values() for tier in variant.get("tiers", {}).values()}
    inventory = {row["url"]: row for row in json.loads(INVENTORY.read_text(encoding="utf-8"))["files"] if row.get("url")}
    files = []
    for url in APPROVED:
        row, (variant, tier) = inventory[url], recorded[url]
        local = ROOT / "public" / url.lstrip("/")
        actual = sha256(local) if local.is_file() else None
        # The /attribution page lists author, licence and source from the manifest, which ships with the app itself.
        credit = {"author": variant["source"].get("author"), "licence": variant["source"].get("license_text") or variant["license"].get("id"),
                  "source_url": variant["source"].get("source_url")}
        files.append({"url": url, "licence": row["licence"], "redistribution": row["redistribution"], "attribution": credit,
                      "attribution_complete": all(credit.values()), "bytes": local.stat().st_size if local.is_file() else None,
                      "manifest_sha256": tier["sha256"], "local_sha256": actual,
                      "eligible": row["redistribution"] in PUBLIC_CLASSES and actual == tier["sha256"] and all(credit.values())})
    excluded = [row for row in inventory.values() if row["redistribution"] not in PUBLIC_CLASSES]
    return {"files": files, "all_eligible": all(item["eligible"] for item in files), "total_bytes": sum(item["bytes"] or 0 for item in files),
            "excluded_by_licence": sorted({(row["url"], row["redistribution"]) for row in excluded}),
            "token_configured": bool(os.environ.get("BLOB_READ_WRITE_TOKEN", "").strip()),
            "vercel_cli": shutil.which("vercel") is not None}


def upload(files: list[dict], prefix: str) -> dict:
    cli = shutil.which("vercel")
    uploaded = {}
    for item in files:
        pathname = f"{prefix.strip('/')}{item['url']}"
        # No --force: an existing pathname is reported, never replaced. No --add-random-suffix: the path is the version.
        result = subprocess.run([cli, "blob", "put", str(ROOT / "public" / item["url"].lstrip("/")), "--access", "public",
                                 "--pathname", pathname, "--content-type", "model/gltf-binary",
                                 "--cache-control-max-age", str(CACHE_SECONDS)], capture_output=True, text=True, timeout=900)
        urls = re.findall(r"https://\S+\.blob\.vercel-storage\.com/\S+", result.stdout + result.stderr)
        uploaded[item["url"]] = {"exit_code": result.returncode, "blob_url": urls[0].rstrip(".,)") if urls else None,
                                 "message": (result.stderr or result.stdout).strip().splitlines()[-1:] if result.returncode else None}
    return uploaded


def validate(base_url: str, files: list[dict], origin: str, repeats: int) -> dict:
    import httpx

    checks = []
    with httpx.Client(timeout=120, follow_redirects=False) as client:
        for item in files:
            target = base_url.rstrip("/") + item["url"]
            head = client.head(target, headers={"Origin": origin})
            timings, served = [], None
            for _ in range(repeats):
                started = time.perf_counter()
                body = client.get(target, headers={"Origin": origin})
                timings.append(time.perf_counter() - started)
                served = body
            seconds = statistics.median(timings)
            checks.append({
                "url": item["url"], "head_status": head.status_code, "get_status": served.status_code,
                "content_type": served.headers.get("content-type"), "cache_control": served.headers.get("cache-control"),
                "cors_allow_origin": served.headers.get("access-control-allow-origin"),
                "served_sha256_matches_manifest": hashlib.sha256(served.content).hexdigest() == item["manifest_sha256"],
                "bytes": len(served.content), "download_seconds_median": round(seconds, 3),
                "download_seconds_all": [round(value, 3) for value in timings],
                "throughput_mbit_s": round(len(served.content) * 8 / seconds / 1e6, 1) if seconds else None})
        missing = client.head(base_url.rstrip("/") + NOT_UPLOADED, headers={"Origin": origin})
    passed = all(check["head_status"] == check["get_status"] == 200 and check["content_type"] == "model/gltf-binary"
                 and check["served_sha256_matches_manifest"] and f"max-age={CACHE_SECONDS}" in (check["cache_control"] or "")
                 and check["cors_allow_origin"] in ("*", origin) for check in checks) and missing.status_code == 404
    return {"base_url": base_url, "origin": origin, "files": checks, "not_uploaded_path": {"url": NOT_UPLOADED, "head_status": missing.status_code},
            "all_checks_passed": passed}


def projection(pricing: dict, pilot_bytes: int) -> dict:
    """Monthly cost for the stated scenarios from owner-confirmed rates (no rate is assumed here)."""
    inventory = json.loads(INVENTORY.read_text(encoding="utf-8"))["files"]
    public_bytes = sum(row.get("actual_bytes") or 0 for row in inventory if row["redistribution"] in PUBLIC_CLASSES)
    gb = 1e9 if pricing.get("gb_is_decimal", True) else 2 ** 30
    rows = []
    miss = float(pricing.get("cache_miss_ratio", 1.0))
    for name, stored, downloads in (("pilot, 1,000 full downloads", pilot_bytes, 1000),
                                    ("pilot, 10,000 full downloads", pilot_bytes, 10_000),
                                    ("all public files, 1,000 full downloads", public_bytes, 1000)):
        transfer = stored * downloads
        files = 3 if stored == pilot_bytes else sum(1 for row in inventory if row["redistribution"] in PUBLIC_CLASSES)
        costs = {"storage": stored / gb * pricing["storage_per_gb_month"],
                 "blob_data_transfer": transfer / gb * pricing["data_transfer_per_gb"],
                 "fast_origin_transfer_on_misses": transfer * miss / gb * pricing.get("fast_origin_transfer_per_gb", 0.0),
                 "simple_operations_on_misses": files * downloads * miss / 1e6 * pricing.get("simple_operations_per_million", 0.0)}
        rows.append({"scenario": name, "stored_gb": round(stored / gb, 3), "transfer_gb": round(transfer / gb, 1),
                     "cache_miss_ratio": miss, **{key: round(value, 2) for key, value in costs.items()},
                     "total": round(sum(costs.values()), 2),
                     "hobby_included_transfer_gb": pricing.get("hobby_included_transfer_gb"),
                     "note": "before included allowances and CDN request charges; one-time upload operations not included"})
    return {"pricing_source": pricing.get("source"), "pricing_region": pricing.get("region"),
            "pricing_confirmed_by_owner_on": pricing.get("confirmed_on"), "rows": rows}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--upload", action="store_true")
    parser.add_argument("--validate", action="store_true")
    parser.add_argument("--prefix", default=f"v{datetime.now(timezone.utc):%Y-%m-%d}")
    parser.add_argument("--base-url")
    parser.add_argument("--origin", default="http://127.0.0.1:4317")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--pricing", type=Path)
    parser.add_argument("--out", type=Path, default=ROOT / f"artifacts/asset-host-check-{datetime.now(timezone.utc):%Y-%m-%d}/blob-pilot.json")
    args = parser.parse_args()
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "plan": plan()}
    print(json.dumps({key: value for key, value in report["plan"].items() if key != "excluded_by_licence"}, indent=2))
    if args.upload or args.validate:
        if not report["plan"]["all_eligible"]:
            print("REFUSED: an approved file does not match its manifest checksum or licence class.")
            return 2
    if args.upload:
        if not report["plan"]["token_configured"] or not report["plan"]["vercel_cli"]:
            print("BLOCKED: set BLOB_READ_WRITE_TOKEN for the public anatomy store in this environment (never in chat) and install the Vercel CLI.")
            return 3
        report["upload"] = upload(report["plan"]["files"], args.prefix)
        print(json.dumps(report["upload"], indent=2))
        first = next(iter(report["upload"].values()))["blob_url"]
        if all(item["exit_code"] == 0 for item in report["upload"].values()) and first:
            args.base_url = first.split("/anatomy/")[0]
            args.validate = True
    if args.validate:
        if not args.base_url:
            parser.error("--validate needs --base-url (the store URL with the version prefix)")
        report["validation"] = validate(args.base_url, report["plan"]["files"], args.origin, args.repeats)
        print(json.dumps(report["validation"], indent=2))
    if args.pricing:
        report["cost_projection"] = projection(json.loads(args.pricing.read_text(encoding="utf-8")), report["plan"]["total_bytes"])
        print(json.dumps(report["cost_projection"], indent=2))
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0 if report.get("validation", {}).get("all_checks_passed", True) else 1


if __name__ == "__main__":
    sys.exit(main())
