import hashlib
import importlib.util
import json
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("medtwin_research_release", ROOT / "scripts/research_release.py")
release = importlib.util.module_from_spec(spec); spec.loader.exec_module(release)


def test_release_audit_rejects_unknown_rights_missing_ci_ignored_license_and_patient_formats(tmp_path):
    source = tmp_path / "readme.md"; source.write_text("SYNTHETIC SOFTWARE RELEASE FIXTURE")
    (tmp_path / "LICENSE").write_text("Imported upstream terms, not repository-owned")
    payload = {"schema_version": "medtwin.research-release.v1", "version": "2.0.0-research", "files": [
        {"path": "readme.md", "category": "documentation", "sha256": hashlib.sha256(source.read_bytes()).hexdigest(), "rights_requirements": []}]}
    result = release.audit(payload, tmp_path)
    assert result["status"] == "RELEASE_BLOCKED" and "OWNED_CODE_LICENSE_NOT_ESTABLISHED" in result["blockers"]
    assert "HOSTED_CI_NOT_VERIFIED_ON_SOURCE_SHA" in result["blockers"]
    assert "RIGHTS_INVENTORY_UNAVAILABLE" in result["blockers"]
    payload["files"][0]["path"] = str(source.resolve())
    assert "RELEASE_FILE_INVALID" in release.audit(payload, tmp_path)["blockers"]
    patient = tmp_path / "record.dcm"; patient.write_bytes(b"Not real patient data")
    payload["files"][0]["path"] = patient.name
    assert "RELEASE_FILE_INVALID" in release.audit(payload, tmp_path)["blockers"]
    with pytest.raises(ValueError, match="NEW_EXTERNAL"): release.bundle(payload, tmp_path / "inside", tmp_path)


def test_release_invalid_spec_does_not_become_a_candidate(tmp_path):
    for value in (None, {}, {"files": None}, {"files": []}):
        if value is None:
            with pytest.raises(ValueError): release.audit(value, tmp_path)
        else:
            assert release.audit(value, tmp_path)["status"] == "RELEASE_BLOCKED"
