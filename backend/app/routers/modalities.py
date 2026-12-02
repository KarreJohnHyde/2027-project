"""Modality registry, imaging metadata/rendering, and parsed report text."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Literal, Optional

from contextlib import ExitStack

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import ModalityType, UploadedFile, User
from app.services import upload_store
from app.services.auth import get_current_user, verify_case_access
from app.services.dicom_series import PLANES, assemble_series, cached_assembly, render_series_slice
from app.services import edf_reader
from app.services.imaging_readers import ImagingReadError, container_for, read_metadata, render_slice
from app.services.modality_registry import modality_registry
from app.services import derived_text, ocr
from app.services.nlp_processor import (
    EXTRACTOR_VERSION,
    date_conflicts,
    extract_documented_attributes,
    privacy_screen,
)

router = APIRouter(tags=["Modalities & Imaging"])


@router.get("/modalities")
def get_modality_registry(current_user: User = Depends(get_current_user)):
    return modality_registry()


def _upload(file_id: int, db: Session, user: User) -> UploadedFile:
    record = db.query(UploadedFile).filter(UploadedFile.id == file_id).first()
    if record is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="File not found.")
    verify_case_access(record.case_id, user, db, access="read")
    if record.withdrawn_at is not None or not record.is_associated or record.superseded_by_file_id is not None:
        raise HTTPException(status_code=409, detail="Evidence is withdrawn, superseded or not associated with the case.")
    return record


def _signal_upload(file_id: int, db: Session, user: User) -> UploadedFile:
    record = _upload(file_id, db, user)
    if record.modality != ModalityType.SIGNAL:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="UNSUPPORTED_MODALITY: not an EDF/BDF recording.")
    return record


@router.get("/uploads/{file_id}/signal")
def get_signal_header(file_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Structure of an EDF/BDF recording: signals, rates, duration and annotations. The header's
    patient and recording identification fields are reported only as empty, anonymised or filled."""
    record = _signal_upload(file_id, db, current_user)
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            header = edf_reader.read_file_header(plain)
            info = edf_reader.summary(plain, header)
    except edf_reader.EdfError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return {"upload_id": record.id, "sha256": record.file_hash, **info}


@router.get("/uploads/{file_id}/signal/preview")
def get_signal_preview(
    file_id: int,
    start: float = Query(0.0, ge=0.0),
    duration: float = Query(10.0, gt=0.0, le=edf_reader.MAX_PREVIEW_SECONDS),
    channels: Optional[str] = Query(None, max_length=512, description="Comma-separated signal indices."),
    max_points: int = Query(1500, ge=50, le=5000),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    record = _signal_upload(file_id, db, current_user)
    try:
        selected = [int(item) for item in channels.split(",") if item.strip()] if channels else None
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="channels must be comma-separated signal indices.")
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            header = edf_reader.read_file_header(plain)
            window = edf_reader.preview(plain, header, start, duration, selected, max_points)
    except edf_reader.EdfError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return {"upload_id": record.id, **window}


@router.get("/uploads/{file_id}/imaging/metadata")
def get_imaging_metadata(file_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    record = _upload(file_id, db, current_user)
    if record.modality != ModalityType.IMAGE:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="UNSUPPORTED_MODALITY: not an imaging upload.")
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            metadata = read_metadata(plain)
            if metadata.get("container") in {"PNG", "JPEG", "BMP"}:
                from app.services.film_processing import assess_raster
                metadata["input_assessment"] = assess_raster(plain)
    except ImagingReadError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    assessment = metadata.get("input_assessment") or {}
    film = assessment.get("source_type") in {"FILM_MONTAGE_CANDIDATE", "FILM_SLICE_CANDIDATE"}
    return {
        "upload_id": record.id,
        "filename": record.filename,
        "sha256": record.file_hash,
        **metadata,
        "inference": {"status": "ABSTAIN" if film else "NOT_RUN", "detections": [], "segmentations": [],
                      "reason": "Photographed film requires source review. Candidate panels can be inspected; native-image models cannot analyse this upload and no AI overlay is available." if film else
                      "This metadata preview contains no model output. Select an applicable research model to analyse this upload; results appear with the stored run."},
    }


