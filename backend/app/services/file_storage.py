"""
Controlled server-side file store with security hardening:
- Path traversal prevention
- MIME type, extension and content-signature validation
- Per-modality payload size bounds, streamed to disk while hashing
- SHA-256 cryptographic hashing for integrity & idempotency
- Modality detection & association enforcement
"""

import hashlib
import json
import os
import re
import secrets
from pathlib import Path
from typing import Optional, Tuple
from fastapi import HTTPException, UploadFile, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import UPLOAD_DIR, MAX_UPLOAD_SIZE_BYTES, MAX_IMAGE_UPLOAD_SIZE_BYTES, ALLOWED_EXTENSIONS, ALLOWED_MIME_TYPES
from app.services import upload_store
from app.models.entities import ModalityType, UploadedFile

IMAGE_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp", ".dcm", ".nii", ".nii.gz", ".nrrd", ".mha", ".mp4", ".avi", ".svs", ".tif", ".tiff", ".ndpi")
VIDEO_EXTENSIONS = (".mp4", ".avi")
WSI_EXTENSIONS = (".svs", ".tif", ".tiff", ".ndpi")
TIFF_MAGIC = (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+")
ECG_EXTENSIONS = (".csv", ".dat", ".hea")
SIGNAL_EXTENSIONS = (".edf", ".bdf")
REPORT_EXTENSIONS = (".txt", ".json", ".pdf", ".docx", ".md", ".xlsx", ".hl7")
# A phone photograph or flatbed scan of a printed report. Stored as an image unless the uploader asks for it to be
# read as report text (OCR); the bytes are kept unchanged either way.
RASTER_REPORT_EXTENSIONS = (".png", ".jpg", ".jpeg", ".bmp")

EXPECTED_MIME_TYPES = {
    ".png": {"image/png", "application/octet-stream"},
    ".jpg": {"image/jpeg", "application/octet-stream"},
    ".jpeg": {"image/jpeg", "application/octet-stream"},
    ".bmp": {"image/bmp", "image/x-ms-bmp", "application/octet-stream"},
    ".dcm": {"application/dicom", "application/octet-stream"},
    ".nii": {"application/octet-stream"},
    ".nii.gz": {"application/gzip", "application/x-gzip", "application/octet-stream"},
    ".nrrd": {"application/octet-stream"},
    ".mha": {"application/octet-stream"},
    ".csv": {"text/csv", "text/plain", "application/octet-stream"},
    ".txt": {"text/plain", "application/octet-stream"},
    ".md": {"text/markdown", "text/plain", "application/octet-stream"},
    ".json": {"application/json", "application/fhir+json", "text/plain", "application/octet-stream"},
    ".pdf": {"application/pdf", "application/octet-stream"},
    ".docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document", "application/octet-stream"},
    ".xlsx": {"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", "application/octet-stream"},
    ".hl7": {"x-application/hl7-v2+er7", "application/hl7-v2", "text/plain", "application/octet-stream"},
    ".dat": {"application/octet-stream", "text/plain"},
    ".edf": {"application/octet-stream", "application/edf", "application/x-edf"},
    ".bdf": {"application/octet-stream"},
    ".hea": {"application/octet-stream", "text/plain"},
    ".mp4": {"video/mp4", "application/octet-stream"},
    ".avi": {"video/x-msvideo", "video/avi", "video/msvideo", "application/octet-stream"},
    **{suffix: {"image/tiff", "application/octet-stream"} for suffix in (".svs", ".tif", ".tiff", ".ndpi")},
}


def ensure_upload_dir() -> Path:
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    return UPLOAD_DIR


def sanitize_filename(filename: str) -> str:
    """Strip directory traversals and invalid characters."""
    clean_name = os.path.basename(filename.replace("\\", "/"))
    clean_name = re.sub(r'[^a-zA-Z0-9_.-]', '_', clean_name)
    if not clean_name or clean_name.startswith('.'):
        clean_name = f"upload_{clean_name}"
    return clean_name


def extension_of(filename: str) -> str:
    lower = filename.lower()
    return ".nii.gz" if lower.endswith(".nii.gz") else Path(lower).suffix


