"""Propose rights evidence for the package records (code) in rights_registry/resources.json from installed packages.

Read-only. For each npm or Python package record it finds the installed package at the recorded version, reads the
licence the package declares and hashes its licence files. It never edits the registry and never sets an approval
status, reviewer or review date: a declared licence is evidence for a reviewer, not a rights decision.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import re
from email.parser import Parser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LICENCE_FILE = re.compile(r"^(LICEN[CS]E|COPYING)([-_.].*)?$", re.IGNORECASE)


def _relative(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _licence_files(root: Path, directory: Path) -> list[dict]:
    return [{"path": _relative(root, path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in sorted(directory.iterdir()) if path.is_file() and not path.is_symlink() and LICENCE_FILE.match(path.name)]


def npm_licence(manifest: dict) -> str | None:
    declared = manifest.get("license")
    if isinstance(declared, dict):
        declared = declared.get("type")
    if not declared and isinstance(manifest.get("licenses"), list):
        declared = " OR ".join(str(item.get("type")) for item in manifest["licenses"] if isinstance(item, dict) and item.get("type")) or None
    return declared if isinstance(declared, str) and declared else None


SKIPPED_FOLDERS = {"node_modules", ".git", ".cache", ".venv", "artifacts", "_derived", "dist"}


def workspace_roots(root: Path) -> list[Path]:
    """The project root and every folder up to two levels down with its own package.json (tools/browser-qa, ...)."""
    found = [root]
    for pattern in ("*/package.json", "*/*/package.json"):
        found += [path.parent for path in sorted(root.glob(pattern))
                  if not SKIPPED_FOLDERS & set(path.relative_to(root).parts) and not path.parent.is_symlink()]
    return found


def npm_index(root: Path) -> dict[tuple[str, str], list[Path]]:
    """Every installed npm package by (name, version) in each workspace, including copies nested below other packages."""
    index: dict[tuple[str, str], list[Path]] = collections.defaultdict(list)
    pending = [workspace / "node_modules" for workspace in workspace_roots(root)]
    while pending:
        modules = pending.pop()
        if not modules.is_dir() or modules.is_symlink():
            continue
        for entry in sorted(modules.iterdir()):
            if entry.is_symlink() or not entry.is_dir():
                continue
            packages = sorted(p for p in entry.iterdir() if p.is_dir() and not p.is_symlink()) if entry.name.startswith("@") else [entry]
            for package in packages:
                manifest = package / "package.json"
                if manifest.is_file():
                    data = json.loads(manifest.read_text(encoding="utf-8"))
                    if isinstance(data.get("name"), str) and isinstance(data.get("version"), str):
                        index[(data["name"], data["version"])].append(package)
                pending.append(package / "node_modules")
    return index


def _normalise(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def python_licence(metadata: dict[str, list[str]]) -> tuple[str | None, str | None]:
    """The licence a distribution declares, preferring License-Expression, then License, then a licence classifier."""
    for field in ("License-Expression", "License"):
        value = next((v.strip() for v in metadata.get(field, []) if v.strip() and v.strip().upper() != "UNKNOWN"), None)
        if value:
            return value, field
    classifier = next((c.split("::")[-1].strip() for c in metadata.get("Classifier", []) if c.startswith("License ::")), None)
    return (classifier, "Classifier") if classifier else (None, None)


def python_index(site_packages: Path) -> dict[str, list[tuple[str, Path, dict[str, list[str]]]]]:
    index: dict[str, list[tuple[str, Path, dict[str, list[str]]]]] = collections.defaultdict(list)
    for info in sorted(site_packages.glob("*.dist-info")) if site_packages.is_dir() else []:
        source = info / "METADATA"
        if not source.is_file():
            continue
        message = Parser().parsestr(source.read_text(encoding="utf-8", errors="replace"), headersonly=True)
        metadata = {key: message.get_all(key) or [] for key in set(message.keys())}
        name, version = (metadata.get("Name") or [""])[0], (metadata.get("Version") or [""])[0]
        if name and version:
            index[_normalise(name)].append((version, info, metadata))
    return index


def _python_evidence(root: Path, info: Path, metadata: dict[str, list[str]]) -> list[dict]:
    named = [info / "licenses" / name for name in metadata.get("License-File", [])] + [info / name for name in metadata.get("License-File", [])]
    files = [path for path in named if path.is_file() and not path.is_symlink()]
    if not files:
        return _licence_files(root, info) + (_licence_files(root, info / "licenses") if (info / "licenses").is_dir() else [])
    return [{"path": _relative(root, path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()} for path in dict.fromkeys(files)]


def _missing(resource_id: str, installed: list[str]) -> dict:
    if installed:
        return {"resource_id": resource_id, "status": "VERSION_DIFFERS", "installed_versions": sorted(installed), "declared_licence": None, "evidence": []}
    return {"resource_id": resource_id, "status": "NOT_INSTALLED", "declared_licence": None, "evidence": []}


def propose(root: Path, registry: Path, site_packages: Path) -> dict:
    root = root.resolve()
    resources = json.loads(registry.read_text(encoding="utf-8"))["resources"]
    npm, python = npm_index(root), python_index(site_packages.resolve())
    proposals = []
    for resource in (r for r in resources if r["resource_type"] == "code"):
        resource_id = resource["resource_id"]
        ecosystem, _, rest = resource_id.partition(":")
        name, _, version = rest.rpartition(":")
        if ecosystem == "npm" and name:
            locations = npm.get((name, version), [])
            if not locations:
                proposals.append(_missing(resource_id, [v for (n, v) in npm if n == name]))
                continue
            package = min(locations, key=lambda path: (len(path.parts), path.as_posix()))
            manifest = json.loads((package / "package.json").read_text(encoding="utf-8"))
            proposals.append({"resource_id": resource_id, "status": "FOUND_AT_RECORDED_VERSION", "location": _relative(root, package),
                              "declared_licence": npm_licence(manifest), "licence_source": "package.json",
                              "evidence": _licence_files(root, package)})
        elif ecosystem == "python" and name:
            matches = python.get(_normalise(name), [])
            found = next(((info, metadata) for v, info, metadata in matches if v == version), None)
            if found is None:
                proposals.append(_missing(resource_id, [v for v, _, _ in matches]))
                continue
            info, metadata = found
            licence, source = python_licence(metadata)
            proposals.append({"resource_id": resource_id, "status": "FOUND_AT_RECORDED_VERSION", "location": _relative(root, info),
                              "declared_licence": licence, "licence_source": source, "evidence": _python_evidence(root, info, metadata)})
        else:
            proposals.append({"resource_id": resource_id, "status": "NOT_A_PACKAGE", "declared_licence": None, "evidence": []})
    return {"schema_version": "medtwin.rights-package-evidence.v1", "proposal_only": True,
            "notice": "Declared licences and hashed licence files of installed packages, for a reviewer. Nothing here approves "
                      "a resource; approval status, reviewer and review date stay with the owner's review.",
            "counts": dict(sorted(collections.Counter(p["status"] for p in proposals).items())), "proposals": proposals}


def _site_packages(root: Path) -> Path:
    for candidate in (root / ".venv/Lib/site-packages", *sorted(root.glob(".venv/lib/python*/site-packages"))):
        if candidate.is_dir():
            return candidate
    return root / ".venv/Lib/site-packages"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--registry", type=Path, default=ROOT / "rights_registry/resources.json")
    args = parser.parse_args()
    report = propose(ROOT, args.registry, _site_packages(ROOT))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(json.dumps(report["counts"]))


if __name__ == "__main__":
    main()