@router.get("/uploads/{file_id}/imaging/film-panels/{panel_id}")
def get_film_panel(file_id: int, panel_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services.film_processing import assess_raster, render_panel

    record = _upload(file_id, db, current_user)
    if record.modality != ModalityType.IMAGE:
        raise HTTPException(status_code=400, detail="Not an image upload.")
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            assessment = assess_raster(plain)
            data = render_panel(plain, assessment, panel_id)
    except (ImagingReadError, ValueError) as exc:
        raise HTTPException(status_code=422, detail=str(exc))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store",
                    "X-Source-SHA256": record.file_hash, "X-Preview-Version": assessment["version"]})


def _pdf_film_image(record: UploadedFile, page: int):
    import pypdfium2
    if not record.filename.lower().endswith(".pdf") or not 1 <= page <= 500:
        raise HTTPException(status_code=400, detail="A valid PDF page is required.")
    with upload_store.materialize(Path(record.file_path)) as plain:
        data = plain.read_bytes()
        try:
            with ocr.PDFIUM_LOCK:
                document = pypdfium2.PdfDocument(data)
                try:
                    count = len(document)
                finally:
                    document.close()
        except pypdfium2.PdfiumError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="PDF_UNREADABLE: PDF could not be parsed.",
            ) from exc
        if page > count:
            raise HTTPException(status_code=404, detail="Page not found.")
        try:
            return ocr.render_pdf_page(data, page - 1, dpi=144)
        except pypdfium2.PdfiumError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail="PDF_UNREADABLE: PDF page could not be rendered.",
            ) from exc


@router.get("/uploads/{file_id}/pages/{page}/film-assessment")
def get_pdf_film_assessment(file_id: int, page: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services.film_processing import assess_raster
    record = _upload(file_id, db, current_user)
    assessment = assess_raster(_pdf_film_image(record, page))
    return {**assessment, "upload_id": record.id, "source_page": page, "sha256": record.file_hash,
            "coordinate_space": "PDF_PAGE_RENDERED_AT_144_DPI"}


@router.get("/uploads/{file_id}/pages/{page}/film-panels/{panel_id}")
def get_pdf_film_panel(file_id: int, page: int, panel_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services.film_processing import assess_raster, render_panel
    record = _upload(file_id, db, current_user)
    image = _pdf_film_image(record, page)
    assessment = assess_raster(image)
    try:
        data = render_panel(image, assessment, panel_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store", "X-Source-SHA256": record.file_hash,
                                                                 "X-Source-Page": str(page)})


class DicomSeriesRequest(BaseModel):
    upload_ids: list[int] = Field(..., min_length=2, max_length=2000)
    series_reference: Optional[str] = Field(default=None, pattern="^[0-9a-f]{16}$")
    # Cine series (several cardiac phases per slice position): the phase ordinal to assemble.
    phase: Optional[int] = Field(default=None, ge=0, le=1000)

    model_config = ConfigDict(extra="forbid")


def series_records(case_id: int, upload_ids: list[int], db: Session) -> list[UploadedFile]:
    """The case's associated, current uploads for ``upload_ids`` in the given order (typed errors otherwise)."""
    ids = list(dict.fromkeys(upload_ids))
    records = db.query(UploadedFile).filter(UploadedFile.id.in_(ids), UploadedFile.case_id == case_id).all()
    found = {record.id: record for record in records}
    missing = [upload_id for upload_id in ids if upload_id not in found]
    if missing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail={"code": "UPLOADS_NOT_IN_CASE", "upload_ids": missing})
    unusable = [
        upload_id
        for upload_id in ids
        if not found[upload_id].is_associated
        or found[upload_id].withdrawn_at is not None
        or found[upload_id].superseded_by_file_id is not None
    ]
    if unusable:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail={"code": "UPLOADS_NOT_CASE_BOUND", "upload_ids": unusable})
    return [found[upload_id] for upload_id in ids]


def load_series(records: list[UploadedFile], series_reference: Optional[str], load_pixels: bool = False, phase: Optional[int] = None) -> dict:
    """Assemble the series from decrypted copies; with pixels the result is cached per upload set and phase."""
    def assemble() -> dict:
        with ExitStack() as stack:
            paths = [stack.enter_context(upload_store.materialize(Path(record.file_path))) for record in records]
            return assemble_series(paths, series_reference, load_pixels=load_pixels, phase=phase)

    try:
        if load_pixels:
            key = (tuple((record.id, record.file_hash) for record in records), series_reference, phase)
            report = dict(cached_assembly(key, assemble))
        else:
            report = assemble()
    except HTTPException:
        raise
    except Exception as exc:  # unreadable or non-DICOM input is a typed refusal, not a server error
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "NOT_A_READABLE_DICOM_SERIES", "error": type(exc).__name__})
    if "ordered_input_indices" in report:
        report["ordered_upload_ids"] = [records[index].id for index in report["ordered_input_indices"]]
    report["upload_ids"] = [record.id for record in records]
    return report


