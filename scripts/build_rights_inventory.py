"""Build review-required source/data/annotation/weight/asset records without granting rights."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import re
import importlib.metadata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.resource_rights import FIELDS, validate_inventory

NPM_LOCKFILES = (Path("package-lock.json"), Path("tools/asset-pipeline/package-lock.json"), Path("tools/browser-qa/package-lock.json"))


def review_record(identifier, kind, name, url=None, terms=None, version=None, sha=None):
    row = dict.fromkeys(FIELDS)
    row.update(resource_id=identifier, resource_type=kind, name=name, upstream_url=url, licence_name=terms,
               version_or_commit=version, file_hash=sha, rights_evidence=[], approval_status="REVIEW_REQUIRED")
    return row


def npm_records(root: Path) -> list[dict]:
    rows = {}
    for lock in NPM_LOCKFILES:
        path = root / lock
        if not path.is_file():
            continue
        raw = path.read_bytes()
        evidence = {"path": lock.as_posix(), "sha256": hashlib.sha256(raw).hexdigest()}
        for location, package in sorted(json.loads(raw)["packages"].items()):
            version = package.get("version")
            if "node_modules/" not in location or not version:
                continue
            name = location.rsplit("node_modules/", 1)[-1]
            identifier = f"npm:{name}:{version}"
            if identifier not in rows:
                rows[identifier] = review_record(identifier, "code", name, f"https://www.npmjs.com/package/{name}/v/{version}",
                                                 package.get("license"), version)
            if evidence not in rows[identifier]["rights_evidence"]:
                rows[identifier]["rights_evidence"].append(evidence)
    return list(rows.values())


def reconcile_npm(root: Path, existing: dict) -> dict:
    rows = validate_inventory(existing)["resources"]
    known = {row["resource_id"] for row in rows}
    additions = [row for row in npm_records(root) if row["resource_id"] not in known]
    return validate_inventory({**existing, "resources": [*rows, *additions]})


def build(root: Path = ROOT) -> dict:
    rows = []
    def add(identifier, kind, name, url=None, terms=None, version=None, sha=None):
        rows.append(review_record(identifier, kind, name, url, terms, version, sha))
    add("medtwin-owned-source", "code", "MedTwin source (ownership/licence review pending)")
    rows.extend(npm_records(root))
    requirements = root / "backend/requirements.txt"
    if requirements.is_file():
        for line in requirements.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^([A-Za-z0-9_.-]+)(?:\[[^\]]+\])?==([^;\s]+)", line)
            if not match: continue
            name, version = match.groups(); terms = None
            try:
                metadata = importlib.metadata.metadata(name)
                if metadata.get("Version") == version:
                    terms = metadata.get("License-Expression") or metadata.get("License")
                    if terms and len(terms) > 120: terms = "SEE_UPSTREAM_NOTICE"
            except importlib.metadata.PackageNotFoundError: pass
            add(f"python:{name}:{version}", "code", name, f"https://pypi.org/project/{name}/{version}/", terms, version)
    for dataset in json.loads((root / "dataset_registry/tasks.json").read_text(encoding="utf-8"))["datasets"]:
        license = dataset.get("license") or {}
        for kind in ("dataset", "annotations"):
            add(f"{dataset['id']}:{kind}", kind, dataset.get("name", dataset["id"]), license.get("source"), license.get("name"), dataset.get("version"))
    for model in json.loads((root / "model_registry/models.json").read_text(encoding="utf-8"))["models"]:
        bundle = model["artifact_bundle"]
        add(f"{model['model_id']}:weights", "weights", model.get("display_name", model["model_id"]), model.get("source_repository"), None, bundle.get("dataset_version"), bundle.get("checkpoint_sha256"))
    manifest = json.loads((root / "public/anatomy/manifest.json").read_text(encoding="utf-8"))
    for identifier, asset in manifest["variants"].items():
        source = asset.get("source") or {}
        add(f"anatomy:{identifier}", "anatomy_asset", asset["label"], source.get("source_url"), source.get("license_text"), None, source.get("sha256"))
    return validate_inventory({"schema_version": "medtwin.rights.v1", "notice": "Inventory only. Existing registry declarations are not independent approval; every new record requires hash-bound review.", "resources": rows})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--reconcile-npm", type=Path, metavar="EXISTING", help="Append missing npm versions while preserving existing records.")
    args = parser.parse_args()
    result = reconcile_npm(ROOT, json.loads(args.reconcile_npm.read_bytes())) if args.reconcile_npm else build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    print(json.dumps({"resources": len(result["resources"]), "review_required": sum(row["approval_status"] == "REVIEW_REQUIRED" for row in result["resources"])}))
