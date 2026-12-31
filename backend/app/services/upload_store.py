"""Reads and writes of stored uploads, applying encryption at rest.

Every component that touches an uploaded file goes through this module:
`store()` when writing, `materialize()` for libraries that need a file path,
`verified_stream()` for downloads. Decrypted copies live only for the duration of a
`materialize()` block, in UPLOAD_DIR/.work, which is purged at start-up.

With an object store configured (app.services.object_store), every stored object
is also kept there and an instance that lacks a local copy fetches it on first read.
"""

from __future__ import annotations

import contextlib
import hashlib
import hmac
import os
from functools import lru_cache
from pathlib import Path
from typing import BinaryIO, Iterator

from fastapi import HTTPException, status

from app import config
from app.services import object_store
from app.services.storage_crypto import (
    KeyRing,
    StorageCryptoError,
    encrypt_file,
    is_encrypted,
    iter_plaintext,
    iter_plaintext_handle,
    load_keyring,
    plaintext_path,
    purge_work_dir,
)


class ManagedStorageDeletionError(ValueError):
    """Raised when a database path is not a deletable managed upload object."""


class ManagedStorageReadError(HTTPException):
    """A recorded upload path that is not a stored object inside UPLOAD_DIR (a corrupted or tampered row).

    The detail is a fixed code; the path itself never enters an error message.
    """

    def __init__(self, code: str):
        super().__init__(status_code=status.HTTP_409_CONFLICT, detail=code)
        self.code = code


def require_managed_object(path: Path) -> Path:
    """Refuse a read outside UPLOAD_DIR before any byte is opened (NEXT_INTEGRATION item 3).

    Size and hash checks authenticate expected bytes, not permission to read an arbitrary local path. The path is
    resolved first, so a symbolic link or Windows junction anywhere in it cannot redirect the read outside the root;
    a final symbolic link is refused outright, as for deletion.
    """
    recorded = Path(path)
    try:
        root = config.UPLOAD_DIR.resolve(strict=False)
        resolved = recorded.resolve(strict=False)
    except (OSError, RuntimeError):
        raise ManagedStorageReadError("UPLOAD_PATH_UNRESOLVABLE") from None
    if resolved == root or not resolved.is_relative_to(root):
        raise ManagedStorageReadError("UPLOAD_OUTSIDE_MANAGED_STORAGE")
    if recorded.is_symlink():
        raise ManagedStorageReadError("UPLOAD_SYMLINK_REFUSED")
    return resolved


def work_dir() -> Path:
    return config.UPLOAD_DIR / ".work"


@lru_cache(maxsize=1)
def keyring() -> KeyRing:
    return load_keyring()


def reset() -> None:
    """Re-reads key configuration (tests and key rotation)."""
    keyring.cache_clear()


def mode() -> str:
    return os.getenv("MEDTWIN_STORAGE_ENCRYPTION", config.STORAGE_ENCRYPTION_MODE).strip().lower()


def encryption_active() -> bool:
    return mode() != "off" and keyring().enabled


def store(plain_temporary: Path, target: Path) -> None:
    """Moves a validated plaintext temporary file into storage, encrypting it when configured,
    and keeps the durable copy when an object store is configured."""
    if mode() == "required" and not keyring().enabled:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Storage encryption is required but no key is configured; the upload was not stored.")
    durable = object_store.configured()
    if durable and not encryption_active():
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Durable object storage holds encrypted uploads only; configure a storage key. The upload was not stored.")
    if encryption_active():
        encrypt_file(plain_temporary, target, keyring())
        plain_temporary.unlink(missing_ok=True)
    else:
        os.replace(plain_temporary, target)
    if durable:
        try:
            object_store.put(target)
        except object_store.ObjectStoreError as exc:
            target.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=f"{exc} The upload was not stored.") from exc


def available(path: Path) -> bool:
    """Whether the stored object exists here, first fetching its durable copy when this
    instance lacks it. Only content-addressed objects directly in UPLOAD_DIR are fetched.
    Every stored-object read (materialize, stream) passes through here and is confined to UPLOAD_DIR."""
    require_managed_object(path)
    if path.exists():
        return True
    if not object_store.configured() or path.parent.resolve(strict=False) != config.UPLOAD_DIR.resolve(strict=False):
        return False
    # A new serverless instance whose first request is a read has not created its upload directory yet.
    config.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    try:
        return object_store.fetch(path)
    except object_store.ObjectStoreError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc


@contextlib.contextmanager
def materialize(path: Path) -> Iterator[Path]:
    available(path)
    try:
        with plaintext_path(path, keyring(), work_dir()) as plain:
            yield plain
    except StorageCryptoError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                            detail=f"Stored file could not be decrypted: {exc}") from exc


def stream(path: Path, *, max_plaintext_bytes: int | None = None) -> Iterator[bytes]:
    available(path)
    return iter_plaintext(path, keyring(), max_plaintext_bytes=max_plaintext_bytes)