@router.post("/cases/{case_id}/dicom-series/assemble")
def assemble_case_dicom_series(case_id: int, request: DicomSeriesRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Validate and order a multi-file DICOM series from this case's uploads.

    Returns the geometry report (ordering, spacing, LPS affine, issues). Nothing is persisted; a
    rejected series states every reason. Only associated, non-withdrawn DICOM uploads of the same
    case are accepted. An assembled series can be displayed (dicom-series/render) and passed to a
    volumetric research model (dicom-series/research-inference)."""
    verify_case_access(case_id, current_user, db, access="read")
    report = load_series(series_records(case_id, request.upload_ids, db), request.series_reference, phase=request.phase)
    report.pop("ordered_input_indices", None)
    report["inference"] = {"status": "NOT_RUN", "reason": "Assembly validates geometry only; run a volumetric research model explicitly."}
    return report


class DicomSeriesRenderRequest(DicomSeriesRequest):
    axis: Literal["axial", "coronal", "sagittal"] = "axial"
    index: Optional[int] = Field(default=None, ge=0)
    center: Optional[float] = None
    width: Optional[float] = Field(default=None, gt=0)


@router.post("/cases/{case_id}/dicom-series/render")
def render_case_dicom_series(case_id: int, request: DicomSeriesRenderRequest, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """One plane of an assembled series as PNG (voxel-index planes, no resampling); the mapping is in X-MedTwin-Render."""
    verify_case_access(case_id, current_user, db, access="read")
    report = load_series(series_records(case_id, request.upload_ids, db), request.series_reference, load_pixels=True, phase=request.phase)
    if report["status"] != "ASSEMBLED":
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "SERIES_NOT_ASSEMBLED", "issues": report["issues"]})
    png, info = render_series_slice(report, request.axis, request.index, request.center, request.width)
    info.update(series_reference=report["series_reference"], shape_slices_rows_columns=report["shape_slices_rows_columns"],
                ordered_upload_ids=report["ordered_upload_ids"], warnings=report["warnings"])
    return Response(content=png, media_type="image/png", headers={"X-MedTwin-Render": json.dumps(info), "Cache-Control": "no-store"})


@router.get("/uploads/{file_id}/wsi/region")
def get_wsi_region(file_id: int, level: int = Query(0, ge=0), x: int = Query(..., ge=0), y: int = Query(..., ge=0),
                   width: int = Query(512, gt=0, le=2048), height: int = Query(512, gt=0, le=2048),
                   db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """A region of a whole-slide image at one pyramid level as PNG (only the tiles it touches are decoded)."""
    from app.services import wsi_reader

    record = _upload(file_id, db, current_user)
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            try:
                container = container_for(plain)
            except ImagingReadError:  # not an imaging container at all (e.g. a text report), so not a whole-slide image
                container = None
            if container != "WSI":
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="NOT_A_WHOLE_SLIDE_IMAGE")
            data = wsi_reader.png(wsi_reader.read_region(plain, level, x, y, width, height))
    except wsi_reader.WsiError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "private, max-age=300", "X-Source-SHA256": record.file_hash,
                                                                  "X-Region": json.dumps({"level": level, "x": x, "y": y})})


@router.get("/uploads/{file_id}/wsi/tissue")
def get_wsi_tissue(file_id: int, tile: int = Query(256, ge=64, le=2048), db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Level-0 tiles that contain tissue by a fixed colour rule (viewing and sampling aid, not a model)."""
    from app.services import wsi_reader

    record = _upload(file_id, db, current_user)
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            try:
                container = container_for(plain)
            except ImagingReadError:  # not an imaging container at all (e.g. a text report), so not a whole-slide image
                container = None
            if container != "WSI":
                raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="NOT_A_WHOLE_SLIDE_IMAGE")
            return {"upload_id": record.id, **wsi_reader.tissue_grid(plain, tile)}
    except wsi_reader.WsiError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))


