"""Inspect or assemble an allowlisted research artifact bundle. Never publish or include Git metadata."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request
import re

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.resource_rights import gate_file

ALLOWED = {
    "source": {".py", ".ts", ".tsx", ".js", ".mjs", ".css", ".html", ".json", ".yml", ".yaml", ".toml", ".txt"},
    "documentation": {".md", ".json", ".cff"},
    "synthetic_fixture": {".json", ".csv", ".txt", ".mjs", ".glb"},
    "weights": {".pt", ".pth", ".onnx", ".safetensors"}, "anatomy_asset": {".glb", ".gltf", ".png", ".webp"},
}


def git(root, *args):
    result = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return result.returncode, result.stdout.strip()


def hosted_ci(sha):
    url = f"https://api.github.com/repos/KarreJohnHyde/2027-project/actions/runs?head_sha={sha}&per_page=10"
    with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vnd.github+json", "User-Agent": "MedTwin-research-release-audit"}), timeout=15) as response:
        raw = response.read(2*1024**2 + 1)
    if len(raw) > 2*1024**2: raise ValueError("CI_RESPONSE_TOO_LARGE")
    runs = json.loads(raw)["workflow_runs"]
    matching = [r for r in runs if r.get("head_sha") == sha and r.get("name") == "CI"]
    latest = max(matching, key=lambda r: r["id"]) if matching else None
    jobs = []
    if latest:
        job_url = f"https://api.github.com/repos/KarreJohnHyde/2027-project/actions/runs/{latest['id']}/jobs?per_page=100"
        with urllib.request.urlopen(urllib.request.Request(job_url, headers={"User-Agent": "MedTwin-research-release-audit"}), timeout=15) as response:
            raw_jobs = response.read(2*1024**2 + 1)
        if len(raw_jobs) > 2*1024**2: raise ValueError("CI_RESPONSE_TOO_LARGE")
        jobs = json.loads(raw_jobs)["jobs"]
    required = {"Frontend checks", "Core dependency advisories", "Backend tests", "Browser regression", "Docker Compose build", "Disposable PostgreSQL integration"}
    passed = {job["name"] for job in jobs if job.get("conclusion") == "success"}
    return {"verified": bool(latest and latest["status"] == "completed" and latest["conclusion"] == "success" and required <= passed),
            "sha": sha, "url": latest.get("html_url") if latest else None, "required_jobs_passed": sorted(required & passed)}


def audit(spec: dict, root: Path = ROOT, *, verify_ci=False, run_scans=False) -> dict:
    root = root.resolve(); blockers = []; files = []
    if not isinstance(spec, dict): raise ValueError("RELEASE_SPEC_INVALID")
    code, head = git(root, "rev-parse", "HEAD")
    if code: blockers.append("SOURCE_COMMIT_UNAVAILABLE")
    _, tracked = git(root, "ls-files")
    tracked = set(tracked.splitlines())
    if "LICENSE" not in tracked: blockers.append("OWNED_CODE_LICENSE_NOT_ESTABLISHED")
    if git(root, "status", "--porcelain")[1]: blockers.append("WORKING_TREE_NOT_COMMITTED")
    if spec.get("schema_version") != "medtwin.research-release.v1" or not isinstance(spec.get("files"), list) or not spec["files"]:
        blockers.append("RELEASE_SPEC_INVALID")
    if not isinstance(spec.get("version"), str) or not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.-]+)?", spec["version"]):
        blockers.append("RELEASE_VERSION_REQUIRED")
    seen = set()
    candidates = spec["files"] if isinstance(spec.get("files"), list) else []
    for item in candidates[:10000]:
        try:
            relative = item["path"]; category = item["category"]
            if not isinstance(relative, str) or Path(relative).is_absolute() or ".." in Path(relative).parts:
                raise ValueError("RELATIVE_RELEASE_PATH_REQUIRED")
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file() or relative in seen:
                raise ValueError("INVALID_OR_DUPLICATE_RELEASE_PATH")
            seen.add(relative)
            project_metadata = {".gitignore", ".gitattributes", ".mise.toml", "LICENSE", "NOTICE"}
            hidden_ok = {".github", ".figma", ".mise.toml", ".gitignore", ".gitattributes"}
            if any(part.startswith(".") and part not in hidden_ok for part in Path(relative).parts) or (path.suffix.lower() not in ALLOWED.get(category, set()) and not (category in {"source", "documentation"} and path.name in project_metadata)):
                raise ValueError("FILE_TYPE_NOT_RELEASEABLE")
            if relative not in tracked: blockers.append("UNTRACKED_RELEASE_SOURCE")
            # Check digest without loading weights into memory.
            with path.open("rb") as handle: digest = hashlib.file_digest(handle, "sha256").hexdigest()
            if digest != item.get("sha256"): blockers.append("RELEASE_ARTIFACT_HASH_MISMATCH")
            rights = gate_file(root / "rights_registry/resources.json", item.get("rights_requirements", []), "redistribution", root)
            if not rights["allowed"]: blockers.extend(rights["blockers"])
            if category in {"weights", "anatomy_asset"} and item.get("privacy_review_status") != "INDEPENDENT_BINARY_PRIVACY_REVIEW_VERIFIED":
                blockers.append("BINARY_PRIVACY_REVIEW_REQUIRED")
            files.append({"path": relative, "category": category, "sha256": digest, "bytes": path.stat().st_size})
        except (ValueError, KeyError, TypeError, OSError): blockers.append("RELEASE_FILE_INVALID")
    if len(candidates) > 10000: blockers.append("RELEASE_FILE_LIMIT_EXCEEDED")
    scans = {}
    for mode in ("tree", "history"):
        if run_scans:
            try:
                result = subprocess.run([sys.executable, str(root / "scripts/privacy_scan.py"), "--repo", str(root), f"--{mode}"], capture_output=True, timeout=180)
                scans[mode] = {"exit_code": result.returncode, "log_sha256": hashlib.sha256(result.stdout+result.stderr).hexdigest()}
                if result.returncode: blockers.append(f"PRIVACY_{mode.upper()}_NOT_CLEARED")
            except (OSError, subprocess.TimeoutExpired):
                scans[mode] = {"exit_code": None, "log_sha256": None}
                blockers.append(f"PRIVACY_{mode.upper()}_SCAN_UNAVAILABLE")
        else: blockers.append(f"PRIVACY_{mode.upper()}_NOT_VERIFIED")
    ci = {"verified": False, "sha": head, "url": None}
    if verify_ci and not code:
        try: ci = hosted_ci(head)
        except (OSError, ValueError, KeyError): blockers.append("HOSTED_CI_UNAVAILABLE")
    if not ci["verified"]: blockers.append("HOSTED_CI_NOT_VERIFIED_ON_SOURCE_SHA")
    return {"schema_version": "medtwin.release-audit.v1", "source_commit": head, "release_version": spec.get("version"),
            "status": "RESEARCH_ARTIFACT_BUNDLE_ELIGIBLE" if not blockers else "RELEASE_BLOCKED",
            "blockers": sorted(set(blockers)), "files": files, "hosted_ci": ci, "privacy": scans,
            "clinical_activation": False, "notice": "Technical artifact gates only. Independent legal/clinical/regulatory review is not inferred. No publishing is performed."}


def bundle(spec: dict, output: Path, root: Path = ROOT) -> dict:
    if output.exists() or output.resolve().is_relative_to(root.resolve()):
        raise ValueError("NEW_EXTERNAL_BUNDLE_DIRECTORY_REQUIRED")
    result = audit(spec, root, verify_ci=True, run_scans=True)
    if result["blockers"]: raise ValueError("RELEASE_BLOCKED: " + ", ".join(result["blockers"]))
    output.mkdir(parents=True)
    try:
        for item in result["files"]:
            destination = output / item["path"]; destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / item["path"], destination)
            with destination.open("rb") as handle: actual = hashlib.file_digest(handle, "sha256").hexdigest()
            if actual != item["sha256"]: raise ValueError("SOURCE_CHANGED_DURING_BUNDLE")
        (output / "RELEASE_AUDIT.json").write_text(json.dumps(result, indent=2)+"\n", encoding="utf-8")
    except Exception:
        # Retain partial output for inspection; never silently label it a valid release.
        (output / "INCOMPLETE_BUNDLE.txt").write_text("Assembly failed. Do not publish this directory.\n")
        raise
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["audit", "bundle"])
    parser.add_argument("--spec", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--verify-hosted-ci", action="store_true")
    parser.add_argument("--run-privacy-scans", action="store_true")
    args = parser.parse_args(); spec = json.loads(args.spec.read_text(encoding="utf-8"))
    if args.command == "bundle": result = bundle(spec, args.output)
    else:
        result = audit(spec, verify_ci=args.verify_hosted_ci, run_scans=args.run_privacy_scans)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with args.output.open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    print(json.dumps({"status": result["status"], "blockers": result["blockers"]}))
    raise SystemExit(0 if not result["blockers"] else 2)
