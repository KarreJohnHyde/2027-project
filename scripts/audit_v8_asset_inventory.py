"""Read-only MedTwin V8 4-axis asset, archive, model, upstream source, and rights reconciler.

Reconciles dataset_registry/tasks.json (without treating bare root path 'D:/project'
existence as dataset payload presence), D:/MedTwin_Removed_Datasets_2026-11-06/moved.json,
artifacts/audits/cleanup-2026-11-06/permanent-cleanup-result.json,
C:/MedTwin_Archives_moved/medtwin-storage-recovery-20261027/MOVE-MANIFEST.json,
_derived/datasets, _derived/cache, model_registry/models.json, artifacts/third_party,
unregistered training candidates, rights_registry/resources.json, upstream source trees,
and public 3D anatomy assets into a single PHI-free audit JSON and CSV.

Does not touch D:/MedTwin_Private, does not read sealed test labels/patient IDs, and
does not decode heavy volumetric archives.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MOVED_JSON = Path("D:/MedTwin_Removed_Datasets_2026-11-06/moved.json")
DEFAULT_CLEANUP_JSON = ROOT / "artifacts/audits/cleanup-2026-11-06/permanent-cleanup-result.json"
DEFAULT_ARCHIVE_MANIFEST = Path("C:/MedTwin_Archives_moved/medtwin-storage-recovery-20261027/MOVE-MANIFEST.json")
DEFAULT_D_ARCHIVES = Path("D:/MedTwin_Archives")

# Explicit payload probes for dataset_registry/tasks.json entries whose recorded `location`
# is the generic root `D:/project` or `D:/project/MedTwin_Datasets` so bare root existence
# never masks missing or intentionally deleted datasets.
TASK_PAYLOAD_PROBES: dict[str, tuple[str, ...]] = {
    "kvasir-v2": ("kvasir-dataset-v2",),
    "kvasir-v2-copy": ("dyed-lifted-polyps", "dyed-resection-margins", "esophagitis"),
    "gastrovision": ("Gastrovision",),
    "arcade": ("data/stenosis", "data/syntax"),
    "tez-roi-aug-kidney-stone": ("data.yaml", "train", "valid", "test"),
    "brain-stroke-ct": ("Brain_Stroke_CT_Dataset",),
    "brain-mri-tumor-4class-a": ("Training", "Testing"),
    "brain-mri-tumor-4class-b": ("Brain_Data_Organised",),
    "mri-tumor-detection-small": ("mri-tumor-detection-dataset(training and testing)",),
    "st000001-mr-study": ("ST000001",),
    "lung-cancer-ct": ("LungcancerDataSet", "MedTwin_Datasets/Lung_Cancer"),
    "liver-ct-volumes": ("segmentations", "volume_pt1"),
    "dataset-train-test-unlabelled": ("DATASET",),
    "kidney-ct-normal-tumor": ("DATASET",),
    "kidney-ct-4class": ("split_data",),
    "2d-segmentation-pairs": ("2d segmentation dataset",),
    "liver-fibrosis-f0-f4": ("DATASET",),
    "behsof-nafld": ("BEHSOF",),
    "brain-mri-multicondition": ("Brain_MRI_conditions.csv", "Brain_MRI_tumor.pdf"),
    "brain-tumor-ct-mri": ("DATASET",),
    "cerebrovascular-lesions-ct": ("cerebrovascular lesions",),
    "brain-stroke-ct-3class-external": ("External_test",),
    "kvasir-seg": ("Kvasir-SEG",),
    "ptb-xl-1.0.1": ("ptb-xl-a-large-publicly-available-electrocardiography-dataset-1.0.1/ptbxl_database.csv",),
    "uci-heart-failure-clinical-records": ("heart_failure_clinical_records_dataset.csv",),
    "uci-cirrhosis-mayo-pbc": ("cirrhosis.csv",),
    "acdc-cardiac-mri": ("database/training",),
    "c-nmc-2019": ("C-NMC_Leukemia",),
    "bone-fracture-roboflow-v4": ("BoneFractureYolo8",),
    "mura-v1.1": ("MURA-v1.1",),
    "echonet-dynamic": ("EchoNet-Dynamic",),
    "lidc-idri-xml": ("LIDC-XML-only",),
    "totalsegmentator-repository": ("TotalSegmentator-master",),
    "unknown-tfrecords": ("tfrecords",),
    "heart-csv": ("heart.csv",),
    "stroke-csv": ("healthcare-dataset-stroke-data.csv",),
    "epileptic-seizure-csv": ("Epileptic Seizure Recognition.csv",),
    "indian-liver-patient-csv": ("indian_liver_patient.csv",),
    "hepatitis-c-csv": ("HepatitisCdata.csv",),
    "kidney-disease-csv": ("kidney_disease.csv",),
    "diabetes-prediction-csv": ("diabetes_prediction_dataset.csv",),
    "thyroid-csv": ("cleaned_dataset_Thyroid1.csv", "hypothyroid"),
    "anemia-csv": ("anemia.csv",),
    "data-csv": ("data.csv",),
    "pcos-tables": ("PCOS_infertility.csv", "PCOS_data_without_infertility.xlsx"),
    "fetal-health-csv": ("fetal_health.csv",),
    "support2-csv": ("support2.csv",),
    "voc-images-root": ("1.xml", "10.xml"),
    "roboflow-train-folder": ("train-0",),
    "ultrasound-fetus": ("Ultrasound Fetus Dataset", "ultrasound_fetus.csv"),
    "lymphoma-cll-fl-mcl": ("CLL", "FL", "MCL"),
    "otoscopic-images": ("Otoscopic_Data",),
    "mtsamples": ("mtsamples.csv",),
    "mtsamples-final": ("mtsamples_final.csv",),
    "resized-images": ("resized_images",),
    "nbme-patient-notes": ("nbme_train.csv",),
    "medquad": ("medquad.csv",),
    "dataset-link": ("dataset_link.txt",),
    "thermal-dataset-folder": ("DATASET",),
    "nih-chestxray14": ("Data_Entry_2017.csv", "images_001"),
    "rsna-ich-2019-png": ("RSNA_PNG/rsna-ich-png.zip",),
    "isles-2022": ("MedTwin_Datasets/Stroke_ISLES2022",),
    "msd-task01-brain-tumour": ("MedTwin_Datasets/Brain_Tumour_MSD",),
}

P1_L1_BLOCKED_DATASETS = {"rsna-ich-2019-png", "mitbih-arrhythmia-1.0.0"}

UPSTREAM_REPOS_SPEC: list[dict[str, str]] = [
    {"name": "MONAI-dev", "rel": "MONAI-dev", "upstream": "https://github.com/Project-MONAI/MONAI", "license": "Apache-2.0", "role": "3D/2D reference source (pip monai installed in .venv)"},
    {"name": "MONAILabel-main", "rel": "MONAILabel-main", "upstream": "https://github.com/Project-MONAI/MONAILabel", "license": "Apache-2.0", "role": "reference source only; not imported by backend/app"},
    {"name": "TotalSegmentator-master", "rel": "TotalSegmentator-master", "upstream": "https://github.com/wasserth/TotalSegmentator", "license": "Apache-2.0", "role": "installed editable/package source in .venv; served by ct_organ_research.py"},
    {"name": "nnUNet-master", "rel": "nnUNet-master", "upstream": "https://github.com/MIC-DKFZ/nnUNet", "license": "Apache-2.0", "role": "installed nnunetv2 2.8.1 source in .venv; TotalSegmentator backbone"},
    {"name": "radgraph-master", "rel": "radgraph-master", "upstream": "https://github.com/Stanford-AIMI/radgraph", "license": "MIT", "role": "reference + source for traceable _derived/vendor/radgraph-tf5-{v1,v2}"},
    {"name": "radgraph-tf5-v2", "rel": "_derived/vendor/radgraph-tf5-v2", "upstream": "local traceable fork of radgraph 0.1.18", "license": "MIT", "role": "transformers 5.22.2 compatibility wheel/fork installed in .venv; served by radgraph_adapter.py"},
    {"name": "scispacy-main", "rel": "scispacy-main", "upstream": "https://github.com/allenai/scispacy", "license": "Apache-2.0", "role": "WSL ~/.medtwin/venv-nlp runtime source; served via wsl_runtime.py"},
    {"name": "cogstack-nlp-main", "rel": "cogstack-nlp-main", "upstream": "https://github.com/CogStack/CogStack-NLP", "license": "Apache-2.0", "role": "MedCAT/CogStack integration reference + example-medcat-v2-model-pack (untrained demo only)"},
    {"name": "MedCAT-main", "rel": "MedCAT-main", "upstream": "https://github.com/CogStack/MedCAT", "license": "Apache-2.0 / GPL-3.0 components", "role": "WSL ~/.medtwin/venv-clinical runtime source; medcat_adapter stays WEIGHTS_MISSING"},
    {"name": "EchoNet-Dynamic", "rel": "EchoNet-Dynamic", "upstream": "https://github.com/echonet/dynamic", "license": "Stanford AIMI RUA (code MIT / data restricted)", "role": "dataset + reference repo; echo_inference.py serves r2plus1d_18"},
    {"name": "Kvasir-SEG", "rel": "Kvasir-SEG", "upstream": "https://github.com/DebeshJha/Kvasir-SEG", "license": "Kvasir-SEG research/educational terms", "role": "dataset directory; segment.py & pretrained_unet.py train/serve polyp UNet"},
]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _norm_path_key(raw: str) -> str:
    return raw.replace("\\", "/").rstrip("/").lower()


def load_cleanup_records(
    moved_json: Path | None,
    cleanup_json: Path | None,
) -> tuple[set[str], set[str], set[str]]:
    """Collect intentionally deleted task reasons, paths, and basenames from the 2026-11-06 cleanup manifests."""
    deleted_reasons: set[str] = set()
    deleted_paths: set[str] = set()
    deleted_basenames: set[str] = set()

    if moved_json is not None and moved_json.is_file():
        data = json.loads(moved_json.read_text(encoding="utf-8"))
        for item in data.get("items", []):
            src = item.get("from") or ""
            if src:
                deleted_paths.add(_norm_path_key(src))
                deleted_basenames.add(Path(src).name.lower())
            for token in (item.get("reason") or "").split(","):
                cleaned = token.strip()
                if cleaned:
                    deleted_reasons.add(cleaned)

    if cleanup_json is not None and cleanup_json.is_file():
        data = json.loads(cleanup_json.read_text(encoding="utf-8"))
        for entry in data.get("d_drive_entries", []):
            if entry.get("status") in {"DELETED", "PARTIALLY_DELETED"} and entry.get("path"):
                p = entry["path"]
                deleted_paths.add(_norm_path_key(p))
                deleted_basenames.add(Path(p).name.lower())

    return deleted_reasons, deleted_paths, deleted_basenames


def load_archive_relocation_index(
    manifest_json: Path | None,
    d_archives_dir: Path | None,
) -> tuple[set[str], dict[str, str]]:
    """Index SHA-256 checksums and basenames of moved/retained archive files."""
    by_sha: set[str] = set()
    by_name: dict[str, str] = {}
    if manifest_json is not None and manifest_json.is_file():
        raw = json.loads(manifest_json.read_text(encoding="utf-8"))
        entries = raw if isinstance(raw, list) else raw.get("files", raw.get("entries", raw.get("items", [])))
        for entry in entries:
            sha = (entry.get("sha256") or "").strip().lower()
            if sha:
                by_sha.add(sha)
            rel = entry.get("relative") or entry.get("destination") or entry.get("source") or entry.get("name") or ""
            if rel:
                by_name[Path(rel).name.lower()] = rel
    if d_archives_dir is not None and d_archives_dir.is_dir():
        for item in d_archives_dir.iterdir():
            if item.is_file():
                by_name.setdefault(item.name.lower(), str(item))
            elif item.is_dir():
                for child in item.iterdir():
                    if child.is_file():
                        by_name.setdefault(child.name.lower(), str(child))
    return by_sha, by_name


def _manifest_for_task(task: dict[str, Any], root: Path) -> Path | None:
    for tk in task.get("tasks", []) or []:
        prep = tk.get("preparation") or {}
        manifest = prep.get("sample_manifest")
        if isinstance(manifest, str) and manifest.endswith((".csv", ".json")):
            candidate = Path(manifest)
            if not candidate.is_absolute():
                candidate = root / candidate
            return candidate
    return None


def resolve_task_payload(
    task: dict[str, Any],
    root: Path,
    deleted_reasons: set[str],
    deleted_paths: set[str],
    deleted_basenames: set[str],
    probes: dict[str, tuple[str, ...]] | None = None,
) -> tuple[str, str, list[str]]:
    """Determine physical dataset payload state without conflating bare 'D:/project' existence."""
    tid = task["id"]
    loc_raw = (task.get("location") or "").strip()
    norm_loc = _norm_path_key(loc_raw)
    root_norm = _norm_path_key(str(root))
    probe_map = probes if probes is not None else TASK_PAYLOAD_PROBES

    checked_paths: list[str] = []
    present_paths: list[str] = []

    if tid in probe_map:
        for rel in probe_map[tid]:
            p = root / rel
            checked_paths.append(rel)
            if p.exists():
                present_paths.append(rel)
    elif loc_raw and norm_loc != root_norm and norm_loc != _norm_path_key(str(root / "MedTwin_Datasets")):
        p = Path(loc_raw)
        checked_paths.append(loc_raw)
        if p.exists():
            present_paths.append(loc_raw)
    else:
        return "UNVERIFIABLE", "NO_SPECIFIC_PAYLOAD_PROBE", checked_paths

    manifest_path = _manifest_for_task(task, root)
    manifest_ok = manifest_path.is_file() if manifest_path is not None else None

    if present_paths:
        if manifest_path is not None and not manifest_ok:
            return "PARTIAL", "PAYLOAD_PRESENT_MANIFEST_MISSING", present_paths
        reason = "PAYLOAD_AND_MANIFEST_PRESENT" if manifest_ok else "PAYLOAD_PATH_PRESENT"
        return "VERIFIED_PRESENT", reason, present_paths

    loc_deleted = (
        tid in deleted_reasons
        or norm_loc in deleted_paths
        or any(Path(rel).name.lower() in deleted_basenames for rel in checked_paths)
        or any(_norm_path_key(str(root / rel)) in deleted_paths for rel in checked_paths)
    )
    if loc_deleted:
        return "INTENTIONALLY_ABSENT", "REMOVED_UNLICENSED_OR_SUPERSEDED_2026_11_06", checked_paths
    return "MISSING", "EXPECTED_PAYLOAD_NOT_FOUND", checked_paths


def reconcile_source_archive(
    task: dict[str, Any],
    archive_sha_set: set[str],
    archive_name_map: dict[str, str],
    physical_status: str,
) -> str:
    """Classify the task's `source_archive` provenance independent of extracted payload state."""
    sa = (task.get("source_archive") or "").strip()
    sha = (task.get("source_sha256") or "").strip().lower()
    if not sa:
        return "NO_ARCHIVE_RECORDED"
    if sa.startswith(("http://", "https://")) or "selected_series.json" in sa:
        return "PUBLISHER_URL_OR_SERIES_SPEC"
    sap = Path(sa)
    if sap.exists():
        return "AT_ORIGINAL_PATH"
    if sha and sha in archive_sha_set:
        return "RELOCATED_SHA256_MATCH"
    if sap.name.lower() in archive_name_map:
        return "RELOCATED_NAME_MATCH"
    if physical_status == "INTENTIONALLY_ABSENT":
        return "HISTORICAL_ZIP_NOT_RETAINED_INTENTIONALLY_ABSENT"
    if physical_status in {"VERIFIED_PRESENT", "PARTIAL"}:
        return "HISTORICAL_ZIP_NOT_RETAINED_PAYLOAD_PRESENT"
    return "ARCHIVE_AND_PAYLOAD_UNCONFIRMED"


