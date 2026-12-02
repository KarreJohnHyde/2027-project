"""scripts/register_research_datasets_2026_11_21.py: append-only registration with verified archives and recorded
restrictions (owner approval 2026-11-21). Uses throwaway files; the real registry is not touched."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import register_research_datasets_2026_11_21 as reg  # noqa: E402


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    tasks = tmp_path / "tasks.json"
    tasks.write_bytes(json.dumps({"generated_at": "2026-11-06", "datasets": [{"id": "kvasir-seg", "tasks": [{"task_id": "kvasir-seg-polyp-segmentation"}]}]},
                                 indent=2).replace("\n", "\r\n").encode() + b"\r\n")
    rsna = tmp_path / "rsna.zip"
    rsna.write_bytes(b"synthetic rsna archive")
    mitbih = tmp_path / "mitbih.zip"
    mitbih.write_bytes(b"synthetic mitbih archive")
    digest = hashlib.sha256(mitbih.read_bytes()).hexdigest()
    (tmp_path / "mitbih.zip.receipt.json").write_text(json.dumps({
        "source_url": reg.MITBIH_SOURCE_URL, "sha256": digest, "bytes": mitbih.stat().st_size,
        "licence": reg.MITBIH_LICENCE, "downloaded_at": "2026-11-14T07:10:50+00:00",
        "licence_evidence": {"page": reg.MITBIH_PUBLISHER_PAGE, "page_sha256": reg.MITBIH_PAGE_SHA256,
            "retrieved_at": "2026-11-14", "marker": "Open Data Commons Attribution License", "marker_found": True}}), encoding="utf-8")
    monkeypatch.setattr(reg, "TASKS", tasks)
    monkeypatch.setattr(reg, "RSNA_ARCHIVE", rsna)
    monkeypatch.setattr(reg, "RSNA_SHA256", hashlib.sha256(rsna.read_bytes()).hexdigest())
    monkeypatch.setattr(reg, "MITBIH_ARCHIVE", mitbih)
    monkeypatch.setattr(reg, "MITBIH_SHA256", digest)
    return tasks, rsna


def test_both_datasets_are_appended_with_their_restrictions_and_hashes(sandbox):
    tasks, rsna = sandbox
    assert reg.main([]) == 0
    raw = tasks.read_bytes()
    assert b"\r\n" in raw  # existing line endings kept
    registry = json.loads(raw)
    by_id = {item["id"]: item for item in registry["datasets"]}
    assert list(by_id) == ["kvasir-seg", "rsna-ich-2019-png", "mitbih-arrhythmia-1.0.0"]  # appended, nothing replaced
    rsna_entry, mitbih_entry = by_id["rsna-ich-2019-png"], by_id["mitbih-arrhythmia-1.0.0"]
    assert rsna_entry["source_sha256"] == hashlib.sha256(rsna.read_bytes()).hexdigest()
    assert rsna_entry["license"]["redistribution"].startswith("NOT_PERMITTED")
    assert rsna_entry["license"]["commercial_use"].startswith("NOT_PERMITTED")
    assert "non-commercial purposes only" in rsna_entry["license"]["terms_text"]
    assert rsna_entry["tasks"][0]["commercial_development_eligible"] is False
    assert rsna_entry["tasks"][0]["task_id"] == "rsna-ich-slice-multilabel"
    assert mitbih_entry["tasks"][0]["task_id"] == "mitbih-aami-beats"
    assert "SUBJECT_OVERLAP_RECORDS_201_202" in mitbih_entry["tasks"][0]["flags"]
    assert mitbih_entry["license"]["commercial_use"].endswith("not authorised by the owner for this project (research scope only)")
    for entry in (rsna_entry, mitbih_entry):
        assert entry["license"]["authorization_status"] == "VERIFIED" and entry["license"]["citation"]
        assert entry["tasks"][0]["readiness"] == "READY_FOR_TRAINING" and entry["tasks"][0]["training_eligible"] is True


def test_registration_never_overwrites_an_existing_entry(sandbox):
    tasks, _ = sandbox
    reg.main([])
    before = tasks.read_bytes()
    with pytest.raises(SystemExit, match="ALREADY_REGISTERED"):
        reg.main([])
    assert tasks.read_bytes() == before


def test_a_changed_mitbih_archive_is_refused(sandbox, monkeypatch):
    tasks, _ = sandbox
    before = tasks.read_bytes()
    monkeypatch.setattr(reg, "MITBIH_SHA256", "0" * 64)
    with pytest.raises(SystemExit, match="MITBIH_ARCHIVE_HASH_MISMATCH"):
        reg.main([])
    assert tasks.read_bytes() == before


def test_dry_run_writes_nothing(sandbox):
    tasks, _ = sandbox
    before = tasks.read_bytes()
    assert reg.main(["--dry-run"]) == 0
    assert tasks.read_bytes() == before

def test_changed_rsna_archive_is_refused(sandbox):
    tasks, rsna = sandbox
    before = tasks.read_bytes()
    rsna.write_bytes(b"unrelated archive")
    with pytest.raises(SystemExit, match="RSNA_ARCHIVE_HASH_MISMATCH"):
        reg.main([])
    assert tasks.read_bytes() == before


@pytest.mark.parametrize("field, value", [("licence", "Permission denied"), ("sha256", "bad"), ("bytes", 0)])
def test_unverified_mitbih_receipt_is_refused(sandbox, field, value):
    tasks, _ = sandbox
    before = tasks.read_bytes()
    receipt = reg.MITBIH_ARCHIVE.with_suffix(".zip.receipt.json")
    data = json.loads(receipt.read_text(encoding="utf-8"))
    data[field] = value
    receipt.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(SystemExit, match="MITBIH_ARCHIVE_RIGHTS_RECEIPT_NOT_VERIFIED"):
        reg.main([])
    assert tasks.read_bytes() == before

@pytest.mark.parametrize("multislice", [False, True])
def test_rsna_training_entrypoints_refuse_missing_archive_rights(sandbox, monkeypatch, multislice):
    from ml_training import rsna_ich, rsna_ich_25d

    tasks, rsna = sandbox
    reg.main([])
    monkeypatch.setattr(rsna_ich, "ROOT", tasks.parent)
    monkeypatch.setattr(rsna_ich, "ARCHIVE", rsna)
    monkeypatch.setattr(rsna_ich, "enforce_training_license", lambda *args: {"authorized": True})
    registry = tasks.parent / "dataset_registry"
    registry.mkdir()
    record = json.loads(tasks.read_text())
    record["datasets"][-2]["source_archive"] = rsna.name
    (registry / "tasks.json").write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(rsna_ich, "read_samples", lambda *_: pytest.fail("opened RSNA source data"))
    monkeypatch.setattr(sys, "argv", ["rsna"])
    with pytest.raises(PermissionError, match="RSNA_ARCHIVE_DATASET_AND_ANNOTATION_TRAINING_RIGHTS_REQUIRED"):
        (rsna_ich_25d if multislice else rsna_ich).main()
