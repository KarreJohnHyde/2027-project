"""Immutable, locally sealed candidate releases. Integrity is not model validation."""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil

ROLES = frozenset({"weights", "preprocessing", "labels", "thresholds", "calibration", "evaluation", "split_manifest", "model_card"})
MAX_ROLE_BYTES = 8 * 1024**3


def sha(path):
    with Path(path).open("rb") as handle: return hashlib.file_digest(handle, "sha256").hexdigest()


def seal(sources: dict[str, str], output: Path, *, model_id: str, version: str) -> dict:
    import re
    if set(sources) != ROLES or not re.fullmatch(r"[A-Za-z0-9_.-]{1,96}", model_id) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", version):
        raise ValueError("EXACT_BUNDLE_ROLES_AND_SAFE_IDENTITY_REQUIRED")
    if any(Path(name).is_symlink() for name in sources.values()): raise ValueError("SYMLINKED_SOURCE_REFUSED")
    paths = {role: Path(name).resolve() for role, name in sources.items()}
    if output.exists() or any(not p.is_file() or p.is_symlink() or not 0 < p.stat().st_size <= MAX_ROLE_BYTES for p in paths.values()):
        raise ValueError("BOUNDED_EXISTING_FILES_AND_NEW_OUTPUT_REQUIRED")
    # Never accept a candidate that is itself within one of the source locations.
    output = output.resolve()
    if any(output == p or output.is_relative_to(p) for p in paths.values()): raise ValueError("OUTPUT_SOURCE_COLLISION")
    output.mkdir(parents=True, exist_ok=False)
    artifacts = {}
    for role in sorted(ROLES):
        source = paths[role]
        digest = sha(source)
        destination = output / (role + ".artifact")
        shutil.copyfile(source, destination)
        if sha(destination) != digest or sha(source) != digest: raise ValueError("SOURCE_CHANGED_DURING_SEAL")
        artifacts[role] = {"path": destination.name, "bytes": destination.stat().st_size, "sha256": digest}
    result = {"schema_version": "medtwin.candidate-bundle.v1", "model_id": model_id, "version": version, "artifacts": artifacts,
              "clinical_activation": False, "publication_authorized": False, "state": "SEALED_CANDIDATE_REQUIRES_REVIEW"}
    with (output / "bundle.json").open("x", encoding="utf-8") as handle: json.dump(result, handle, indent=2)
    return verify(output)


def verify(folder: Path, expected_manifest_sha256: str | None = None) -> dict:
    folder = folder.resolve()
    manifest = folder / "bundle.json"
    if manifest.is_symlink() or not manifest.is_file() or manifest.stat().st_size > 128*1024:
        raise ValueError("CANDIDATE_MANIFEST_UNAVAILABLE")
    if expected_manifest_sha256 is not None and sha(manifest) != expected_manifest_sha256:
        raise ValueError("CANDIDATE_REVIEWED_MANIFEST_MISMATCH")
    result = json.loads(manifest.read_text(encoding="utf-8"))
    if result.get("schema_version") != "medtwin.candidate-bundle.v1" or set(result.get("artifacts", {})) != ROLES:
        raise ValueError("CANDIDATE_SCHEMA_OR_ROLES_INVALID")
    for role, entry in result["artifacts"].items():
        # Sealed files have fixed generated names; manifest paths cannot escape their directory.
        if entry.get("path") != role + ".artifact": raise ValueError("CANDIDATE_PATH_INVALID")
        path = folder / entry["path"]
        if path.is_symlink() or not path.is_file() or not 0 < path.stat().st_size <= MAX_ROLE_BYTES:
            raise ValueError("CANDIDATE_FILE_INVALID")
        if path.stat().st_size != entry.get("bytes") or sha(path) != entry.get("sha256"):
            raise ValueError("CANDIDATE_INTEGRITY_MISMATCH")
    return {"schema_version": "medtwin.candidate-verification.v1", "model_id": result["model_id"], "version": result["version"],
            "bundle_sha256": sha(manifest), "artifact_roles_verified": sorted(ROLES), "cryptographic_integrity": True,
            "expected_manifest_hash_matched": expected_manifest_sha256 is not None, "independent_review_performed": False,
            "clinical_activation": False, "accuracy_verified": False, "automatic_registry_promotion": False}