def detect_modality(filename: str, mime_type: str) -> ModalityType:
    ext = extension_of(filename)
    if ext in IMAGE_EXTENSIONS:
        return ModalityType.IMAGE
    elif ext in ECG_EXTENSIONS:
        return ModalityType.ECG
    elif ext in SIGNAL_EXTENSIONS:
        return ModalityType.SIGNAL
    elif ext in REPORT_EXTENSIONS:
        return ModalityType.REPORT
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file format '{ext}'. Must be an image, digital ECG, EDF/BDF recording, or clinical report."
        )


def _looks_like_text(head: bytes) -> bool:
    if b"\x00" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError:
        # A truncated multi-byte character at the boundary is still text.
        try:
            head[:-3].decode("utf-8")
            return True
        except UnicodeDecodeError:
            return all(byte >= 0x09 for byte in head)


def validate_signature(ext: str, head: bytes) -> None:
    """Reject content whose leading bytes contradict the declared format."""
    checks = {
        ".png": head.startswith(b"\x89PNG\r\n\x1a\n"),
        ".jpg": head.startswith(b"\xff\xd8\xff"),
        ".jpeg": head.startswith(b"\xff\xd8\xff"),
        ".bmp": head.startswith(b"BM"),
        ".pdf": head.startswith(b"%PDF-"),
        ".docx": head.startswith(b"PK\x03\x04"),
        ".xlsx": head.startswith(b"PK\x03\x04"),
        ".dcm": len(head) >= 132 and head[128:132] == b"DICM",
        ".nii.gz": head.startswith(b"\x1f\x8b"),
        ".nii": len(head) >= 4 and (int.from_bytes(head[:4], "little") in (348, 540) or int.from_bytes(head[:4], "big") in (348, 540)),
        ".nrrd": head.startswith(b"NRRD000"),
        ".mha": b"ObjectType" in head[:1024] and b"ElementDataFile" in head,
        ".edf": head.startswith(b"0       "),
        ".bdf": head.startswith(b"\xffBIOSEMI"),
        ".mp4": len(head) >= 12 and head[4:8] == b"ftyp",
        ".avi": len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"AVI ",
        **{suffix: head[:4] in TIFF_MAGIC for suffix in WSI_EXTENSIONS},
    }
    if ext in checks and not checks[ext]:
        detail = {
            ".dcm": "DICOM uploads must be Part 10 files with the 128-byte preamble and 'DICM' prefix.",
        }.get(ext, f"File content does not match the declared '{ext}' format.")
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=detail)
    if ext in (".txt", ".md", ".csv", ".json", ".hea", ".hl7") and not _looks_like_text(head):
        raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=f"'{ext}' uploads must be text.")


def validate_complete_content(ext: str, path: Path) -> None:
    if ext in (".nrrd", ".mha"):
        from app.services.imaging_readers import ImagingReadError, check_attached_data

        try:
            check_attached_data(path, "NRRD" if ext == ".nrrd" else "METAIMAGE")
        except ImagingReadError as exc:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc))
    if ext in WSI_EXTENSIONS:
        from app.services.wsi_reader import MAX_THUMBNAIL_SOURCE, WsiError, describe

        try:
            slide = describe(path)
        except WsiError as exc:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc))
        smallest = min(max(level["width"], level["height"]) for level in slide["levels"])
        if smallest > MAX_THUMBNAIL_SOURCE:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
                                detail=f"WSI_NO_REDUCED_LEVEL: the slide has no pyramid level of at most {MAX_THUMBNAIL_SOURCE} px on its long side.")
    if ext in VIDEO_EXTENSIONS:
        from app.services.video_frames import VideoError, probe

        try:
            probe(path)
        except VideoError as exc:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc))
    if ext in SIGNAL_EXTENSIONS:
        from app.services.edf_reader import EdfError, read_file_header

        try:
            read_file_header(path)
        except EdfError as exc:
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail=str(exc))
    if ext == ".hl7":
        from app.services.hl7_import import is_hl7

        if not is_hl7(path.read_bytes()[:64]):
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="HL7 upload must start with an MSH (or FHS/BHS batch) segment.")
    if ext == ".json":
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise HTTPException(status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, detail="JSON upload does not parse as UTF-8 JSON.")


