"""Privacy-preserving errors, image shape safety and document source boundaries."""
from pathlib import Path
import threading
import time
import secrets
from concurrent.futures import ThreadPoolExecutor

import numpy as np
from PIL import Image
import pytest
from starlette.routing import Route

from app.services import derived_text, document_parser, image_processor, nlp_processor, page_classifier
from tests.conftest import get_auth_headers


def test_validation_errors_never_echo_private_input_or_dictionary_keys(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": {"PRIVATE_TEST_MARKER": "do-not-echo"}})
    assert response.status_code == 422
    assert response.json()["error_code"] == "INPUT_INVALID"
    assert response.json()["request_id"] == response.headers["X-Request-ID"]
    assert "PRIVATE_TEST_MARKER" not in response.text and "do-not-echo" not in response.text
    assert all("input" not in item and "ctx" not in item for item in response.json()["detail"])


def test_forbidden_extra_keys_and_arbitrary_validator_messages_are_redacted(client):
    response = client.post("/api/v1/auth/register", json={
        "username": "synthetic_user", "email": "synthetic@example.invalid", "password": secrets.token_urlsafe(16),
        "role": "admin", "PRIVATE_TEST_MARKER": "do-not-echo",
    })
    assert response.status_code == 422
    assert any(item["loc"][-1] == "role" for item in response.json()["detail"])
    assert "PRIVATE_TEST_MARKER" not in response.text and "do-not-echo" not in response.text
    import asyncio
    from fastapi import Request
    from fastapi.exceptions import RequestValidationError
    from app.error_contract import validation_error
    error = RequestValidationError([{"type": "value_error", "loc": ("body", "PRIVATE_TEST_MARKER"),
                                    "msg": "Value error, PRIVATE_TEST_MARKER", "input": "do-not-echo"}])
    result = asyncio.run(validation_error(Request({"type": "http", "path": "/"}), error))
    assert b"PRIVATE_TEST_MARKER" not in result.body and b"do-not-echo" not in result.body


def test_server_errors_never_echo_exception_text_or_query_values_even_in_debug(client, caplog):
    async def fail(request): raise RuntimeError("PRIVATE_TEST_MARKER")
    route = Route("/__tests__/safe-error", fail)
    client.app.router.routes.append(route)
    old = client._transport.raise_server_exceptions
    client._transport.raise_server_exceptions = False
    try:
        response = client.get("/__tests__/safe-error?secret=PRIVATE_TEST_MARKER")
    finally:
        client._transport.raise_server_exceptions = old
        client.app.router.routes.remove(route)
    assert response.status_code == 500 and response.json()["error_code"] == "INTERNAL_ERROR"
    assert "PRIVATE_TEST_MARKER" not in response.text and "PRIVATE_TEST_MARKER" not in caplog.text
    assert response.json()["request_id"]


def test_raster_binary_is_never_interpreted_as_plain_report_text(tmp_path, monkeypatch):
    from app.services import ocr

    path = tmp_path / "source.jpeg"
    Image.new("RGB", (16, 16)).save(path)
    # A photograph is read as a report only by OCR (an explicit read-as-report upload); its bytes are never decoded
    # as text. A blank picture yields no text, and without OCR nothing is read at all.
    with pytest.raises(ValueError, match="OCR"):
        document_parser.parse_clinical_document_pages(path)
    monkeypatch.setattr(ocr, "ocr_available", lambda: False)
    with pytest.raises(ValueError, match="OCR is not configured"):
        document_parser.parse_clinical_document_pages(path)
    with pytest.raises(ValueError, match="UNSUPPORTED_DOCUMENT_FORMAT"):
        document_parser.parse_clinical_document_pages(tmp_path / "source.dcm", b"\x00" * 132)
    tensor, size = image_processor.preprocess_image(path)
    assert size == (16, 16) and tensor.shape == (1, 3, 224, 224) and np.isfinite(tensor).all()


def test_image_metadata_and_preprocessing_follow_browser_exif_orientation(tmp_path):
    path = tmp_path / "rotated.jpg"
    image = Image.new("RGB", (12, 7)); exif = image.getexif(); exif[274] = 6
    image.save(path, exif=exif)
    tensor, size = image_processor.preprocess_image(path)
    assert size == (7, 12) and tensor.dtype == np.float32


def test_descriptive_quality_is_bounded_and_never_clears_a_medical_applicability_gate():
    from app.services.raster_quality import describe
    flat = describe(Image.new("RGB", (1024,768), "white"))
    assert max(flat["sample_dimensions"]) <= 256
    assert flat["clinical_applicability_verified"] is False and flat["entropy_bits"] == 0
    assert "NEAR_UNIFORM_IMAGE_REVIEW_REQUIRED" in flat["flags"]


def test_model_dashboard_is_preserved_but_never_promoted_to_primary_report_evidence(tmp_path, monkeypatch):
    text = "MedTwin Model Arena Validation Center Dataset Registry\nGlucose 90 mg/dL. Pleural effusion."
    kind = page_classifier.classify_page(text)
    assert kind["document_type"] == "SOFTWARE_SCREEN_CAPTURE"
    monkeypatch.setattr(derived_text, "prepared", lambda *args: (text, [0], [{"page": 1, "method": "EMBEDDED_TEXT", "document_type": kind}]))
    result = nlp_processor.analyze_clinical_report(tmp_path / "source.pdf", "a"*64)
    assert result["measurements"] == result["statements"] == []
    assert result["provenance"]["secondary_software_pages_excluded"] == [1]
    assert result["label"] == "SECONDARY_SOFTWARE_ARTIFACT_REQUIRES_REVIEW"
    assert page_classifier.classify_page("Laboratory report. Specimen serum. Glucose 90 mg/dL. Units mg/dL.")["document_type"] != "SOFTWARE_SCREEN_CAPTURE"


def test_concurrent_document_views_share_one_read_and_release_flight_registry(tmp_path, monkeypatch):
    calls, cache, lock = [], {}, threading.Lock()
    prepared = ("SYNTHETIC fixture", [0], [{"page": 1}])
    def read(path):
        calls.append(path)
        time.sleep(.05)
        return prepared
    monkeypatch.setattr(nlp_processor, "prepare_report_document", read)
    monkeypatch.setattr(derived_text, "load", lambda identity: cache.get(identity))
    monkeypatch.setattr(derived_text, "save", lambda identity, result: cache.update({identity: result}))
    with ThreadPoolExecutor(max_workers=8) as workers:
        results = list(workers.map(lambda _: derived_text.prepared(tmp_path / "fixture.pdf", "a"*64), range(8)))
    assert all(item == prepared for item in results) and len(calls) == 1
    assert not derived_text._flights
