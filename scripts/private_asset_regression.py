"""Private operator regression on explicitly supplied files; no clinical score or training.

Runs in a fresh encrypted database/upload store outside the checkout. Identified
sources are never falsely attested as de-identified: public upload refusal is
tested, then authorized private operator copies enter the canonical services.
Set "read_as": "REPORT" on manifest entries for photographs of printed reports.
"""
from __future__ import annotations
import argparse
import base64
from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def digest(path: Path) -> str:
    with path.open("rb") as handle: return hashlib.file_digest(handle, "sha256").hexdigest()


def validate_sources(manifest: dict) -> list[dict]:
    import re
    if manifest.get("schema_version") != "medtwin.private-user-assets.v1": raise ValueError("SOURCE_SCHEMA_INVALID")
    rows = manifest.get("assets")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10: raise ValueError("SOURCE_COUNT_INVALID")
    ids = set()
    for row in rows:
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", row.get("asset_id", "")) or row["asset_id"] in ids:
            raise ValueError("SOURCE_ID_INVALID")
        ids.add(row["asset_id"])
        path = Path(row["path"])
        if not path.is_absolute() or not path.is_file() or path.suffix.lower() not in {".pdf", ".png", ".jpg", ".jpeg", ".bmp"} or path.stat().st_size > 32*1024**2:
            raise ValueError("SOURCE_FORMAT_OR_SIZE_INVALID")
        if "read_as" in row and (row["read_as"] != "REPORT" or path.suffix.lower() == ".pdf"):
            raise ValueError("SOURCE_READ_AS_INVALID")
    return rows


def _configure(directory: Path):
    os.environ.update({"ENVIRONMENT": "test", "DEBUG": "false", "DEV_SEED_ENABLED": "false",
                       "SECRET_KEY": secrets.token_hex(32), "DATABASE_URL": f"sqlite:///{(directory/'test.db').as_posix()}",
                       "UPLOAD_DIR": str(directory/'uploads'), "MEDTWIN_DB_ENCRYPTION": "sqlcipher", "MEDTWIN_DB_KEY": secrets.token_hex(32),
                       "MEDTWIN_STORAGE_ENCRYPTION": "required", "MEDTWIN_STORAGE_KEYS": base64.b64encode(secrets.token_bytes(32)).decode(),
                       "MEDTWIN_PRIVATE_REFERENCE_DIR": str(directory/'references'), "MEDTWIN_PRIVATE_REFERENCE_KEY_FILE": str(directory/'reference.key'),
                       "MEDTWIN_OBJECT_STORE": "off", "MEDTWIN_SHARED_WORKSPACE": "false", "MEDTWIN_OPEN_WORKSPACE_ACCOUNT": "",
                       "MEDTWIN_JOB_EXECUTION": "inline",
                       "MEDTWIN_SCISPACY": "off", "MEDTWIN_CLINICAL_NLP": "off", "MEDTWIN_RADGRAPH": "off"})
    for name in ("MEDTWIN_STORAGE_KEY_FILE", "BLOB_READ_WRITE_TOKEN", "BLOB_STORE_ID", "VERCEL", "VERCEL_ENV"):
        os.environ.pop(name, None)


