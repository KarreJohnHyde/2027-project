"""Power-failure-resistant checkpoint storage with verified generations.

Every ``write_checkpoint`` call, in order:

1. serialises the whole payload into a new, uniquely named temporary file in the destination directory (same
   filesystem, so the final rename never copies);
2. flushes it and calls ``os.fsync`` (``FlushFileBuffers`` on Windows);
3. reloads the temporary file and checks the required keys, and records its SHA-256 and size;
4. records the new generation as ``pending`` in ``<name>.manifest.json`` (itself written to a temporary file, fsynced
   and atomically replaced);
5. keeps the previous generation as ``<name>.previous``: a hard link to the current file, or a fsynced copy where links
   are unsupported, so there is never a moment without a current checkpoint. A current file whose bytes do not match
   its manifest is not promoted to ``previous``; it is kept as ``<name>.rejected-<utc>`` evidence instead;
6. publishes with ``os.replace``, retrying while Windows reports the destination open by another process;
7. finalises the manifest (``current`` = new, ``previous`` = old, ``pending`` = none) and, on POSIX, fsyncs the
   directory.

Limits, stated plainly: atomic replacement and fsync narrow the window in which a power failure can lose a checkpoint;
they do not guarantee survival of every power failure. NTFS journals metadata, not file contents; a drive's volatile
write cache can ignore flush requests; Windows has no directory fsync. What the design guarantees is detection and a
fallback: every generation carries a SHA-256 in the manifest, ``verify`` reports a file whose bytes do not match, and
the previous verified generation stays on disk for an explicit recovery.

Nothing falls back silently. ``recover_previous_generation`` is the only path back to an older generation; it must be
called explicitly with a reason, keeps the rejected file, and records the recovery in the manifest.

``save_milestone`` writes immutable milestones: write-once (an existing milestone with different bytes is never
replaced; identical bytes are an idempotent no-op), created exclusively, then marked read-only and logged.

Orphaned temporary files from an interrupted write are listed by ``orphaned_temporaries`` and removed only by an
explicit ``discard_orphaned_temporaries`` call; they are never mistaken for a checkpoint.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable, Optional

SCHEMA = "medtwin.checkpoint-manifest.v1"
MILESTONE_LOG = "milestones.jsonl"
REPLACE_ATTEMPTS, REPLACE_DELAY_S = 6, 0.25


class CheckpointError(RuntimeError):
    """A refused or failed checkpoint step; ``code`` names it. The previous verified generation is left unchanged."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _stamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")


def manifest_path(path: Path) -> Path:
    return path.with_name(path.name + ".manifest.json")


def previous_path(path: Path) -> Path:
    return path.with_name(path.name + ".previous")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _fsync_file(path: Path) -> None:
    with Path(path).open("rb+") as handle:
        os.fsync(handle.fileno())


def _fsync_directory(directory: Path) -> None:
    if os.name == "nt":  # Windows cannot open a directory for fsync; NTFS journals the rename itself
        return
    descriptor = os.open(directory, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _replace(source: Path, target: Path) -> None:
    """os.replace, retried while Windows refuses because another process holds the target open (bounded)."""
    for attempt in range(REPLACE_ATTEMPTS):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(REPLACE_DELAY_S * (attempt + 1))


def _temporary(path: Path, suffix: str = ".tmp") -> Path:
    return path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:12]}{suffix}")