def dataset_rights_v8(task: dict[str, Any], rights_entry: dict[str, Any] | None) -> tuple[str, str]:
    """Derive V8 rights status ('APPROVED_FOR_SCOPE' | 'REVIEW_REQUIRED' | 'BLOCKED') and reason."""
    tid = task["id"]
    lic_status = ((task.get("license") or {}).get("status") or "UNKNOWN").upper()
    flags = {f for tk in (task.get("tasks") or []) for f in (tk.get("flags") or [])}
    if tid in P1_L1_BLOCKED_DATASETS or "LICENSE_BLOCKED" in flags or lic_status in {"UNVERIFIED", "PERMISSION_UNVERIFIED"}:
        return "BLOCKED", f"license_status={lic_status}; owner_scope_review_required"
    if rights_entry and rights_entry.get("approval_status") == "APPROVED_FOR_SCOPE":
        return "APPROVED_FOR_SCOPE", "rights_registry=APPROVED_FOR_SCOPE"
    reg_status = rights_entry.get("approval_status") if rights_entry else "NOT_IN_RIGHTS_REGISTRY"
    return "REVIEW_REQUIRED", f"rights_registry={reg_status}; license_status={lic_status}"


def reconcile_derived_datasets(derived_root: Path) -> list[dict[str, Any]]:
    """Inspect derived dataset manifest folders (PHI-free counts only, no sealed test labels)."""
    rows: list[dict[str, Any]] = []
    if not derived_root.is_dir():
        return rows
    for folder in sorted(p for p in derived_root.iterdir() if p.is_dir()):
        files = sorted(f.name for f in folder.iterdir() if f.is_file())
        status = "POPULATED"
        note = "manifest_or_csv_present"
        row_count: int | None = None
        if not files:
            status = "EMPTY_DEFERRED" if folder.name == "rsna-ich-25d" else "EMPTY_DIR"
            note = (
                "TRAINING_UNRUN_AND_RSNA_RIGHTS_BLOCKED (ml_training/rsna_ich_25d.py, P1-L1)"
                if folder.name == "rsna-ich-25d"
                else "empty directory"
            )
        else:
            csv_file = next((folder / name for name in ("samples.csv", "pairs.csv") if (folder / name).is_file()), None)
            if csv_file is not None:
                with csv_file.open("r", encoding="utf-8", errors="replace") as handle:
                    row_count = max(0, sum(1 for _ in handle) - 1)
                if folder.name == "rsna-ich":
                    note = "samples.csv references RSNA_PNG/rsna-ich-png.zip entries; ood_sample.csv references extracted PNGs"
            elif (folder / "manifest.json").is_file():
                try:
                    data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
                    cases = data.get("cases") or data.get("records") or data.get("samples")
                    if isinstance(cases, list):
                        row_count = len(cases)
                except Exception:
                    pass
        rows.append({
            "name": folder.name,
            "files": files,
            "file_count": len(files),
            "record_count": row_count,
            "status": status,
            "note": note,
        })
    return rows


