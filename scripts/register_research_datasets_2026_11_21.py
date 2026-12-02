"""Register the RSNA ICH and MIT-BIH datasets already used by registered research models (owner approval 2026-11-21).

P0-1 found that `brain_ct_rsna_ich_classifier` and `ecg_mitbih_beat_classifier` name dataset tasks that were absent
from dataset_registry/tasks.json. Their rights were recorded only inside the model bundles. On 2026-11-21 the owner
approved registering both: "RSNA: use the recorded November 4 permission evidence, subject to verifying the applicable
licence and usage restrictions. MIT-BIH: register using its documented ODC-By 1.0 licence evidence."

This script appends one entry per dataset and refuses to overwrite an existing id. It re-hashes each source archive
against its recorded digest. It records provenance, licence, usage restrictions, redistribution status and permitted
applications. Registration grants no redistribution and no commercial use, and changes no model, split or result.

    python scripts/register_research_datasets_2026_11_21.py [--dry-run]
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TASKS = ROOT / "dataset_registry" / "tasks.json"
RSNA_ARCHIVE = ROOT / "RSNA_PNG" / "rsna-ich-png.zip"
MITBIH_ARCHIVE = Path("C:/MedTwin_Datasets/MIT_BIH/mit-bih-arrhythmia-database-1.0.0.zip")
RSNA_SHA256 = "7d7676053954280ea0d0411790ef412656d12d7dae93ebc9bf7b5898af38516b"
MITBIH_PUBLISHER_PAGE = "https://physionet.org/content/mitdb/1.0.0/"
MITBIH_PAGE_SHA256 = "e53b0555daa5150fdcc31fb741f3df62dff6282d09340b8048fb249817ac1525"
MITBIH_SOURCE_URL = "https://physionet.org/static/published-projects/mitdb/mit-bih-arrhythmia-database-1.0.0.zip"
MITBIH_LICENCE = "Open Data Commons Attribution License v1.0"
MITBIH_SHA256 = "47b26926927c11bd9174154d367c811afc1b186f650f8a205931ca8c520f0a87"
RSNA_TERMS = ("\u201cYou may access and use these de-identified imaging datasets and annotations (\u201cthe data\u201d) for non-commercial "
              "purposes only, including academic research and education, as long as you agree to abide by the following provisions: "
              "Not to make any attempt to identify or contact any individual(s) who may be the subjects of the data. You may not share "
              "or redistribute a copy of any portion or all of the data in any form.\u201d")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 24), b""):
            digest.update(block)
    return digest.hexdigest()


def rsna_entry(archive_sha256: str) -> dict:
    return {
        "id": "rsna-ich-2019-png",
        "archive": "RSNA_PNG",
        "title": "RSNA Intracranial Hemorrhage Detection (2019), training set as a PNG conversion",
        "modality": "CT",
        "system": "brain",
        "identity": "753,015 labelled head CT slices from 18,937 patients (counted in the sample manifest; single-window PNG) with stage-2 multi-label haemorrhage labels; patient and study identifiers in train_metadata.csv inside the archive",
        "labels": "SLICE_MULTILABEL_HAEMORRHAGE",
        "official_splits": False,
        "patient_ids": "PRESENT",
        "source_archive": "RSNA_PNG/rsna-ich-png.zip",
        "source_sha256": archive_sha256,
        "files": None,
        "location": "D:/project",
        "provenance": {
            "publisher": "Radiological Society of North America (RSNA), with the American Society of Neuroradiology",
            "publisher_distribution": "https://registry.opendata.aws/rsna-intracranial-hemorrhage-detection/ (controlled access through RSNA)",
            "local_copy": "A third-party PNG conversion of the RSNA training set (archive dated 2022-03-27). There is no download receipt. Its origin as a licensed RSNA download rests on the owner's statement of 2026-11-04 and is not independently verified here.",
            "archive_hash_recorded_on": "2026-11-21",
        },
        "license": {
            "status": "VERIFIED",
            "name": "RSNA Brain CT Hemorrhage Dataset terms: non-commercial use only (academic research and education); no re-identification or contact; no sharing or redistribution of any portion; citation required",
            "terms_text": RSNA_TERMS,
            "source": "https://registry.opendata.aws/rsna-intracranial-hemorrhage-detection/ (License section, read 2026-11-21)",
            "verified_on": "2026-11-21",
            "citation": "Flanders AE, et al. Construction of a Machine Learning Dataset through Collaboration: The RSNA 2019 Brain CT Hemorrhage Challenge. Radiology: Artificial Intelligence 2020;2(3):e190211. Cite as the \u201cBrain CT Hemorrhage Dataset, Copyright RSNA, 2019\u201d.",
            "authorization_status": "VERIFIED",
            "authorization_scope": "NON_COMMERCIAL_RESEARCH_UNDER_RECORDED_TERMS",
            "authorized_by": "project owner (recorded interactive statement 2026-11-04; registration approved in chat 2026-11-21)",
            "authorized_on": "2026-11-21",
            "authorization_reason": "Owner confirmed the licensed RSNA download on 2026-11-04 and approved registration on 2026-11-21, subject to the publisher's terms, which were verified the same day.",
            "redistribution": "NOT_PERMITTED (publisher terms: no sharing or redistribution of any portion of the data in any form)",
            "commercial_use": "NOT_PERMITTED (non-commercial grant only; commercial use of derived models is not addressed by the terms and is not authorised)",
            "restrictions": ["non-commercial academic research and education only", "no attempt to identify or contact any data subject",
                             "no sharing or redistribution of any portion of the data, including the local PNG conversion", "cite the dataset in published material"],
        },
        "privacy": "DE_IDENTIFIED_BY_PUBLISHER",
        "exact_duplicate_overlap": {},
        "notes": [
            "Registered on 2026-11-21 to close the P0-1 reconciliation gap: brain_ct_rsna_ich_classifier (trained 2026-11-04) names this task.",
            "Labels cover intracranial haemorrhage subtypes only: no ischaemic stroke, tumour or infection.",
        ],
        "tasks": [{
            "task_id": "rsna-ich-slice-multilabel",
            "type": "SLICE_MULTILABEL",
            "target": "any, epidural, intraparenchymal, intraventricular, subarachnoid and subdural haemorrhage per slice",
            "flags": ["TASK_SUPPORTED_BY_LABELS", "NON_COMMERCIAL_ONLY", "NO_REDISTRIBUTION"],
            "training_eligible": True,
            "commercial_development_eligible": False,
            "permitted_applications": ["non-commercial research training and evaluation of haemorrhage-detection models within this project"],
            "validation_ready": True,
            "readiness": "READY_FOR_TRAINING",
            "preparation": {
                "samples": 753015,
                "per_split": {"train": 604258, "val": 73946, "test": 74811},
                "split_method": "whole patients 80/10/10, seed 20261104 (ml_training/rsna_ich.py)",
                "sample_manifest": "D:\\project\\_derived\\datasets\\rsna-ich\\samples.csv",
                "dataset_version": "a1f6865986d5ada5b57ac86913d4411f5c60b9dea9d607d291d73df44dc39c68",
            },
        }],
    }


def mitbih_entry() -> dict:
    try:
        receipt = json.loads(MITBIH_ARCHIVE.with_name(MITBIH_ARCHIVE.name + ".receipt.json").read_text(encoding="utf-8"))
        evidence = receipt["licence_evidence"]
        verified = (
            receipt["source_url"] == MITBIH_SOURCE_URL and receipt["licence"] == MITBIH_LICENCE
            and receipt["sha256"] == MITBIH_SHA256 and receipt["bytes"] == MITBIH_ARCHIVE.stat().st_size
            and evidence["page"] == MITBIH_PUBLISHER_PAGE and evidence["page_sha256"] == MITBIH_PAGE_SHA256
            and evidence["marker"] == "Open Data Commons Attribution License" and evidence["marker_found"] is True
            and isinstance(evidence["retrieved_at"], str) and bool(evidence["retrieved_at"])
            and isinstance(receipt["downloaded_at"], str) and bool(receipt["downloaded_at"])
        )
    except (OSError, ValueError, KeyError, TypeError):
        verified = False
    if not verified:
        raise SystemExit("MITBIH_ARCHIVE_RIGHTS_RECEIPT_NOT_VERIFIED")
    return {
        "id": "mitbih-arrhythmia-1.0.0",
        "archive": "C:/MedTwin_Datasets/MIT_BIH",
        "title": "MIT-BIH Arrhythmia Database 1.0.0 (PhysioNet)",
        "modality": "ECG",
        "system": "heart",
        "identity": "48 two-channel ambulatory ECG records (30 min, 360 Hz) from 47 subjects with beat annotations; records 201 and 202 come from the same subject",
        "labels": "BEAT_ANNOTATIONS",
        "official_splits": False,
        "patient_ids": "RECORD_LEVEL_WITH_ONE_SHARED_SUBJECT",
        "source_archive": "mit-bih-arrhythmia-database-1.0.0.zip",
        "source_sha256": MITBIH_SHA256,
        "files": 705,
        "location": "C:/MedTwin_Datasets/MIT_BIH",
        "provenance": {
            "publisher": "PhysioNet (MIT Laboratory for Computational Physiology / Beth Israel Hospital)",
            "source_url": receipt["source_url"],
            "download_receipt": "C:/MedTwin_Datasets/MIT_BIH/mit-bih-arrhythmia-database-1.0.0.zip.receipt.json",
            "downloaded_at": receipt["downloaded_at"],
        },
        "license": {
            "status": "VERIFIED",
            "name": receipt["licence"],
            "source": receipt["licence_evidence"]["page"] + " (page sha256 " + receipt["licence_evidence"]["page_sha256"] + ", retrieved " + receipt["licence_evidence"]["retrieved_at"] + ")",
            "verified_on": "2026-11-14",
            "citation": "Moody GB, Mark RG. The impact of the MIT-BIH Arrhythmia Database. IEEE Eng in Med and Biol 20(3):45-50 (2001); Goldberger AL, et al. PhysioBank, PhysioToolkit, and PhysioNet. Circulation 101(23):e215-e220 (2000).",
            "authorization_status": "VERIFIED",
            "authorization_scope": "NON_COMMERCIAL_RESEARCH_UNDER_RECORDED_TERMS",
            "authorized_by": "project owner (download approved in chat 2026-11-14; registration approved in chat 2026-11-21)",
            "authorized_on": "2026-11-21",
            "authorization_reason": "Downloaded with the owner's approval on 2026-11-14 under ODC-By 1.0; registration approved on 2026-11-21.",
            "redistribution": "PERMITTED_BY_LICENCE_WITH_ATTRIBUTION; the project does not redistribute it",
            "commercial_use": "PERMITTED_BY_LICENCE; not authorised by the owner for this project (research scope only)",
            "restrictions": ["attribution required (ODC-By 1.0)", "project use limited to non-commercial research by owner decision"],
        },
        "privacy": "DE_IDENTIFIED_BY_PUBLISHER",
        "exact_duplicate_overlap": {},
        "notes": [
            "Registered on 2026-11-21 to close the P0-1 reconciliation gap: ecg_mitbih_beat_classifier (trained 2026-11-14) names this task.",
            "Patient independence limit: records 201 and 202 come from the same male subject (mitdbdir/intro.htm in the archive). In the de Chazal DS1/DS2 split used by the model, 201 is in DS1 (training) and 202 in DS2 (test), so one subject spans training and test. The model's recorded results are unchanged; this limitation applies to them.",
        ],
        "tasks": [{
            "task_id": "mitbih-aami-beats",
            "type": "BEAT_CLASSIFICATION",
            "target": "AAMI beat classes N, S, V, F (paced records excluded)",
            "flags": ["TASK_SUPPORTED_BY_LABELS", "SUBJECT_OVERLAP_RECORDS_201_202"],
            "training_eligible": True,
            "commercial_development_eligible": False,
            "permitted_applications": ["non-commercial research training and evaluation of beat classifiers within this project"],
            "validation_ready": True,
            "readiness": "READY_FOR_TRAINING",
            "preparation": {
                "split_method": "inter-patient DS1/DS2 (de Chazal 2004); 4 DS1 records for validation (seeded); paced records excluded",
                "per_split_beats": {"train": 41985, "val": 8984, "test": 49661},
                "dataset_version": MITBIH_SHA256,
            },
        }],
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    registry = json.loads(TASKS.read_text(encoding="utf-8"))
    existing = {item["id"] for item in registry["datasets"]}
    existing_tasks = {task["task_id"] for item in registry["datasets"] for task in item["tasks"]}
    mitbih_actual = sha256_file(MITBIH_ARCHIVE)
    if mitbih_actual != MITBIH_SHA256:
        raise SystemExit("MITBIH_ARCHIVE_HASH_MISMATCH")
    rsna_actual = sha256_file(RSNA_ARCHIVE)
    if rsna_actual != RSNA_SHA256:
        raise SystemExit("RSNA_ARCHIVE_HASH_MISMATCH")
    entries = [rsna_entry(rsna_actual), mitbih_entry()]
    for entry in entries:
        if entry["id"] in existing or entry["tasks"][0]["task_id"] in existing_tasks:
            raise SystemExit(f"ALREADY_REGISTERED: {entry['id']} (nothing is overwritten)")
    print(json.dumps([{"id": e["id"], "task": e["tasks"][0]["task_id"], "source_sha256": e["source_sha256"]} for e in entries], indent=1))
    if args.dry_run:
        return 0
    registry["datasets"].extend(entries)
    # Same format as the generated file: 2-space indent, ASCII with escapes, and its existing line endings.
    newline = "\r\n" if b"\r\n" in TASKS.read_bytes() else "\n"
    with TASKS.open("w", encoding="utf-8", newline=newline) as handle:
        handle.write(json.dumps(registry, indent=2, ensure_ascii=True) + "\n")
    print("registered", len(entries), "datasets in", TASKS.name)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