def write_json_durably(path: Path, value: dict) -> None:
    """Temporary file, fsync, atomic replace: a reader sees the old record or the new one, never a truncated one."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = _temporary(path)
    try:
        with temporary.open("w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.flush()
            os.fsync(handle.fileno())
        _replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def torch_load_trusted(path: Path):
    """torch.load with weights_only=True, allowing only the NumPy types that saved RNG states need."""
    import numpy as np
    import torch

    core = getattr(np, "_core", None) or np.core
    reconstruct = core.multiarray._reconstruct
    allowed: list = [np.ndarray, np.dtype, type(np.dtype(np.uint32)), (reconstruct, "numpy.core.multiarray._reconstruct"),
                     (reconstruct, "numpy._core.multiarray._reconstruct")]
    with torch.serialization.safe_globals(allowed):
        return torch.load(path, map_location="cpu", weights_only=True)


def read_manifest(path: Path) -> Optional[dict]:
    """None when no manifest exists (a checkpoint written before this module); a corrupt manifest is an error."""
    target = manifest_path(Path(path))
    if not target.exists():
        return None
    try:
        manifest = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise CheckpointError("MANIFEST_CORRUPT", str(target)) from error
    if not isinstance(manifest, dict) or manifest.get("schema") != SCHEMA:
        raise CheckpointError("MANIFEST_CORRUPT", f"{target}: unknown schema")
    return manifest


def _keep_previous(path: Path) -> None:
    previous = previous_path(path)
    staging = _temporary(previous, ".link")
    try:
        try:
            os.link(path, staging)
        except OSError:  # filesystems without hard links: a fsynced copy
            shutil.copyfile(path, staging)
            _fsync_file(staging)
        _replace(staging, previous)
    finally:
        staging.unlink(missing_ok=True)


def write_checkpoint(path: Path, payload, *, metadata: Optional[dict] = None, required_keys: Iterable[str] = (),
                     loader: Callable = torch_load_trusted) -> dict:
    """Write ``payload`` as the new current generation of ``path``; returns its manifest entry."""
    import torch

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = read_manifest(path)  # a corrupt manifest stops the write: nothing is overwritten
    temporary = _temporary(path)
    try:
        torch.save(payload, temporary)
        _fsync_file(temporary)
        entry = {"sha256": sha256_file(temporary), "bytes": temporary.stat().st_size, "written_utc": _now(),
                 "metadata": metadata or {}}
        loaded = loader(temporary)
        missing = [key for key in required_keys if not isinstance(loaded, dict) or key not in loaded]
        del loaded
        if missing:
            raise CheckpointError("CHECKPOINT_VALIDATION_FAILED", f"missing keys {missing}")
        current, previous = (manifest or {}).get("current"), (manifest or {}).get("previous")
        recoveries, rejected = list((manifest or {}).get("recoveries", [])), list((manifest or {}).get("rejected", []))
        base = {"schema": SCHEMA, "file": path.name, "recoveries": recoveries, "rejected": rejected}
        write_json_durably(manifest_path(path), {**base, "current": current, "previous": previous, "pending": entry})
        if path.exists():
            digest = sha256_file(path)
            accepted = {e["sha256"] for e in ((manifest or {}).get("current"), (manifest or {}).get("pending")) if e}
            if manifest is None or digest in accepted:
                _keep_previous(path)
                previous = (current if current and current["sha256"] == digest else
                            {"sha256": digest, "bytes": path.stat().st_size, "written_utc": None,
                             "metadata": {"recorded_from": "unlisted generation"}})
            else:  # the current bytes are not what the manifest recorded: evidence, never a fallback generation
                kept = path.with_name(f"{path.name}.rejected-{_stamp()}")
                _replace(path, kept)
                rejected.append({"file": kept.name, "sha256": digest, "utc": _now(), "reason": "HASH_MISMATCH_AT_WRITE"})
        _replace(temporary, path)
        write_json_durably(manifest_path(path), {**base, "current": entry, "previous": previous, "pending": None})
        _fsync_directory(path.parent)
        return entry
    finally:
        temporary.unlink(missing_ok=True)


def verify(path: Path) -> dict:
    """VALID, NO_MANIFEST (written before this module: unverifiable, not corrupt), MISSING, MANIFEST_CORRUPT or
    HASH_MISMATCH, with the state of the previous generation."""
    path = Path(path)
    try:
        manifest = read_manifest(path)
    except CheckpointError:
        return {"state": "MANIFEST_CORRUPT", "file": str(path)}
    previous = previous_path(path)
    prev_entry = (manifest or {}).get("previous")
    prev_state = ("MISSING" if not previous.exists() else "UNLISTED" if not prev_entry else
                  "VALID" if sha256_file(previous) == prev_entry["sha256"] else "HASH_MISMATCH")
    if not path.exists():
        return {"state": "MISSING", "file": str(path), "previous": prev_state}
    digest = sha256_file(path)
    if manifest is None:
        return {"state": "NO_MANIFEST", "file": str(path), "sha256": digest, "previous": prev_state}
    for generation in ("current", "pending"):
        entry = manifest.get(generation)
        if entry and entry["sha256"] == digest:
            return {"state": "VALID", "file": str(path), "sha256": digest, "generation": generation, "previous": prev_state}
    return {"state": "HASH_MISMATCH", "file": str(path), "sha256": digest,
            "expected": [e["sha256"] for e in (manifest.get("current"), manifest.get("pending")) if e], "previous": prev_state}


def require_valid(path: Path) -> dict:
    """Raise unless ``verify`` says VALID or NO_MANIFEST (legacy checkpoints stay loadable, as before)."""
    result = verify(path)
    if result["state"] not in ("VALID", "NO_MANIFEST"):
        raise CheckpointError(f"CHECKPOINT_{result['state']}", str(path))
    return result


def recover_previous_generation(path: Path, *, reason: str, actor: str, loader: Callable = torch_load_trusted) -> dict:
    """Explicitly restore the previous verified generation as current. Never called automatically."""
    path = Path(path)
    if not reason.strip() or not actor.strip():
        raise CheckpointError("RECOVERY_NEEDS_A_REASON_AND_AN_ACTOR")
    manifest = read_manifest(path)
    previous, entry = previous_path(path), (manifest or {}).get("previous")
    if manifest is None or not entry or not previous.exists() or sha256_file(previous) != entry["sha256"]:
        raise CheckpointError("NO_VERIFIED_PREVIOUS_GENERATION", str(path))
    loader(previous)
    record = {"utc": _now(), "actor": actor, "reason": reason, "restored_sha256": entry["sha256"]}
    if path.exists():
        kept = path.with_name(f"{path.name}.rejected-{_stamp()}")
        record.update(rejected_file=kept.name, rejected_sha256=sha256_file(path))
        _replace(path, kept)
    staging = _temporary(path)
    try:
        shutil.copyfile(previous, staging)
        _fsync_file(staging)
        _replace(staging, path)
    finally:
        staging.unlink(missing_ok=True)
    write_json_durably(manifest_path(path), {**manifest, "current": entry, "pending": None,
                                             "recoveries": [*manifest.get("recoveries", []), record]})
    return record


def orphaned_temporaries(path: Path) -> list[Path]:
    path = Path(path)
    names = (path.name, previous_path(path).name, manifest_path(path).name)
    return sorted(p for name in names for p in path.parent.glob(f".{name}.*") if p.suffix in (".tmp", ".link"))


def discard_orphaned_temporaries(path: Path, *, older_than_s: float = 300.0) -> list[str]:
    """Explicit cleanup of temporaries left by an interrupted write; recent ones (a live writer) are kept."""
    removed = []
    for orphan in orphaned_temporaries(path):
        if time.time() - orphan.stat().st_mtime >= older_than_s:
            orphan.unlink()
            removed.append(orphan.name)
    return removed


def save_milestone(directory: Path, name: str, payload, *, metadata: Optional[dict] = None,
                   loader: Callable = torch_load_trusted) -> dict:
    """Serialise ``payload`` as a write-once milestone. torch.save embeds a per-save serialization id, so saving the
    same payload twice never gives identical bytes: a second save under an existing name is refused. To preserve an
    existing checkpoint file idempotently, use ``preserve_milestone``."""
    import torch

    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = _temporary(directory / name)
    try:
        torch.save(payload, temporary)
        _fsync_file(temporary)
        return _publish_milestone(temporary, directory / name, metadata, loader)
    finally:
        temporary.unlink(missing_ok=True)


def preserve_milestone(source: Path, directory: Path, name: str, *, metadata: Optional[dict] = None,
                       loader: Callable = torch_load_trusted) -> dict:
    """Copy an existing checkpoint file into a write-once milestone; preserving identical bytes again is a no-op."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    temporary = _temporary(directory / name)
    try:
        shutil.copyfile(source, temporary)
        _fsync_file(temporary)
        return _publish_milestone(temporary, directory / name, {**(metadata or {}), "source": str(source)}, loader)
    finally:
        temporary.unlink(missing_ok=True)