def reconcile_models_v8(
    models: list[dict[str, Any]],
    root: Path,
    ledger_by_id: dict[str, list[dict[str, Any]]],
    readiness_by_id: dict[str, dict[str, Any]],
    rights_by_id: dict[str, dict[str, Any]],
    *,
    verify_hashes: bool = False,
) -> list[dict[str, Any]]:
    """Produce independent 4-axis (physical, rights, runtime, science) classification for all 47 models."""
    rows: list[dict[str, Any]] = []
    for model in models:
        mid = model["model_id"]
        bundle = model.get("artifact_bundle") or {}
        ckpt_rel = bundle.get("checkpoint_path")
        expected_sha = bundle.get("checkpoint_sha256")
        weights_rel = model.get("weights_path")
        model_status = model.get("status", "UNKNOWN")

        observed_sha = None
        hash_status = "NO_CANONICAL_CHECKPOINT"
        if ckpt_rel:
            ckpt_path = Path(ckpt_rel) if Path(ckpt_rel).is_absolute() else root / ckpt_rel
            if not ckpt_path.is_file():
                physical = "MISSING"
                hash_status = "FILE_MISSING"
                sha_note = f"missing:{ckpt_rel}"
            elif verify_hashes and expected_sha:
                observed_sha = sha256_file(ckpt_path)
                physical = "VERIFIED_PRESENT" if observed_sha == expected_sha.lower() else "HASH_MISMATCH"
                hash_status = "MATCH" if physical == "VERIFIED_PRESENT" else "MISMATCH"
                sha_note = observed_sha[:16]
            else:
                physical = "VERIFIED_PRESENT" if ckpt_path.stat().st_size > 0 else "PARTIAL"
                hash_status = "NOT_CHECKED" if expected_sha else "EXPECTED_HASH_MISSING"
                sha_note = (expected_sha or "")[:16]
        else:
            if weights_rel:
                w_path = Path(weights_rel) if Path(weights_rel).is_absolute() else root / weights_rel
                physical = "VERIFIED_PRESENT" if w_path.exists() else "MISSING"
                sha_note = f"weights_dir:{weights_rel}"
            elif model_status in {"WEIGHTS_MISSING", "UNSUPPORTED"}:
                physical = "INTENTIONALLY_ABSENT"
                sha_note = f"no_checkpoint:{model_status}"
            else:
                physical = "VERIFIED_PRESENT"
                sha_note = "no_checkpoint_adapter_by_design"

        r_entry = rights_by_id.get(f"{mid}:weights")
        if r_entry and r_entry.get("approval_status") == "APPROVED_FOR_SCOPE":
            rights = "APPROVED_FOR_SCOPE"
        elif model_status == "UNSUPPORTED":
            rights = "BLOCKED"
        else:
            rights = "REVIEW_REQUIRED"

        ra = readiness_by_id.get(mid) or {}
        gate_info = ra.get("gate") or {}
        contract_info = ra.get("contract") or {}
        if hash_status in {"MISMATCH", "FILE_MISSING"}:
            runtime = "ARTIFACT_BLOCKED"
        elif model_status in {"WEIGHTS_MISSING", "UNSUPPORTED"}:
            runtime = "DEPENDENCY_BLOCKED"
        elif (
            mid in {"ct_kidney_tumour_segresnet", "cxr_torchxrayvision_densenet121", "ct_totalsegmentator_v2"}
            or gate_info.get("allowed") is False
            or contract_info.get("input_compatibility") == "GATED_BY_EVIDENCE"
        ):
            runtime = "EVIDENCE_GATED"
        elif not ckpt_rel:
            runtime = "ADAPTER_ONLY"
        elif contract_info.get("input_compatibility") == "PASS" and contract_info.get("output_validity") == "PASS":
            runtime = "E2E_PASSED"
        elif (ra.get("load") or {}).get("outcome") == "LOADED":
            runtime = "LOADABLE"
        else:
            runtime = "NOT_TESTED"

        led_list = ledger_by_id.get(mid) or []
        statuses = {rec.get("status") for rec in led_list}
        if not led_list:
            science = "NOT_EVALUATED"
        elif mid == "ct_kidney_tumour_segresnet" or (statuses == {"NO_METRICS_RECORDED"}):
            science = "FAILED_VALIDATION" if mid == "ct_kidney_tumour_segresnet" else "NOT_EVALUATED"
        elif statuses & {"TARGET_NOT_MET", "NOT_COMPARABLE_TO_98_PERCENT"}:
            science = "RESEARCH_ONLY"
        else:
            science = "NOT_EVALUATED"

        rows.append({
            "model_id": mid,
            "registry_status": model_status,
            "checkpoint_path": ckpt_rel,
            "weights_path": weights_rel,
            "sha_or_note": sha_note,
            "checkpoint_sha256_expected": expected_sha,
            "checkpoint_sha256_observed": observed_sha,
            "hash_status": hash_status,
            "in_rights_registry": r_entry is not None,
            "physical": physical,
            "rights": rights,
            "runtime": runtime,
            "science": science,
        })
    return rows