def stored_duplicate(db: Session, case_id: int, file_hash: str, modality: Optional[ModalityType] = None) -> Optional[UploadedFile]:
    """The case's stored copy of these bytes, if the latest version of that document is still active.

    A replaced copy still counts, so uploading it again does not bring superseded values back into the case. After a
    withdrawal nothing is reused: the withdrawn record stays as it is, and the upload becomes a new record.
    On PostgreSQL the bytes stay reserved for the case until the caller commits, so two requests cannot both store them."""
    if db.get_bind().dialect.name == "postgresql" and not db.scalar(
            text("SELECT pg_try_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"upload:{case_id}:{file_hash}"}):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The same file is being uploaded to this case. Try again in a moment.")
    query = db.query(UploadedFile).filter(UploadedFile.case_id == case_id, UploadedFile.file_hash == file_hash)
    if modality is not None:
        query = query.filter(UploadedFile.modality == modality)
    for copy in query.order_by(UploadedFile.id):
        latest = copy
        while latest.superseded_by_file_id is not None:
            latest = db.get(UploadedFile, latest.superseded_by_file_id)
        if latest.withdrawn_at is None:
            return copy
    return None


async def save_uploaded_file(upload_file: UploadFile, *, read_as_report: bool = False) -> Tuple[str, str, str, int, ModalityType]:
    """
    Validates, streams, hashes, and safely stores the uploaded file.
    ``read_as_report`` stores a PNG/JPEG/BMP photograph of a printed report as a REPORT (read by OCR) instead of an
    IMAGE; any other image or scan format is refused, because only a picture of a page can be read as text.
    Returns: (original_filename, stored_filename, file_hash, file_size, modality)
    """
    ensure_upload_dir()

    original_filename = sanitize_filename(upload_file.filename or "unnamed_file")
    ext = extension_of(original_filename)

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"File extension '{ext}' is not permitted. Allowed: {sorted(list(ALLOWED_EXTENSIONS))}"
        )

    mime_type = upload_file.content_type or "application/octet-stream"
    if mime_type not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"MIME type '{mime_type}' is not permitted for clinical evidence uploads.",
        )
    if mime_type not in EXPECTED_MIME_TYPES.get(ext, {mime_type}):
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"MIME type '{mime_type}' does not match file extension '{ext}'.",
        )

    modality = detect_modality(original_filename, mime_type)
    if read_as_report:
        if ext in RASTER_REPORT_EXTENSIONS:
            modality = ModalityType.REPORT
        elif modality != ModalityType.REPORT:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="READ_AS_REPORT_UNSUPPORTED: only a PNG, JPEG or BMP photograph of a printed report can be read as report text.",
            )
    limit = MAX_IMAGE_UPLOAD_SIZE_BYTES if modality in (ModalityType.IMAGE, ModalityType.SIGNAL) else MAX_UPLOAD_SIZE_BYTES

    hasher = hashlib.sha256()
    total_bytes = 0
    head = b""
    temporary = UPLOAD_DIR / f".incoming-{secrets.token_hex(12)}.part"
    try:
        with open(temporary, "xb") as handle:
            while True:
                chunk = await upload_file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > limit:
                    raise HTTPException(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        detail=f"File exceeds the {limit // (1024 * 1024)} MB limit for {modality.value.lower()} uploads."
                    )
                if len(head) < 2048:
                    head += chunk[: 2048 - len(head)]
                hasher.update(chunk)
                handle.write(chunk)

        if total_bytes == 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Uploaded file is empty (0 bytes). Invalid input."
            )
        validate_signature(ext, head)
        validate_complete_content(ext, temporary)

        file_hash = hasher.hexdigest()
        stored_filename = f"{file_hash}{ext}"
        target_path = UPLOAD_DIR / stored_filename

        # Content-addressed storage makes repeated uploads idempotent at rest as well
        # as in the database. Existing bytes with the same SHA-256 are not rewritten.
        # New content is encrypted at rest when a storage key is configured.
        if target_path.exists():
            temporary.unlink()
        else:
            upload_store.store(temporary, target_path)
    finally:
        if temporary.exists():
            temporary.unlink()

    return original_filename, stored_filename, file_hash, total_bytes, modality