def _publish_milestone(temporary: Path, target: Path, metadata: Optional[dict], loader: Callable) -> dict:
    directory, name = target.parent, target.name
    try:
        digest = sha256_file(temporary)
        loader(temporary)
        if target.exists():
            if sha256_file(target) == digest:
                return {"file": name, "sha256": digest, "status": "ALREADY_PRESERVED"}
            raise CheckpointError("MILESTONE_EXISTS_WITH_DIFFERENT_BYTES", name)
        try:
            os.link(temporary, target)  # exclusive: fails if the name appeared meanwhile
        except FileExistsError as error:
            raise CheckpointError("MILESTONE_EXISTS_WITH_DIFFERENT_BYTES", name) from error
        except OSError:
            with open(target, "xb") as handle, temporary.open("rb") as source:
                shutil.copyfileobj(source, handle)
                handle.flush()
                os.fsync(handle.fileno())
        temporary.unlink(missing_ok=True)  # before chmod: on Windows a hard link shares the read-only attribute
        os.chmod(target, stat.S_IREAD)
        record = {"file": name, "sha256": digest, "bytes": target.stat().st_size, "utc": _now(), "metadata": metadata or {},
                  "status": "PRESERVED"}
        with (directory / MILESTONE_LOG).open("a", encoding="utf-8") as log:
            log.write(json.dumps(record, sort_keys=True) + "\n")
            log.flush()
            os.fsync(log.fileno())
        return record
    finally:
        temporary.unlink(missing_ok=True)