def run_audit(
    root: Path = ROOT,
    *,
    moved_json: Path | None = DEFAULT_MOVED_JSON,
    cleanup_json: Path | None = DEFAULT_CLEANUP_JSON,
    archive_manifest: Path | None = DEFAULT_ARCHIVE_MANIFEST,
    d_archives: Path | None = DEFAULT_D_ARCHIVES,
    verify_hashes: bool = False,
) -> dict[str, Any]:
    tasks_data = json.loads((root / "dataset_registry/tasks.json").read_text(encoding="utf-8"))
    tasks = tasks_data.get("datasets", [])
    models = json.loads((root / "model_registry/models.json").read_text(encoding="utf-8")).get("models", [])
    rights_entries = json.loads((root / "rights_registry/resources.json").read_text(encoding="utf-8")).get("resources", [])

    rights_by_id = {entry["resource_id"]: entry for entry in rights_entries}
    deleted_reasons, deleted_paths, deleted_basenames = load_cleanup_records(moved_json, cleanup_json)
    archive_shas, archive_names = load_archive_relocation_index(archive_manifest, d_archives)

    ledger_path = root / "docs/research/MODEL_EVALUATION_LEDGER.json"
    ledger_records = json.loads(ledger_path.read_text(encoding="utf-8")).get("records", []) if ledger_path.is_file() else []
    ledger_by_id: dict[str, list[dict[str, Any]]] = {}
    for rec in ledger_records:
        if rec.get("model_id"):
            ledger_by_id.setdefault(rec["model_id"], []).append(rec)

    readiness_files = sorted((root / "artifacts/ops-staging").glob("model-readiness-*.json"))
    readiness_by_id: dict[str, dict[str, Any]] = {}
    if readiness_files:
        rdata = json.loads(readiness_files[-1].read_text(encoding="utf-8"))
        for item in rdata.get("models", []):
            readiness_by_id[item["model_id"]] = item

    dataset_rows: list[dict[str, Any]] = []
    for task in tasks:
        tid = task["id"]
        physical, phys_reason, checked = resolve_task_payload(
            task, root, deleted_reasons, deleted_paths, deleted_basenames
        )
        rights_v8, rights_reason = dataset_rights_v8(task, rights_by_id.get(f"{tid}:dataset"))
        archive_state = reconcile_source_archive(task, archive_shas, archive_names, physical)
        ready_tasks = [tk.get("readiness") for tk in (task.get("tasks") or []) if tk.get("readiness")]
        runtime = "ADAPTER_ONLY" if ready_tasks else "NOT_TESTED"
        dataset_rows.append({
            "dataset_id": tid,
            "location": task.get("location"),
            "checked_paths": checked,
            "physical": physical,
            "physical_reason": phys_reason,
            "source_archive": task.get("source_archive"),
            "archive_reconciliation": archive_state,
            "rights": rights_v8,
            "rights_reason": rights_reason,
            "in_rights_registry": f"{tid}:dataset" in rights_by_id,
            "runtime": runtime,
            "science": "NOT_EVALUATED" if physical == "INTENTIONALLY_ABSENT" else "RESEARCH_ONLY",
        })

    model_rows = reconcile_models_v8(
        models, root, ledger_by_id, readiness_by_id, rights_by_id, verify_hashes=verify_hashes
    )
    derived_rows = reconcile_derived_datasets(root / "_derived/datasets")

    cache_dirs = []
    cache_root = root / "_derived/cache"
    if cache_root.is_dir():
        for d in sorted(p for p in cache_root.iterdir() if p.is_dir()):
            cache_dirs.append({"name": d.name, "top_items": sum(1 for _ in d.iterdir())})

    third_party_bundles = []
    tp_root = root / "artifacts/third_party"
    if tp_root.is_dir():
        for d in sorted(p for p in tp_root.iterdir() if p.is_dir()):
            files = [f for f in d.rglob("*") if f.is_file()]
            third_party_bundles.append({
                "name": d.name,
                "file_count": len(files),
                "total_mib": round(sum(f.stat().st_size for f in files) / (1024 ** 2), 2),
                "note": (
                    "KNOWN_UNAVAILABLE under transformers>=5 + open-clip-torch==3.2.0 per 2026-11-15 decision"
                    if d.name == "biomedclip" else "installed weights bundle"
                ),
            })

    candidates = [
        ("kvasir_polyp_v2_candidate", root / "artifacts/development/kvasir-seg-resnet18-unet-gpu-v2-rerun2/run"),
        ("ct_pancreas_tumour_segresnet_cpu_r1", root / "artifacts/training/ct_pancreas_tumour_segresnet_cpu_r1"),
        ("ct_liver_tumour_segresnet_cpu_r1", root / "artifacts/training/ct_liver_tumour_segresnet_cpu_r1"),
        ("ct_kidney_tumour_segresnet_cpu_r2", root / "artifacts/training/ct_kidney_tumour_segresnet_cpu_r2"),
    ]
    candidate_rows = []
    for name, cdir in candidates:
        files = {f.name: round(f.stat().st_size / (1024 ** 2), 2) for f in cdir.iterdir() if f.is_file()} if cdir.is_dir() else {}
        # A persisted RUNNING record can survive a reboot. It describes the last write only.
        record_path = next((cdir / f for f in ("execution.json", "candidate.json") if (cdir / f).is_file()), None)
        record = json.loads(record_path.read_text(encoding="utf-8")) if record_path else {}
        candidate_rows.append({
            "candidate_id": name, "state": record.get("execution_status") or record.get("state") or "NO_STATE_RECORDED",
            "record_source": record_path.name if record_path else None, "exists": cdir.is_dir(),
            "checkpoint_present": any((cdir / f).is_file() and (cdir / f).stat().st_size > 0 for f in ("best.pt", "model.pt")),
            "completed_epochs_recorded": len(record["epochs"]) if isinstance(record.get("epochs"), list) else None,
            "planned_epochs": (record.get("config") or {}).get("epochs"),
            "test_started_marker_present": (cdir / "test-started.json").is_file(), "files_mib": files,
        })

    upstream_rows = [
        {**spec, "present_on_disk": (root / spec["rel"]).exists()} for spec in UPSTREAM_REPOS_SPEC
    ]

    anatomy_manifest = root / "public/anatomy/manifest.json"
    anatomy_summary: dict[str, Any] = {"manifest_present": anatomy_manifest.is_file()}
    if anatomy_manifest.is_file():
        adata = json.loads(anatomy_manifest.read_text(encoding="utf-8"))
        totals = adata.get("totals") or {}
        systems = adata.get("systems", [])
        variants = totals.get("variants") or sum(len(s.get("variants", [])) for s in systems)
        structures = totals.get("atlas_structures") or len(adata.get("atlas_structures", []))
        public_glbs = sum(1 for _ in (root / "public").rglob("*.glb"))
        blend_files = ["heart blender/Untitled.blend", "heart blender/Untitled1.blend", "heart blender/Untitled2.blend", "heart blender/Untitled3.blend", ".cache/phases-blender-control.blend", ".cache/phases-blender-control-rotated.blend"]
        anatomy_summary.update({
            "systems": totals.get("systems") or len(systems),
            "variants": variants,
            "structures": structures,
            "public_glb_files": public_glbs,
            "known_blend_files_present": sum(1 for rel in blend_files if (root / rel).is_file()),
        })

    task_ids = {t["id"] for t in tasks}
    model_ids = {m["model_id"] for m in models}
    rr_ds_ids = {r["resource_id"].split(":", 1)[0] for r in rights_entries if r.get("resource_type") == "dataset"}
    rr_wt_ids = {r["resource_id"].split(":", 1)[0] for r in rights_entries if r.get("resource_type") == "weights"}

    summary = {
        "tasks_total": len(dataset_rows),
        "tasks_physical_counts": {st: sum(1 for r in dataset_rows if r["physical"] == st) for st in sorted({r["physical"] for r in dataset_rows})},
        "tasks_rights_counts": {st: sum(1 for r in dataset_rows if r["rights"] == st) for st in sorted({r["rights"] for r in dataset_rows})},
        "tasks_archive_counts": {st: sum(1 for r in dataset_rows if r["archive_reconciliation"] == st) for st in sorted({r["archive_reconciliation"] for r in dataset_rows})},
        "models_total": len(model_rows),
        "models_physical_counts": {st: sum(1 for r in model_rows if r["physical"] == st) for st in sorted({r["physical"] for r in model_rows})},
        "models_runtime_counts": {st: sum(1 for r in model_rows if r["runtime"] == st) for st in sorted({r["runtime"] for r in model_rows})},
        "models_science_counts": {st: sum(1 for r in model_rows if r["science"] == st) for st in sorted({r["science"] for r in model_rows})},
        "derived_datasets_total": len(derived_rows),
        "rights_total": len(rights_entries),
        "rights_all_review_required": sum(1 for r in rights_entries if r.get("approval_status") == "REVIEW_REQUIRED"),
        "tasks_missing_from_rights_registry": sorted(task_ids - rr_ds_ids),
        "models_missing_from_rights_registry": sorted(model_ids - rr_wt_ids),
        "canonical_checkpoints": sum(bool(row["checkpoint_path"]) for row in model_rows),
        "canonical_checkpoint_matches": sum(row["hash_status"] == "MATCH" for row in model_rows),
        "canonical_checkpoints_hash_verified": any(row["checkpoint_path"] for row in model_rows)
        and all(row["hash_status"] == "MATCH" for row in model_rows if row["checkpoint_path"]),
    }

    return {
        "schema_version": "medtwin.v8-asset-inventory.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "read-only PHI-free manifest/payload reconciliation; zero sealed test label exports",
        "summary": summary,
        "datasets": dataset_rows,
        "models": model_rows,
        "derived_datasets": derived_rows,
        "volumetric_caches": cache_dirs,
        "third_party_bundles": third_party_bundles,
        "unregistered_candidates": candidate_rows,
        "upstream_repositories": upstream_rows,
        "anatomy_3d": anatomy_summary,
    }


