"""Build review-required source/data/annotation/weight/asset records without granting rights."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import re
import importlib.metadata

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.resource_rights import FIELDS, validate_inventory


def build(root: Path = ROOT) -> dict:
    rows = []
    def add(identifier, kind, name, url=None, terms=None, version=None, sha=None):
        row = dict.fromkeys(FIELDS)
        row.update(resource_id=identifier, resource_type=kind, name=name, upstream_url=url, licence_name=terms,
                   version_or_commit=version, file_hash=sha, rights_evidence=[], approval_status="REVIEW_REQUIRED")
        rows.append(row)
    add("medtwin-owned-source", "code", "MedTwin source (ownership/licence review pending)")
    lock = root / "package-lock.json"
    if lock.is_file():
        for path, package in sorted(json.loads(lock.read_text(encoding="utf-8")).get("packages", {}).items()):
            if not path or "node_modules/" not in path: continue
            name = path.rsplit("node_modules/", 1)[-1]
            identifier = f"npm:{name}:{package.get('version', 'unknown')}"
            if any(r["resource_id"] == identifier for r in rows): continue
            add(identifier, "code", name, f"https://www.npmjs.com/package/{name}", package.get("license"), package.get("version"))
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
    args = parser.parse_args()
    result = build()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    print(json.dumps({"resources": len(result["resources"]), "approved": 0}))