def verified_stream(path: Path, *, sha256: str, size: int) -> Iterator[bytes]:
    """The plaintext of a stored upload, checked in full against its upload record before the first byte is returned.

    A download route can then send its status line knowing the whole body will follow. A missing key, a damaged or
    truncated file, or bytes that no longer match the recorded SHA-256 and size raise StorageCryptoError here, before
    any response starts. Reading stops once the recorded size is passed.

    The check and the send read the same open file with the same keys. Every writer replaces a stored object with
    os.replace, which on POSIX leaves an open file as it was and on Windows is refused while the file is open, so a
    replacement after the check cannot change what is sent. The send is decrypted and hashed again, and raises after
    its last block if the bytes differ (an in-place write to the same file)."""
    available(path)
    ring = keyring()
    handle = open(path, "rb")  # noqa: SIM115 - handed to the response body, which closes it
    expected = str(sha256).lower()
    try:
        digest, produced = hashlib.sha256(), 0
        for block in iter_plaintext_handle(handle, ring, max_plaintext_bytes=size):
            digest.update(block)
            produced += len(block)
        if produced != size or not hmac.compare_digest(digest.hexdigest(), expected):
            raise StorageCryptoError("Stored file does not match its upload record.")
        handle.seek(0)
    except BaseException:
        handle.close()
        raise
    return VerifiedBody(handle, ring, sha256=expected, size=size)


class VerifiedBody:
    """The send half of verified_stream: iterates the checked file and owns its open handle.

    The handle is closed after the last block, when sending fails, and by close(), which a caller uses when the body
    will not be sent (the response is abandoned before it starts)."""

    def __init__(self, handle: BinaryIO, ring: KeyRing, *, sha256: str, size: int):
        self._handle = handle
        self._blocks = self._send(ring, sha256, size)

    def __iter__(self) -> VerifiedBody:
        return self

    def __next__(self) -> bytes:
        return next(self._blocks)

    def close(self) -> None:
        self._blocks.close()
        self._handle.close()

    def _send(self, ring: KeyRing, sha256: str, size: int) -> Iterator[bytes]:
        try:
            digest, produced = hashlib.sha256(), 0
            for block in iter_plaintext_handle(self._handle, ring, max_plaintext_bytes=size):
                digest.update(block)
                produced += len(block)
                yield block
            if produced != size or not hmac.compare_digest(digest.hexdigest(), sha256):
                raise StorageCryptoError("Stored file changed while it was being sent.")
        finally:
            self._handle.close()


def startup_cleanup() -> int:
    return purge_work_dir(work_dir())


def readiness() -> dict:
    ring = keyring()
    required = mode() == "required"
    return {
        "ready": ring.enabled or not required,
        "mode": mode(),
        "encryption_active": encryption_active(),
        "active_key_id": ring.active_id.hex() if ring.active_id else None,
        "configured_keys": len(ring.keys),
        "database_encrypted": False,
        "note": "Uploads are encrypted with AES-256-GCM when a key is configured; the SQLite database is not encrypted (use an encrypted volume).",
    }


def stored_file_encrypted(path: Path) -> bool:
    return available(path) and is_encrypted(path)


def resolve_managed_file(path: Path, stored_filename: str) -> Path | None:
    """Resolve one upload object without allowing deletion outside ``UPLOAD_DIR``.

    Uploaded objects are content-addressed direct children of ``UPLOAD_DIR``.  A
    missing object is a valid result for idempotent erasure, but its recorded path
    must still point to the expected direct child.  Symlinks and directories are
    refused so a corrupted database row cannot turn case deletion into an
    arbitrary filesystem operation.
    """
    if not stored_filename or Path(stored_filename).name != stored_filename:
        raise ManagedStorageDeletionError("Stored filename is not a plain filename.")

    recorded = Path(path)
    try:
        upload_root = config.UPLOAD_DIR.resolve(strict=False)
        candidate = recorded.resolve(strict=False)
    except (OSError, RuntimeError) as exc:
        raise ManagedStorageDeletionError("Recorded upload object could not be resolved safely.") from exc
    if recorded.name != stored_filename or candidate.parent != upload_root:
        raise ManagedStorageDeletionError("Recorded object is outside the managed upload root.")
    if recorded.is_symlink():
        raise ManagedStorageDeletionError("Managed upload objects may not be symbolic links.")
    if not available(recorded):
        return None
    if not recorded.is_file():
        raise ManagedStorageDeletionError("Recorded upload object is not a regular file.")

    try:
        resolved = recorded.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise ManagedStorageDeletionError("Recorded upload object could not be resolved safely.") from exc
    if resolved.parent != upload_root:
        raise ManagedStorageDeletionError("Resolved object is outside the managed upload root.")
    return resolved


def delete_managed_file(path: Path, stored_filename: str) -> bool:
    """Delete one validated upload object; return ``False`` when already absent."""
    target = resolve_managed_file(path, stored_filename)
    if target is None:
        return False
    try:
        target.unlink()
    except OSError as exc:
        raise ManagedStorageDeletionError("Managed upload object could not be deleted.") from exc
    # Its cached masked text (app.services.derived_text) goes with it; the name starts with the hash.
    file_hash = stored_filename.split(".", 1)[0]
    for derived in (config.UPLOAD_DIR / ".derived").glob(f"{file_hash}-*.json"):
        derived.unlink(missing_ok=True)
    if object_store.configured():
        try:
            object_store.delete(stored_filename)
        except object_store.ObjectStoreError as exc:
            raise ManagedStorageDeletionError(str(exc)) from exc
    return True