def write_csv(audit: dict[str, Any], csv_out: Path) -> None:
    csv_out.parent.mkdir(parents=True, exist_ok=True)
    with csv_out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["asset_kind", "asset_id", "physical", "rights", "runtime", "science", "detail"])
        for row in audit["datasets"]:
            writer.writerow(["dataset", row["dataset_id"], row["physical"], row["rights"], row["runtime"], row["science"], f"{row['physical_reason']} | archive={row['archive_reconciliation']}"])
        for row in audit["models"]:
            writer.writerow(["model", row["model_id"], row["physical"], row["rights"], row["runtime"], row["science"], f"registry={row['registry_status']} | ref={row['sha_or_note']}"])
        for row in audit["unregistered_candidates"]:
            writer.writerow(["candidate", row["candidate_id"], "VERIFIED_PRESENT" if row["checkpoint_present"] else "MISSING", "REVIEW_REQUIRED", "NOT_TESTED", "RESEARCH_ONLY", row["state"]])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--verify-hashes", action="store_true", help="Verify SHA-256 of canonical checkpoints on disk.")
    parser.add_argument("--json-out", type=Path, default=ROOT / "artifacts/audits/v8-asset-inventory-2026-11-24.json")
    parser.add_argument("--csv-out", type=Path, default=ROOT / "artifacts/audits/v8-asset-inventory-2026-11-24.csv")
    args = parser.parse_args(argv)
    audit = run_audit(ROOT, verify_hashes=args.verify_hashes)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(audit, indent=2) + "\n", encoding="utf-8")
    write_csv(audit, args.csv_out)
    print(json.dumps(audit["summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
