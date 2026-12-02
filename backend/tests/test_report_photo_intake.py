"""A photograph of a printed report (PNG/JPEG/BMP) is read as report text only when the uploader asks for it.

Every page here is rendered from invented, non-clinical fixture text."""
from io import BytesIO

import pytest

from app.services import ocr
from tests.conftest import get_auth_headers


def _photo(lines: list[str], fmt: str = "PNG") -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    font = ImageFont.load_default(size=56)
    image = Image.new("RGB", (2000, 260 + 120 * len(lines)), (246, 244, 238))
    draw = ImageDraw.Draw(image)
    for row, line in enumerate(lines):
        draw.text((140, 140 + row * 120), line, fill="black", font=font)
    buffer = BytesIO()
    image.save(buffer, format=fmt)
    return buffer.getvalue()


def _case(client, headers, pseudonym):
    return client.post("/api/v1/cases", json={"pseudonymous_id": pseudonym}, headers=headers).json()["id"]


def _upload(client, headers, case_id, name, content, mime, read_as=None):
    data = {"deidentified": "true", **({"read_as": read_as} if read_as is not None else {})}
    return client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (name, content, mime)}, data=data, headers=headers)


def test_a_photo_is_an_image_unless_read_as_a_report_and_each_intake_is_idempotent(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, "CASE-PHOTO-INTAKE")
    photo = _photo(["SOFTWARE TEST FIXTURE - NOT PATIENT DATA", "Hemoglobin 13.5 g/dL (13.0-17.0)"])
    as_image = _upload(client, headers, case_id, "page.png", photo, "image/png")
    as_report = _upload(client, headers, case_id, "page.png", photo, "image/png", read_as="REPORT")
    assert as_image.status_code == 201 and as_image.json()["modality"] == "IMAGE"
    assert as_report.status_code == 201 and as_report.json()["modality"] == "REPORT"
    assert as_report.json()["id"] != as_image.json()["id"] and as_report.json()["file_hash"] == as_image.json()["file_hash"]
    again = _upload(client, headers, case_id, "page.png", photo, "image/png", read_as="REPORT")
    assert again.json()["id"] == as_report.json()["id"]
    assert _upload(client, headers, case_id, "page.png", photo, "image/png").json()["id"] == as_image.json()["id"]


@pytest.mark.parametrize("read_as", ["IMAGE", "report", "OCR"])
def test_an_unknown_intake_is_refused(client, test_users, read_as):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, f"CASE-PHOTO-INTAKE-BAD-{read_as}")
    response = _upload(client, headers, case_id, "page.png", _photo(["SOFTWARE TEST FIXTURE"]), "image/png", read_as=read_as)
    assert response.status_code == 422


def test_only_photographs_can_be_read_as_report_text(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, "CASE-PHOTO-INTAKE-SCAN")
    dicom_like = b"\x00" * 128 + b"DICM" + b"\x00" * 64
    response = _upload(client, headers, case_id, "slice.dcm", dicom_like, "application/dicom", read_as="REPORT")
    assert response.status_code == 400 and response.json()["detail"].startswith("READ_AS_REPORT_UNSUPPORTED")
    # A report format is already read as text; asking again changes nothing.
    text = _upload(client, headers, case_id, "note.txt", b"SOFTWARE TEST FIXTURE\nNo pleural effusion.", "text/plain", read_as="REPORT")
    assert text.status_code == 201 and text.json()["modality"] == "REPORT"


def test_a_photographed_report_without_ocr_fails_with_a_clear_reason(tmp_path, monkeypatch):
    from app.services import document_parser

    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    page = tmp_path / "page.jpg"
    page.write_bytes(_photo(["SOFTWARE TEST FIXTURE"], fmt="JPEG"))
    with pytest.raises(ValueError, match="OCR is not configured"):
        document_parser.parse_clinical_document_pages(page)


@pytest.mark.skipif(not ocr.ocr_available(), reason="OCR dependencies are not installed")
def test_a_photographed_report_is_read_masked_and_shown_beside_its_values(client, test_users, monkeypatch):
    from PIL import Image
    from app.services import job_queue

    # Dispatch-time memory admission is not under test here (test_memory_admission.py covers it), so the host's free
    # memory must not decide this OCR test. During Codex's 2026-11-21 review this request once returned HTTP 409 on a
    # loaded host. A fresh inline job can get 409 from admission deferral (a refused claim), from a lease lost after a
    # successful claim (JobLeaseLost -> JOB_EXECUTION_REVOKED, error_contract.py) or from a concurrent cancellation, so
    # that 409's cause is unresolved: its body was not recorded. The assertion now prints the body if it happens again.
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False, "reason_code": "TEST_FIXED"})
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, "CASE-PHOTO-REPORT")
    photo = _photo(["SOFTWARE TEST FIXTURE - NOT PATIENT DATA", "Patient Name : JOHN EXAMPLE", "Hemoglobin 13.5 g/dL (13.0-17.0)"], fmt="JPEG")
    upload = _upload(client, headers, case_id, "page.jpg", photo, "image/jpeg", read_as="REPORT").json()
    analysis = client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=headers)
    assert analysis.status_code == 201, analysis.text  # the body names any remaining deferral reason

    text = client.get(f"/api/v1/uploads/{upload['id']}/text", headers=headers).json()
    [page] = text["pages"]
    assert page["method"] == "OCR" and page["coordinate_space"] == "UPRIGHT_IMAGE_PIXELS_TOP_LEFT"
    assert "JOHN" not in text["text"] and "[REDACTED_NAME]" in text["text"]
    measurements = client.get(f"/api/v1/cases/{case_id}/measurements", headers=headers).json()
    [hemoglobin] = [row for row in measurements if row["name"] == "hemoglobin"]
    assert hemoglobin["value"] == 13.5 and hemoglobin["source_page"] == 1 and hemoglobin["extraction_method"] == "OCR_RULE_BASELINE"

    response = client.get(f"/api/v1/uploads/{upload['id']}/pages/1/image", headers=headers)
    assert response.status_code == 200 and response.headers["content-type"] == "image/png"
    assert '"masking":"APPLIED"' in response.headers["x-medtwin-page"]
    image = Image.open(BytesIO(response.content)).convert("L")
    [masked_line] = [line for line in page["lines"] if line["identifiers_masked"]]
    scale = image.width / page["image_width"]
    x0, y0, x1, y1 = (value * scale for value in masked_line["bbox_xyxy"])
    assert image.getpixel((int((x0 + x1) / 2), int((y0 + y1) / 2))) < 16  # painted black
    assert client.get(f"/api/v1/uploads/{upload['id']}/pages/2/image", headers=headers).status_code == 404
