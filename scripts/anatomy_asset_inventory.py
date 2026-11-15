"""Inventory of the anatomy model files referenced by public/anatomy/manifest.json and atlas-index.json (metadata only).

For every referenced file (each variant detail tier and each atlas chunk tier): system and structure set, variant and
tier, URL, recorded and actual size and SHA-256, triangle count, licence and redistribution class, attribution source,
whether the file is present on this machine, whether Git tracks it, a structural GLB check (magic, version, declared
length, JSON chunk, required extensions) and the detail tiers available. Files on disk that no manifest references are
listed separately. A manifest entry alone never counts as availability: "present_locally" and "in_git" are measured.

Browser rendering is verified separately (tools/browser-qa); this script does not load models in a browser.
  python scripts/anatomy_asset_inventory.py --out docs/implementation/2026-11-15
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public"
REDISTRIBUTION = {"ATTRIBUTION": "PUBLIC_WITH_ATTRIBUTION", "ATTRIBUTION_SHARE_ALIKE": "PUBLIC_WITH_ATTRIBUTION_SHARE_ALIKE",
                  "NON_COMMERCIAL_SHARE_ALIKE": "PUBLIC_NON_COMMERCIAL_ONLY", "NON_COMMERCIAL_WITH_ATTRIBUTION": "PUBLIC_NON_COMMERCIAL_ONLY",
                  "LOCAL_RESEARCH_ONLY_NO_STANDALONE_REDISTRIBUTION": "RESTRICTED_NO_REDISTRIBUTION", "PUBLIC_DOMAIN": "PUBLIC"}
# When a record has no redistribution class, it follows from the licence itself.
BY_LICENCE = {"CC-BY-4.0": "PUBLIC_WITH_ATTRIBUTION", "CC-BY-SA-4.0": "PUBLIC_WITH_ATTRIBUTION_SHARE_ALIKE", "CC-BY-NC-4.0": "PUBLIC_NON_COMMERCIAL_ONLY",
              "CC-BY-NC-SA-4.0": "PUBLIC_NON_COMMERCIAL_ONLY", "CC0-1.0": "PUBLIC", "SKETCHFAB-STANDARD": "RESTRICTED_NO_REDISTRIBUTION"}


def redistribution(licence: dict) -> str:
    declared = licence.get("redistribution")
    if declared in REDISTRIBUTION:
        return REDISTRIBUTION[declared]
    return BY_LICENCE.get(licence.get("id"), f"REVIEW_REQUIRED ({declared or licence.get('id')})")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def glb_check(path: Path) -> dict:
    with path.open("rb") as handle:
        header = handle.read(20)
        if len(header) < 20:
            return {"glb_valid": False, "glb_problem": "file shorter than a GLB header"}
        magic, version, length = struct.unpack("<4sII", header[:12])
        chunk_length, chunk_type = struct.unpack("<I4s", header[12:20])
        if magic != b"glTF" or version != 2:
            return {"glb_valid": False, "glb_problem": "not a glTF 2.0 binary"}
        if length != path.stat().st_size:
            return {"glb_valid": False, "glb_problem": f"declared length {length} differs from file size"}
        if chunk_type != b"JSON":
            return {"glb_valid": False, "glb_problem": "first chunk is not JSON"}
        document = json.loads(handle.read(chunk_length))
    return {"glb_valid": True, "glb_problem": None, "extensions_required": sorted(document.get("extensionsRequired", [])),
            "meshes": len(document.get("meshes", [])), "materials": len(document.get("materials", []))}


def tracked_paths() -> set[str]:
    out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "public/anatomy"], capture_output=True, text=True).stdout
    return {line.strip() for line in out.splitlines() if line.strip()}


def file_row(base: dict, tier: str, info: dict, tracked: set[str]) -> dict:
    url = info["url"]
    path = PUBLIC / url.lstrip("/")
    present = path.is_file()
    row = {**base, "tier": tier, "url": url, "recorded_bytes": info.get("bytes"), "recorded_sha256": info.get("sha256"),
           "triangles": info.get("triangles"), "present_locally": present, "in_git": f"public/{url.lstrip('/')}" in tracked}
    if present:
        actual = sha256(path)
        row.update(actual_bytes=path.stat().st_size, actual_sha256=actual, checksum_matches=actual == info.get("sha256"), **glb_check(path))
    else:
        row.update(actual_bytes=None, actual_sha256=None, checksum_matches=None, glb_valid=None, glb_problem="not present on this machine")
    row["storage"] = "Git" if row["in_git"] else "local workspace only (not in Git)" if present else "missing"
    return row


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    manifest = json.loads((PUBLIC / "anatomy/manifest.json").read_text(encoding="utf-8"))
    atlas = json.loads((PUBLIC / "anatomy/atlas-index.json").read_text(encoding="utf-8"))
    tracked = tracked_paths()
    rows = []
    for variant in manifest["variants"].values():
        licence = variant.get("license") or {}
        base = {"kind": "variant", "system": variant["system_id"], "asset_id": variant["id"], "label": variant["label"],
                "licence": licence.get("id"), "commercial_use": licence.get("commercial_use"), "share_alike": licence.get("share_alike"),
                "redistribution": redistribution(licence),
                "attribution_source": (variant.get("source") or {}).get("title") or (variant.get("source") or {}).get("relative_path"),
                "registration": (variant.get("registration") or {}).get("representation_level"),
                "tiers_declared": ",".join(sorted(variant.get("tiers", {})))}
        for tier, info in sorted(variant.get("tiers", {}).items()):
            rows.append(file_row(base, tier, info, tracked))
    atlas_licence = next((a.get("license") for a in atlas.get("assets", []) if isinstance(a, dict) and a.get("license")), None) if isinstance(atlas.get("assets"), list) else None
    for chunk in atlas.get("chunks", []):
        lic = atlas_licence if isinstance(atlas_licence, dict) else {}
        base = {"kind": "atlas_chunk", "system": chunk.get("system"), "asset_id": chunk["id"], "label": f"atlas chunk {chunk['id']}",
                "licence": lic.get("id"), "commercial_use": lic.get("commercial_use"), "share_alike": lic.get("share_alike"),
                "redistribution": redistribution(lic),
                "attribution_source": manifest.get("atlas_attribution_url"), "registration": "L1_GENERIC_REFERENCE",
                "tiers_declared": ",".join(sorted(k for k in chunk if isinstance(chunk[k], dict) and "url" in chunk[k]))}
        for tier in ("standard", "economy", "preview"):
            if isinstance(chunk.get(tier), dict) and chunk[tier].get("url"):
                rows.append(file_row(base, tier, chunk[tier], tracked))
    referenced = {PUBLIC / r["url"].lstrip("/") for r in rows}
    orphans = sorted(str(p.relative_to(ROOT)) for p in (PUBLIC / "anatomy").rglob("*.glb") if p not in referenced)
    present = [r for r in rows if r["present_locally"]]
    summary = {"referenced_files": len(rows), "present_locally": len(present), "missing_locally": len(rows) - len(present),
               "in_git": sum(r["in_git"] for r in rows), "checksum_mismatches": sum(r["checksum_matches"] is False for r in rows),
               "invalid_glb": sum(r["glb_valid"] is False for r in rows), "bytes_present": sum(r["actual_bytes"] or 0 for r in present),
               "by_redistribution": {k: sum(r["redistribution"] == k for r in rows) for k in sorted({r["redistribution"] for r in rows})},
               "unreferenced_glb_on_disk": len(orphans)}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "ANATOMY_ASSET_INVENTORY.json").write_text(json.dumps({"summary": summary, "files": rows, "unreferenced_glb_on_disk": orphans},
                                                                      indent=2) + "\n", encoding="utf-8")
    fields = ["kind", "system", "asset_id", "label", "tier", "url", "recorded_bytes", "actual_bytes", "recorded_sha256", "checksum_matches",
              "triangles", "licence", "commercial_use", "share_alike", "redistribution", "attribution_source", "registration", "tiers_declared",
              "present_locally", "in_git", "storage", "glb_valid", "glb_problem"]
    with (args.out / "ANATOMY_ASSET_INVENTORY.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