def run(manifest: dict, output: Path) -> dict:
    rows = validate_sources(manifest)
    output = output.resolve()
    if output.is_relative_to(ROOT) or output.exists(): raise ValueError("NEW_PRIVATE_EXTERNAL_OUTPUT_REQUIRED")
    if any(name == "app" or name.startswith("app.") for name in sys.modules):
        raise ValueError("FRESH_PROCESS_REQUIRED_FOR_PRIVATE_TEST_ISOLATION")
    output.parent.mkdir(parents=True, exist_ok=True)
    before = {row["asset_id"]: digest(Path(row["path"])) for row in rows}
    report = {"schema_version": "medtwin.private-asset-regression.v1", "scope": "OWNER_SUPPLIED_DEVELOPMENT_REGRESSION_ASSETS",
              "clinical_accuracy": "NOT_MEASURED_NO_INDEPENDENT_GOLD", "clinical_approval": False,
              "deidentification_attested": False, "raw_patient_text_in_output": False, "model_training": False,
              "originals_unchanged": False, "assets": []}
    report["processor_source_sha256"] = {name: digest(ROOT/"backend/app/services"/(name+".py"))
                                         for name in ("ocr", "document_parser", "nlp_processor", "page_classifier", "image_processor", "raster_quality", "derived_text")}
    with tempfile.TemporaryDirectory(prefix="medtwin-private-runtime-", dir=output.parent) as folder:
        runtime = Path(folder).resolve()
        assert runtime.is_relative_to(output.parent) and runtime != output.parent
        _configure(runtime)
        sys.path.insert(0, str(ROOT/'backend'))
        from fastapi.testclient import TestClient
        from pypdf import PdfReader
        from app.database import SessionLocal, engine
        from app.main import app
        from app.models.entities import User, UserRole, VerificationStatus, Case, UploadedFile, ModalityType, Finding, MedicalMeasurement
        from app.services import upload_store, derived_text
        from app.services.auth import create_access_token, get_password_hash
        from app.services.analysis_runner import execute_upload_analysis
        from app.services.image_processor import preprocess_image
        with TestClient(app) as client:
            with SessionLocal() as db:
                owner = User(username="private_operator_control", email="private-control@example.invalid", hashed_password=get_password_hash(secrets.token_urlsafe(24)), role=UserRole.CLINICIAN,
                             verification_status=VerificationStatus.VERIFIED, is_active=True)
                other = User(username="isolation_control", email="isolation-control@example.invalid", hashed_password=get_password_hash(secrets.token_urlsafe(24)), role=UserRole.CLINICIAN,
                             verification_status=VerificationStatus.VERIFIED, is_active=True)
                db.add_all([owner, other]); db.commit(); db.refresh(owner); db.refresh(other)
                token = create_access_token({"sub": owner.username, "role": owner.role.value})
                other_token = create_access_token({"sub": other.username, "role": other.role.value})
                headers = {"Authorization": f"Bearer {token}"}; other_headers = {"Authorization": f"Bearer {other_token}"}
                for source in rows:
                    identity, path = source["asset_id"], Path(source["path"])
                    suffix = path.suffix.lower()
                    modality = ModalityType.REPORT if suffix == ".pdf" or source.get("read_as") == "REPORT" else ModalityType.IMAGE
                    mime_type = {".pdf": "application/pdf", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
                                 ".png": "image/png", ".bmp": "image/bmp"}[suffix]
                    row = {"asset_id": identity, "source_sha256": before[identity], "modality": modality.value,
                           "status": "FAILED", "embedded_images_checked": 0}
                    started = time.perf_counter()
                    try:
                        case = Case(pseudonymous_id=f"PRIVATE-QA-{identity}", created_by_id=owner.id)
                        db.add(case); db.commit(); db.refresh(case)
                        raw = path.read_bytes()
                        # Validate the public gate using the real bytes without asserting that identifiers are absent.
                        upload_fields = {"deidentified": "false"}
                        if source.get("read_as") == "REPORT":
                            upload_fields["read_as"] = "REPORT"
                        refused = client.post(f"/api/v1/cases/{case.id}/uploads", headers=headers,
                                              files={"file": (identity+path.suffix, raw, mime_type)}, data=upload_fields)
                        assert refused.status_code == 400, "PUBLIC_DEIDENTIFICATION_GATE_NOT_ENFORCED"
                        owned_copy = runtime/("owned-"+identity+path.suffix)
                        owned_copy.write_bytes(raw)  # Never pass a user original to the move/encrypt storage API.
                        stored = runtime/'uploads'/(identity+path.suffix)
                        stored.parent.mkdir(exist_ok=True)
                        upload_store.store(owned_copy, stored)
                        assert upload_store.stored_file_encrypted(stored)
                        record = UploadedFile(case_id=case.id, filename=identity+path.suffix, stored_filename=stored.name,
                                              file_path=str(stored), file_hash=before[identity], file_size_bytes=len(raw),
                                              mime_type=mime_type, modality=modality,
                                              is_associated=True, association_notes="Private owner-authorized regression, not deidentified or independent clinical validation.")
                        db.add(record); db.commit(); db.refresh(record)
                        run = execute_upload_analysis(db, record, owner)
                        findings = db.query(Finding).filter(Finding.inference_run_id==run.id).all()
                        assert len(findings) == 1
                        provenance = findings[0].evidence_provenance or {}
                        assert provenance.get("input_hash") == before[identity]
                        row.update(run_status=run.status.value, findings=len(findings), source_bound=True, processing_seconds=run.execution_time_ms/1000,
                                   persisted_measurements=db.query(MedicalMeasurement).filter(MedicalMeasurement.source_file_id==record.id).count(),
                                   source_pages=provenance.get("page_count", 1), secondary_software_pages_excluded=provenance.get("secondary_software_pages_excluded", []))
                        if modality == ModalityType.REPORT:
                            row["ocr_pages"] = provenance["ocr_page_count"]
                            row["extracted_statements"] = provenance["statement_count"]
                            for page in provenance["pages"]:
                                for line in page.get("lines", []):
                                    box = line.get("bbox_xyxy")
                                    if box: assert len(box)==4 and all(math.isfinite(v) for v in box) and box[0]<=box[2] and box[1]<=box[3]
                        if suffix == ".pdf":
                            reader = PdfReader(io.BytesIO(raw)); assert row["source_pages"] == len(reader.pages)
                            for number, page in enumerate(reader.pages):
                                for index, embedded in enumerate(page.images):
                                    image_path = runtime/f"embedded-{identity}-{number}-{index}.png"
                                    image = embedded.image
                                    image.save(image_path, "PNG")
                                    tensor, dimensions = preprocess_image(image_path)
                                    assert tensor.shape==(1,3,224,224) and min(dimensions)>0 and __import__('numpy').isfinite(tensor).all()
                                    row["embedded_images_checked"] += 1
                                    image.close(); image_path.unlink()
                            warm_started = time.perf_counter(); cached = derived_text.prepared(path, before[identity])
                            row["warm_cache_seconds"] = time.perf_counter()-warm_started
                            assert len(cached[2]) == len(reader.pages)
                        elif modality == ModalityType.REPORT:
                            assert row["source_pages"] == row["ocr_pages"] == 1
                        else:
                            row["model_state"] = findings[0].label
                            row["image_quality"] = provenance.get("image_quality")
                            assert findings[0].label == "MODEL_UNAVAILABLE"
                        assert client.get(f"/api/v1/cases/{case.id}/findings", headers=headers).status_code == 200
                        assert client.get(f"/api/v1/cases/{case.id}/findings", headers=other_headers).status_code in {403,404}
                        anatomy = client.get(f"/api/v1/cases/{case.id}/anatomy-evidence", headers=headers)
                        assert anatomy.status_code == 200
                        row.update(status="PROCESSED_SOURCE_BOUND_PRIVATE_REGRESSION", isolated_access=True, public_upload_gate_refused=True)
                    except Exception as exc:
                        db.rollback(); row.update(error_type=type(exc).__name__)
                    row["seconds"] = time.perf_counter()-started
                    report["assets"].append(row)
                    # Fixed progress only; no path, text, diagnostic value or original filename.
                    print(json.dumps({"asset_id": identity, "status": row["status"]}), file=sys.__stdout__, flush=True)
        engine.dispose()
    report["originals_unchanged"] = all(digest(Path(row["path"]))==before[row["asset_id"]] for row in rows)
    report["status"] = "PASSED_PRIVATE_REGRESSION" if report["originals_unchanged"] and all(row["status"].startswith("PROCESSED") for row in report["assets"]) else "FAILED_PRIVATE_REGRESSION"
    with output.open("x", encoding="utf-8") as handle: json.dump(report, handle, indent=2); handle.write("\n")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.manifest.stat().st_size > 1024**2: raise ValueError("SOURCE_MANIFEST_TOO_LARGE")
    with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
        result = run(json.loads(args.manifest.read_text(encoding="utf-8")), args.output)
    print(json.dumps({"status": result["status"], "assets": len(result["assets"]), "originals_unchanged": result["originals_unchanged"], "clinical_accuracy": result["clinical_accuracy"]}))
    return 0 if result["status"] == "PASSED_PRIVATE_REGRESSION" else 1


if __name__ == "__main__":
    raise SystemExit(main())