@router.get("/uploads/{file_id}/imaging/render")
def render_imaging_slice(
    file_id: int,
    index: Optional[int] = Query(None, ge=0),
    axis: Literal["axial", "coronal", "sagittal"] = "axial",
    center: Optional[float] = None,
    width: Optional[float] = Query(None, gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """One display slice as PNG; the source mapping is returned in X-MedTwin-Render."""
    record = _upload(file_id, db, current_user)
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            png, info = render_slice(plain, index=index, axis=axis, center=center, width=width)
    except ImagingReadError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(exc))
    return Response(
        content=png,
        media_type="image/png",
        headers={"X-MedTwin-Render": json.dumps(info, separators=(",", ":")), "Cache-Control": "private, max-age=300"},
    )


def _report_upload(file_id: int, db: Session, user: User) -> UploadedFile:
    record = _upload(file_id, db, user)
    if record.modality != ModalityType.REPORT:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="UNSUPPORTED_MODALITY: not a report upload.")
    return record


def _prepared(record: UploadedFile) -> derived_text.Prepared:
    """The masked page text, from the cache the analysis left when there is one."""
    cached = derived_text.load(record.file_hash)
    if cached is not None:
        return cached
    try:
        with upload_store.materialize(Path(record.file_path)) as plain:
            return derived_text.prepared(plain, record.file_hash)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Report could not be parsed: {exc}")


# Page images for side-by-side verification: wide enough to read, far smaller than the OCR render.
PAGE_IMAGE_DPI = 110


@router.get("/uploads/{file_id}/pages/{page}/image")
def get_report_page_image(file_id: int, page: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """One page of a PDF report, or a photographed report page, as a PNG, for checking extracted values
    against the source. Lines in which the identifier masks found something are painted out; logos,
    signatures and unlabelled names can remain, so the image is shown only to people with access to the case.
    Embedded-text pages have no line boxes and cannot be masked; the header says so."""
    from io import BytesIO

    from PIL import Image, ImageDraw, ImageOps

    from app.services.document_parser import RASTER_REPORT_SUFFIXES

    record = _report_upload(file_id, db, current_user)
    suffix = Path(record.filename).suffix.lower()
    if suffix != ".pdf" and suffix not in RASTER_REPORT_SUFFIXES:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                            detail="NO_PAGE_IMAGE: only PDF reports and photographed report pages have page images.")
    _text, _starts, pages = _prepared(record)
    if not 1 <= page <= len(pages):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Page not found.")
    meta = pages[page - 1]
    with upload_store.materialize(Path(record.file_path)) as plain:
        if suffix == ".pdf":
            image = ocr.render_pdf_page(plain.read_bytes(), page - 1, dpi=PAGE_IMAGE_DPI).convert("RGB")
        else:
            # The upright photograph OCR read, shrunk to a readable width; line boxes are scaled below.
            with Image.open(plain) as opened:
                image = ImageOps.exif_transpose(opened).convert("RGB")
            image.thumbnail((1400, 1400 * 4))
    lines = meta.get("lines") or []
    masked = [line for line in lines if line.get("identifiers_masked")]
    if meta.get("method") == "OCR":
        # OCR line boxes are in the pixels of the page rendered at its OCR resolution.
        scale = image.width / float(meta.get("image_width") or image.width)
        draw = ImageDraw.Draw(image)
        for line in masked:
            x0, y0, x1, y1 = (value * scale for value in line["bbox_xyxy"])
            draw.rectangle([x0 - 4, y0 - 4, x1 + 4, y1 + 4], fill="black")
        masking = "APPLIED" if masked else "NO_IDENTIFIER_LINES"
    else:
        masking = "UNAVAILABLE_EMBEDDED_TEXT"
    buffer = BytesIO()
    image.save(buffer, format="PNG", optimize=True)
    info = {"page": page, "width": image.width, "height": image.height, "masking": masking, "masked_lines": len(masked),
            "source_image_width": meta.get("image_width"), "source_image_height": meta.get("image_height")}
    return Response(content=buffer.getvalue(), media_type="image/png",
                    headers={"X-MedTwin-Page": json.dumps(info, separators=(",", ":")), "Cache-Control": "private, no-store"})


@router.get("/uploads/{file_id}/text")
def get_parsed_report_text(file_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """The de-identified text the extractor read, so source spans can be shown in context."""
    record = _report_upload(file_id, db, current_user)
    text, page_starts, page_meta = _prepared(record)
    return {
        "upload_id": record.id,
        "filename": record.filename,
        "source_sha256": record.file_hash,
        "text": text,
        "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
        "page_starts": page_starts,
        "pages": page_meta,
        "extractor_version": EXTRACTOR_VERSION,
        "deidentification_applied": True,
        "privacy_screen": privacy_screen(page_meta),
        "date_conflicts": date_conflicts(extract_documented_attributes(text), page_starts, len(text)),
    }
