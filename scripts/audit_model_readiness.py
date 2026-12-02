"""Read-only readiness audit of every registered MedTwin model: integrity, serving gate, real load path, test coverage.

For each entry in model_registry/models.json it records:
* integrity: the checkpoint's SHA-256 against the registry (MISSING_CHECKPOINT / HASH_MISMATCH / VERIFIED_INTACT);
* the serving gate: app.services.model_inference.research_gate (allowed, or its blockers);
* load: the model's own serving loader (model_inference.load_model, tabular_inference._load or survival_inference),
  each of which re-verifies the SHA-256 before deserialising; 2-D image networks also run one forward pass on a synthetic
  zero tensor to check the output shape against the class count. A forward pass proves the network runs, not that it is
  accurate;
* coverage: backend/scripts test files that name the model, with their pass/fail counts in a given JUnit file.

It never writes to the registry, a checkpoint, a dataset or a database. Run it with CUDA hidden and a throwaway
DATABASE_URL (the backend's test mode requires one); nothing is written to that database either.

    python scripts/audit_model_readiness.py --junit <run>/core-python-junit.xml --json-out <file> --md-out <file>
"""
from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import sys
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "model_registry" / "models.json"
# Served by their own libraries (each module's availability() checks dependency and weights without unpickling).
DEDICATED_RUNTIMES = ("app.services.cxr_research", "app.services.ct_organ_research")
TEST_DIRS = (ROOT / "backend" / "tests", ROOT / "scripts" / "tests")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def integrity(root: Path, bundle: dict) -> dict:
    """Pure apart from reading the file: VERIFIED_INTACT, HASH_MISMATCH, MISSING_CHECKPOINT or NO_CHECKPOINT."""
    relative = bundle.get("checkpoint_path")
    if not relative:
        return {"verdict": "NO_CHECKPOINT"}
    path = Path(relative) if Path(relative).is_absolute() else root / relative
    if not path.is_file():
        return {"verdict": "MISSING_CHECKPOINT", "path": relative}
    observed = sha256_file(path)
    return {"verdict": "VERIFIED_INTACT" if observed == bundle.get("checkpoint_sha256") else "HASH_MISMATCH",
            "path": relative, "bytes": path.stat().st_size, "sha256_observed": observed, "sha256_expected": bundle.get("checkpoint_sha256")}


def readiness(integrity_verdict: str, gate_allowed: bool | None, load: dict | None) -> str:
    """One readiness status per model. A hash problem always wins; a blocked gate is reported even if the file loads."""
    if integrity_verdict in ("HASH_MISMATCH", "MISSING_CHECKPOINT"):
        return integrity_verdict
    if integrity_verdict == "NO_CHECKPOINT":
        return "NO_CHECKPOINT"
    if load is None or load.get("outcome") == "NOT_ATTEMPTED":
        return "LOAD_NOT_ATTEMPTED"
    if load["outcome"] != "LOADED":
        return "LOAD_FAILED"
    if load.get("forward") == "FAILED":
        return "FORWARD_FAILED"
    return "INFERENCE_LOADABLE" if gate_allowed else "LOADABLE_BUT_GATED"


def test_coverage(model_ids: list[str], test_files: list[Path], junit: Path | None) -> dict:
    """Test files naming each model id, and those files' pass/fail counts in a JUnit report when given."""
    texts = {path: path.read_text(encoding="utf-8", errors="replace") for path in test_files}
    results: dict[str, dict] = {}
    if junit is not None and junit.is_file():
        for case in ET.parse(junit).iter("testcase"):
            module = (case.get("classname") or "").rsplit(".", 1)[-1]
            entry = results.setdefault(module, {"passed": 0, "failed": 0, "skipped": 0})
            if case.find("failure") is not None or case.find("error") is not None:
                entry["failed"] += 1
            elif case.find("skipped") is not None:
                entry["skipped"] += 1
            else:
                entry["passed"] += 1
    coverage = {}
    for model_id in model_ids:
        files = sorted(path.stem for path, text in texts.items() if model_id in text)
        coverage[model_id] = {"test_files": files, "junit": {name: results[name] for name in files if name in results}}
    return coverage


def synthetic_tabular_values(fields: list[dict]) -> dict:
    """An in-envelope synthetic row: each number at the midpoint of its development range (or its first allowed code),
    each category at its first listed value. Synthetic values only; never patient data."""
    values = {}
    for field in fields:
        if field["type"] == "number":
            values[field["name"]] = field["allowed_values"][0] if field.get("allowed_values") else (field["min"] + field["max"]) / 2
        else:
            values[field["name"]] = field["categories"][0]
    return values


def synthetic_survival_values(fields: list[dict]) -> dict:
    values = {}
    for field in fields:
        if field.get("allowed_values"):
            values[field["name"]] = field["allowed_values"][0]
        else:
            values[field["name"]] = float((field["minimum"] + field["maximum"]) / 2)
    return values


def synthetic_beat() -> list[float]:
    """A 256-sample, 360 Hz synthetic beat with an R peak at index 90 (a Gaussian bump on a small baseline wave)."""
    import math

    return [1.2 * math.exp(-((index - 90) / 4.0) ** 2) + 0.05 * math.sin(index / 20.0) for index in range(256)]


def synthetic_ecg_csv(leads: list[str], sampling_rate_hz: float, samples: int, *, flat_lead: str | None = None) -> bytes:
    """A synthetic multi-lead ECG-like CSV in millivolts (a 72 bpm spike train on a slow baseline wave, a different phase per
    lead) with a time column in seconds. Synthetic; never patient data."""
    import math

    rows = ["time_s," + ",".join(leads)]
    for index in range(samples):
        t = index / sampling_rate_hz
        beat_phase = (t * 1.2) % 1.0
        values = []
        for number, lead in enumerate(leads):
            if lead == flat_lead:
                values.append("0.000000")
                continue
            spike = math.exp(-((beat_phase - 0.3) / 0.02) ** 2)
            values.append(f"{(0.8 + 0.05 * number) * spike + 0.1 * math.sin(2 * math.pi * 0.3 * t + number):.6f}")
        rows.append(f"{t:.6f}," + ",".join(values))
    return ("\n".join(rows) + "\n").encode("utf-8")


def synthetic_volume_nifti(path: Path, shape: tuple[int, int, int], spacing: tuple[float, float, float], *, channels: int = 1,
                           axcodes: str = "RAS", filled_fraction: float = 0.3, background: float = 0.0) -> Path:
    """A synthetic NIfTI: a smooth ellipsoid occupying about filled_fraction of the voxels on a constant background, one
    volume per channel stacked on the fourth axis. The affine's signs give the requested axis codes (for example LAS).
    Synthetic; never patient data."""
    import nibabel as nib
    import numpy as np

    signs = {"R": 1.0, "L": -1.0, "A": 1.0, "P": -1.0, "S": 1.0, "I": -1.0}
    affine = np.diag([signs[axcodes[0]] * spacing[0], signs[axcodes[1]] * spacing[1], signs[axcodes[2]] * spacing[2], 1.0])
    grids = np.meshgrid(*[np.linspace(-1.0, 1.0, size) for size in shape], indexing="ij")
    radius = (filled_fraction * 6 / np.pi) ** (1 / 3)  # a radius-r ball fills (pi/6) r^3 of the [-1, 1] cube
    distance = np.sqrt(sum(grid ** 2 for grid in grids)) / radius
    volumes = []
    for channel in range(channels):
        inside = 100.0 + 40.0 * np.cos(3 * grids[0] + channel) * np.sin(2 * grids[1]) + 20.0 * grids[2]
        volumes.append(np.where(distance <= 1.0, inside, background).astype(np.float32))
    data = volumes[0] if channels == 1 else np.stack(volumes, axis=-1)
    image = nib.Nifti1Image(data, affine)
    image.header.set_xyzt_units(xyz="mm")
    nib.save(image, str(path))
    return path


def synthetic_echo_avi(path: Path, *, size: int = 112, fps: float = 50.0, frames: int = 80, coloured: bool = False) -> Path:
    """A synthetic greyscale (or coloured) MJPG video: a pulsating ellipse on a dark background. Synthetic; never patient data."""
    import cv2
    import numpy as np

    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (size, size))
    try:
        for index in range(frames):
            frame = np.zeros((size, size, 3), dtype=np.uint8)
            axes = (int(size * (0.25 + 0.05 * np.sin(index / 5))), int(size * 0.35))
            colour = (40, 80, 230) if coloured else (180, 180, 180)
            cv2.ellipse(frame, (size // 2, size // 2), axes, 0, 0, 360, colour, -1)
            writer.write(frame)
    finally:
        writer.release()
    return path


def synthetic_image_png(path: Path, *, width: int = 128, height: int = 128, uniform: bool = False,
                        achromatic: bool = False) -> Path:
    """A synthetic RGB PNG for 2-D serving contract checks: geometric colour gradient by default, or uniform/achromatic
    variants to verify skin input-quality refusals. Synthetic; never patient data."""
    import numpy as np
    from PIL import Image

    if uniform:
        array = np.full((height, width, 3), 128, dtype=np.uint8)
    elif achromatic:
        ramp = np.linspace(0, 255, width, dtype=np.uint8)
        array = np.repeat(np.tile(ramp[None, :], (height, 1))[:, :, None], 3, axis=2)
    else:
        yy, xx = np.mgrid[0:height, 0:width]
        array = np.stack([(xx * 2) % 256, (yy * 2) % 256, (xx + yy) % 256], axis=-1).astype(np.uint8)
    Image.fromarray(array, mode="RGB").save(path, format="PNG")
    return path


def synthetic_skin_clinical_features(contract: dict) -> dict:
    """An in-contract synthetic clinical-metadata dict read from the model's registered encoder contract."""
    categories = contract.get("categories") or {}
    return {
        "age": float(contract["age_median"]),
        "region": categories["region"][0],
        "gender": categories["gender"][0],
    }


def validate_image_2d_output(model: dict, output: dict, size: tuple[int, int]) -> bool:
    """Check task-specific invariants of model_inference.run_model() output (software contract, never accuracy)."""
    import math

    classes = list(model.get("supported_classes") or [])
    task = model.get("task")
    if output.get("exif_orientation_applied") != 1:
        return False
    if task == "image_classification":
        rows = output.get("classes") or []
        probs = [item["probability"] for item in rows]
        names = [item["class"] for item in rows]
        meta_ok = (not model.get("requires_clinical_features")) or isinstance(output.get("clinical_metadata"), dict)
        return (output.get("type") == "classification" and len(rows) == len(classes) and set(names) == set(classes)
                and all(isinstance(p, (int, float)) and math.isfinite(p) and 0.0 <= p <= 1.0 for p in probs)
                and abs(sum(probs) - 1.0) < 1e-4 and output.get("top_class") == rows[0]["class"]
                and output.get("top_probability") == rows[0]["probability"] and meta_ok)
    if task == "multilabel_image_classification":
        labels = output.get("labels") or []
        names = [item["label"] for item in labels]
        probs = [item["probability"] for item in labels]
        thresholds = [item["threshold"] for item in labels]
        expected_pos = [item["label"] for item in labels if item["at_or_above_threshold"]]
        return (output.get("type") == "multilabel_classification" and names == classes
                and all(isinstance(p, (int, float)) and math.isfinite(p) and 0.0 <= p <= 1.0 for p in probs)
                and all(isinstance(t, (int, float)) and math.isfinite(t) and 0.0 <= t <= 1.0 for t in thresholds)
                and output.get("positive_labels") == expected_pos)
    if task == "object_detection":
        width, height = size
        threshold = output.get("display_score_threshold")
        boxes = output.get("boxes")
        if (output.get("type") != "detection" or not classes or output.get("class") != classes[0]
                or output.get("image_size") != [width, height] or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold) or not isinstance(boxes, list)):
            return False
        for box in boxes:
            coords, score = box.get("bbox_xyxy"), box.get("score")
            if (not isinstance(coords, list) or len(coords) != 4
                    or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in coords)
                    or not (0.0 <= coords[0] < coords[2] <= width and 0.0 <= coords[1] < coords[3] <= height)
                    or not isinstance(score, (int, float)) or not math.isfinite(score) or not 0.0 <= score <= 1.0
                    or box.get("above_display_threshold") != (score >= threshold)):
                return False
        return True
    if task == "semantic_segmentation":
        from pycocotools import mask as coco_mask

        width, height = size
        segments = output.get("segments")
        if (output.get("type") != "segmentation" or output.get("image_size") != [width, height]
                or output.get("foreground_classes") != classes or not str(output.get("foreground_label") or "").strip()
                or not isinstance(segments, list)):
            return False
        area_total = 0
        for item in segments:
            idx = item.get("class_index")
            rle = item.get("rle") or {}
            if not isinstance(idx, int) or not 1 <= idx <= len(classes) or item.get("segment") != classes[idx - 1]:
                return False
            decoded = coco_mask.decode({"size": rle["size"], "counts": rle["counts"].encode("ascii")})
            if decoded.shape != (height, width) or int(decoded.sum()) != item.get("area_px") or item["area_px"] <= 0:
                return False
            area_total += int(item["area_px"])
        return area_total == output.get("foreground_area_px") and area_total <= width * height
    return False


def refused_with(call, code: str) -> bool:
    try:
        call()
    except Exception as exc:  # noqa: BLE001 - the refusal's text is what is checked
        return code in str(exc)
    return False


def contract_check(model: dict) -> dict:
    """Real inference contracts with synthetic in-envelope inputs, plus refusals for out-of-contract inputs.

    Returns input_compatibility / output_validity as PASS, FAIL, GATED_BY_EVIDENCE (the model's own scientific gate
    blocks new-value prediction) or NOT_RUN (no synthetic contract check for this input type yet)."""
    import math

    route = model.get("inference_input", "image_2d")
    model_id = model["model_id"]
    try:
        if route == "tabular_classification":
            from app.services import tabular_inference

            spec = tabular_inference.contract(model_id)
            if not spec["runnable"]:
                return {"input_compatibility": "GATED_BY_EVIDENCE", "output_validity": "GATED_BY_EVIDENCE", "detail": "run_scope is not RESEARCH"}
            values = synthetic_tabular_values(spec["fields"])
            output = tabular_inference.predict(model_id, values)
            valid = 0.0 <= output["probability"] <= 1.0 and math.isfinite(output["probability"]) and output["output_status"].startswith("RESEARCH_ONLY")
            numeric = next((field for field in spec["fields"] if field["type"] == "number" and not field.get("allowed_values")), None)
            refusals = [refused_with(lambda: tabular_inference.predict(model_id, {**values, "not_a_field": 1}), "UNKNOWN_FIELD")]
            if numeric is not None:
                far = numeric["max"] + (numeric["max"] - numeric["min"]) + 1
                refusals.append(refused_with(lambda: tabular_inference.predict(model_id, {**values, numeric["name"]: far}), "OUT_OF_DEVELOPMENT_RANGE"))
            return {"input_compatibility": "PASS" if all(refusals) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
                    "detail": f"probability {output['probability']:.4f}; {len(refusals)} out-of-contract inputs refused: {all(refusals)}"}
        if route == "tabular_survival":
            from app.services import survival_inference

            spec = survival_inference.contract(model_id)
            if not spec["runnable"]:
                return {"input_compatibility": "GATED_BY_EVIDENCE", "output_validity": "GATED_BY_EVIDENCE", "detail": ", ".join(spec["blockers"])}
            values = synthetic_survival_values(spec["fields"])
            output = survival_inference.predict(model_id, values, population_confirmed=True)
            survival = [estimate["survival_probability"] for estimate in output["estimates"]]
            valid = bool(survival) and all(0.0 <= value <= 1.0 for value in survival) and all(a >= b for a, b in zip(survival, survival[1:]))
            refusals = [refused_with(lambda: survival_inference.predict(model_id, values, population_confirmed=False), "SOURCE_POPULATION_CONFIRMATION_REQUIRED")]
            ranged = next((field for field in spec["fields"] if not field.get("allowed_values")), None)
            if ranged is not None:
                refusals.append(refused_with(lambda: survival_inference.predict(model_id, {**values, ranged["name"]: float(ranged["maximum"]) * 10 + 10},
                                                                                population_confirmed=True), "OUT_OF_DEVELOPMENT_RANGE"))
            return {"input_compatibility": "PASS" if all(refusals) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
                    "detail": f"{len(survival)} horizons, survival non-increasing: {valid}; refusals {all(refusals)}"}
        if route == "ecg_beat_annotated":
            from app.services import ecg_beat_inference

            spec = ecg_beat_inference.contract(model_id)
            if not spec["runnable"]:
                return {"input_compatibility": "GATED_BY_EVIDENCE", "output_validity": "GATED_BY_EVIDENCE", "detail": ", ".join(spec["blockers"])}
            beat = synthetic_beat()
            output = ecg_beat_inference.predict(model_id, beat, 0.8, 0.8, 0.8, True)
            probabilities = [item["probability"] for item in output["classes"]]
            valid = len(probabilities) == 4 and abs(sum(probabilities) - 1.0) < 1e-4 and all(0 <= p <= 1 for p in probabilities)
            refusals = [refused_with(lambda: ecg_beat_inference.predict(model_id, [0.0] * 256, 0.8, 0.8, 0.8, True), "FLAT_BEAT_WINDOW_REFUSED"),
                        refused_with(lambda: ecg_beat_inference.predict(model_id, beat, 0.8, 0.8, 0.8, True, lead="V1"), "EXACT_MLII_360HZ_REQUIRED"),
                        refused_with(lambda: ecg_beat_inference.predict(model_id, beat, 0.8, 0.8, 0.8, False), "REVIEWED_REFERENCE_BEAT_ANNOTATIONS_REQUIRED")]
            return {"input_compatibility": "PASS" if all(refusals) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
                    "detail": f"4 probabilities summing to 1: {valid}; refusals {all(refusals)}"}
        if route == "ecg_12lead":
            from app.services import ecg_inference, model_inference

            contract = ecg_inference.CONTRACTS.get(model["artifact_bundle"].get("preprocessing_version"))
            if contract is None:
                return {"input_compatibility": "FAIL", "output_validity": "FAIL", "detail": "no input contract registered for this preprocessing version"}
            leads, rate, samples = list(contract["leads"]), float(contract["sampling_rate_hz"]), int(contract["samples"])

            def prepare(content: bytes):
                return ecg_inference.check_record(ecg_inference.read_csv(content, "mV"), contract)

            record = prepare(synthetic_ecg_csv(leads, rate, samples))
            prepared = (model_inference.FusedEcgInput(record, {"vector": ecg_inference.demographic_vector(60.0, "F"), "source": "SYNTHETIC_AUDIT_INPUT"})
                        if model.get("demographic_inputs") else record)
            try:
                output = model_inference.run_prepared(model, prepared)
            finally:
                model_inference._resident_networks.clear()
                model_inference._load.cache_clear()
            probabilities = [item["probability"] for item in output["classes"]]
            valid = bool(probabilities) and all(0.0 <= p <= 1.0 and math.isfinite(p) for p in probabilities)
            refusals = [refused_with(lambda: prepare(synthetic_ecg_csv(leads, rate * 2.5, int(samples * 2.5))), "SAMPLING_RATE_OUT_OF_SCOPE"),
                        refused_with(lambda: prepare(synthetic_ecg_csv(leads[:-1], rate, samples)), "LEAD_SET_OUT_OF_SCOPE"),
                        refused_with(lambda: prepare(synthetic_ecg_csv(leads, rate, samples, flat_lead=leads[0])), "SIGNAL_QUALITY_FLATLINE")]
            return {"input_compatibility": "PASS" if all(refusals) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
                    "detail": f"{len(probabilities)} class probabilities in [0, 1]: {valid}; refusals {all(refusals)}"}
        if route == "image_2d":
            import psutil

            available = psutil.virtual_memory().available / 2**30
            if available < IMAGE_2D_MIN_AVAILABLE_GIB:
                return {"input_compatibility": "NOT_RUN", "output_validity": "NOT_RUN",
                        "detail": f"DEFER_LOW_RAM: {available:.1f} GiB available, {IMAGE_2D_MIN_AVAILABLE_GIB:g} GiB required"}
            return image_2d_contract_check(model)
        if route in ("volume_nifti", "echo_video"):
            import psutil

            available = psutil.virtual_memory().available / 2**30
            if available < VOLUME_MIN_AVAILABLE_GIB:
                return {"input_compatibility": "NOT_RUN", "output_validity": "NOT_RUN",
                        "detail": f"DEFER_LOW_RAM: {available:.1f} GiB available, {VOLUME_MIN_AVAILABLE_GIB:g} GiB required"}
            return volume_contract_check(model) if route == "volume_nifti" else echo_contract_check(model)
    except Exception as exc:  # noqa: BLE001 - recorded; the audit continues
        return {"input_compatibility": "FAIL", "output_validity": "FAIL", "detail": f"{type(exc).__name__}: {str(exc)[:200]}"}
    return {"input_compatibility": "NOT_RUN", "output_validity": "NOT_RUN", "detail": f"no synthetic contract check for {route} yet"}


IMAGE_2D_MIN_AVAILABLE_GIB = 2.0
VOLUME_MIN_AVAILABLE_GIB = 3.0


def image_2d_contract_check(model: dict) -> dict:
    """Real 2-D serving contract check with synthetic rasters in a temp folder: verifies OOD reference binding and
    refusal on synthetic input, check_input modality/suffix/association/metadata refusals, corrupt-raster refusal,
    optional skin input-quality gates, and real run_model() output schema + summary_label invariants."""
    import tempfile
    from types import SimpleNamespace

    from app.models.entities import ModalityType
    from app.services import model_inference, upload_store

    supported = list(model.get("supported_modalities") or [])
    valid_modality = supported[0]
    wrong_modality = next(m for m in model_inference.MODALITY_LABELS if m not in supported)
    options = None
    if model.get("requires_clinical_features"):
        options = {"clinical_features": synthetic_skin_clinical_features(model.get("clinical_metadata_contract") or {})}
    with tempfile.TemporaryDirectory(prefix="medtwin-audit-image2d-") as folder:
        folder = Path(folder)
        valid_png = synthetic_image_png(folder / "valid.png")
        corrupt_png = folder / "corrupt.png"
        corrupt_png.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10")
        text_file = folder / "note.txt"
        text_file.write_text("synthetic non-image fixture", encoding="utf-8")

        def fake_upload(path: Path, modality=ModalityType.IMAGE, *, associated: bool = True):
            return SimpleNamespace(id=1, case_id=1, stored_filename=path.name, file_path=str(path),
                                   modality=modality, is_associated=associated, withdrawn_at=None)

        prev_available = upload_store.available
        upload_store.available = lambda p: Path(p).is_file()
        try:
            model_inference.ood_reference(model)
            refusals = {
                "ood_synthetic": refused_with(lambda: model_inference.check_distribution(model, valid_png), "MODEL_INPUT_OUT_OF_DISTRIBUTION"),
                "corrupt_raster": refused_with(lambda: model_inference.check_document_photograph(corrupt_png), "MODEL_INPUT_INCOMPATIBLE"),
                "wrong_modality": refused_with(lambda: model_inference.check_input(model, fake_upload(valid_png), wrong_modality, options), "trained only on"),
                "non_image_upload": refused_with(lambda: model_inference.check_input(model, fake_upload(text_file, ModalityType.REPORT), valid_modality, options), "image uploads only"),
                "unassociated": refused_with(lambda: model_inference.check_input(model, fake_upload(valid_png, associated=False), valid_modality, options), "Unassociated uploads"),
            }
            if model.get("requires_clinical_features"):
                refusals["missing_clinical_features"] = refused_with(
                    lambda: model_inference.check_input(model, fake_upload(valid_png), valid_modality, None), "required")
                age_low, age_high = (model.get("clinical_metadata_contract") or {}).get("age_range", [6.0, 94.0])
                outside_train_age = min(120.0, float(age_high) + 5.0) if float(age_high) < 120.0 else max(0.0, float(age_low) - 1.0)
                bad_train_opts = {"clinical_features": {**options["clinical_features"], "age": outside_train_age}}
                refusals["out_of_training_age_range"] = refused_with(
                    lambda: model_inference.check_input(model, fake_upload(valid_png), valid_modality, bad_train_opts), "training age range")
                bad_phys_opts = {"clinical_features": {**options["clinical_features"], "age": 999.0}}
                refusals["out_of_physical_age_range"] = refused_with(
                    lambda: model_inference.check_input(model, fake_upload(valid_png), valid_modality, bad_phys_opts), "between 0 and 120")
            if model.get("input_quality"):
                blank_png = synthetic_image_png(folder / "blank.png", uniform=True)
                grey_png = synthetic_image_png(folder / "grey.png", achromatic=True)
                tiny_png = synthetic_image_png(folder / "tiny.png", width=32, height=32)
                refusals["blank_contrast"] = refused_with(lambda: model_inference.check_distribution(model, blank_png), "IMAGE_QUALITY_INSUFFICIENT_CONTRAST")
                refusals["achromatic"] = refused_with(lambda: model_inference.check_distribution(model, grey_png), "IMAGE_QUALITY_ACHROMATIC_INPUT")
                refusals["tiny_dimension"] = refused_with(lambda: model_inference.check_distribution(model, tiny_png), "IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS")
            # Positive contract: valid check_input + document check + run_model + output schema + summary_label.
            model_inference.check_input(model, fake_upload(valid_png), valid_modality, options)
            doc_check = model_inference.check_document_photograph(valid_png)
            output = model_inference.run_model(model, valid_png, options)
            label = model_inference.summary_label(output)
            valid = (doc_check.get("status") in ("PASSED", "NOT_CHECKED_OCR_UNAVAILABLE")
                     and validate_image_2d_output(model, output, (128, 128))
                     and isinstance(label, str) and 0 < len(label) <= 128)
        finally:
            upload_store.available = prev_available
            model_inference._resident_networks.clear()
            model_inference._load.cache_clear()
    return {"input_compatibility": "PASS" if all(refusals.values()) else "FAIL",
            "output_validity": "PASS" if valid else "FAIL",
            "detail": f"synthetic 128x128 PNG ({output['type'] if valid else 'invalid'}): {sum(refusals.values())}/{len(refusals)} refusals correct; valid={valid}"}


def _volume_plan(envelope: dict) -> dict:
    """In-envelope synthetic geometry for a volume model, read from its own envelope: the smallest development matrix
    (the lower bound of each axis), mid-range spacing, the first development orientation and a filled fraction inside the
    development non-zero range."""
    matrix = envelope.get("matrix") or {}
    shape = tuple(int(matrix.get(axis, {}).get("min", 32)) for axis in "ijk")
    middle = lambda bounds: (bounds["min"] + bounds["max"]) / 2  # noqa: E731
    in_plane, slice_ = middle(envelope["in_plane_spacing_mm"]), middle(envelope["slice_spacing_mm"])
    if envelope.get("slice_axis_last", True) and slice_ <= in_plane:
        slice_ = in_plane * 1.5
    occupancy = envelope.get("nonzero_fraction")
    background = 0.0
    if occupancy is None:
        filled = 0.3
    elif occupancy["min"] > 0.9:
        filled, background = 0.5, 10.0  # development volumes are non-zero almost everywhere: a non-zero background
    else:
        filled = (occupancy["min"] + min(occupancy["max"], 0.5)) / 2
    return {"shape": shape, "spacing": (in_plane, in_plane, slice_), "channels": len(envelope.get("channels") or [None]),
            "axcodes": (envelope.get("orientations") or ["RAS"])[0], "filled": filled, "background": background}


def volume_contract_check(model: dict) -> dict:
    import tempfile

    import numpy as np
    from app.services import model_inference, volume_inference

    envelope = model_inference._input_envelope(model)
    plan = _volume_plan(envelope)
    with tempfile.TemporaryDirectory(prefix="medtwin-audit-volume-") as folder:
        folder = Path(folder)

        def write(name, **changes):
            settings = {**plan, **changes}
            return synthetic_volume_nifti(folder / f"{name}.nii.gz", settings["shape"], settings["spacing"], channels=settings["channels"],
                                          axcodes=settings["axcodes"], filled_fraction=settings["filled"], background=settings["background"])

        prepared = volume_inference.read_volume(write("valid"), envelope)
        try:
            output = model_inference.run_prepared(model, prepared)
        finally:
            model_inference._resident_networks.clear()
            model_inference._load.cache_clear()
        labels = {int(item["class_index"]) for item in output["structures"]}
        voxels = sum(item["voxels"] for item in output["structures"])
        valid = (output.get("type") == "volume_segmentation" and tuple(output["volume_shape_ijk"]) == prepared.spatial_shape
                 and len(output["slices"]) == prepared.spatial_shape[2] and voxels <= int(np.prod(prepared.spatial_shape)) and 0 not in labels)
        wide = (plan["spacing"][0] * 3, plan["spacing"][1] * 3, plan["spacing"][2])
        flat_shape = (plan["shape"][0], plan["shape"][1], 1)
        if plan["channels"] > 1:
            channel_case = ("CHANNEL_COUNT_MISMATCH", {"channels": 1})
        elif envelope.get("channels"):
            channel_case = ("CHANNEL_COUNT_MISMATCH", {"channels": 2})
        else:
            channel_case = ("FOUR_D_VOLUME", {"channels": 3})
        refusals = {
            "spacing": refused_with(lambda: volume_inference.read_volume(write("wide", spacing=wide), envelope), "IN_PLANE_SPACING_OUTSIDE_DEVELOPMENT_RANGE"),
            "channels": refused_with(lambda: volume_inference.read_volume(write("channels", **channel_case[1]), envelope), channel_case[0]),
            "shape": refused_with(lambda: volume_inference.read_volume(write("flat", shape=flat_shape), envelope), "NOT_A_3D_VOLUME"),
        }
    return {"input_compatibility": "PASS" if all(refusals.values()) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
            "detail": f"synthetic {list(prepared.spatial_shape)} x{plan['channels']} {plan['axcodes']}: {len(output['structures'])} structures, "
                      f"mask grid matches input: {valid}; refusals {refusals}"}


def echo_contract_check(model: dict) -> dict:
    import math
    import tempfile

    from app.services import echo_inference, model_inference

    envelope = model["artifact_bundle"].get("input_envelope") or {}
    low, high = envelope.get("fps_range", [38.0, 64.0])
    fps, frames = (low + high) / 2, max(int(envelope.get("min_frames", 63)) + 17, echo_inference.needed_frames() + 17)
    with tempfile.TemporaryDirectory(prefix="medtwin-audit-echo-") as folder:
        folder = Path(folder)

        def prepare(name, **changes):
            settings = {"fps": fps, "frames": frames, **changes}
            video = echo_inference.read_video(synthetic_echo_avi(folder / f"{name}.avi", **settings))
            echo_inference.check_video(video, envelope)
            return video

        video = prepare("valid")
        try:
            output = model_inference.run_prepared(model, video)
        finally:
            model_inference._resident_networks.clear()
            model_inference._load.cache_clear()
        ef = output.get("ef_percent")
        valid = output.get("type") == "regression" and isinstance(ef, (int, float)) and math.isfinite(ef) and -50.0 <= ef <= 150.0
        refusals = {
            "size": refused_with(lambda: prepare("size", size=128), "pixels; the model was developed"),
            "frames": refused_with(lambda: prepare("short", frames=max(2, echo_inference.needed_frames() - 20)), "are needed for one"),
            "rate": refused_with(lambda: prepare("rate", fps=max(1.0, low / 2)), "frames per second is outside"),
            "colour": refused_with(lambda: prepare("colour", coloured=True), "pixels are coloured"),
        }
    return {"input_compatibility": "PASS" if all(refusals.values()) else "FAIL", "output_validity": "PASS" if valid else "FAIL",
            "detail": f"synthetic {frames} frames at {fps:g} fps: EF output {ef}; refusals {refusals}"}


def scientific_status(ledger_path: Path) -> dict[str, list[str]]:
    """Ledger statuses per model id (a model can have several held-out records). Missing means no scored record."""
    if not ledger_path.is_file():
        return {}
    statuses: dict[str, list[str]] = {}
    for record in json.loads(ledger_path.read_text(encoding="utf-8"))["records"]:
        statuses.setdefault(record["model_id"], []).append(record["status"])
    return statuses


def _forward_check(network, payload, kind: str) -> dict:
    import torch

    with torch.no_grad():
        if kind in ("image_classifier", "image_multilabel_classifier"):
            size = int(payload["image_size"])
            output = network(torch.zeros(1, 3, size, size))
            expected = len(payload["classes"])
            return {"forward": "OK" if output.shape[-1] == expected else "FAILED", "output_shape": list(output.shape), "expected_outputs": expected}
        if kind == "semantic_segmenter":
            size = payload.get("input_size")
            channels = (payload.get("arch_params") or {}).get("in_channels", 3)
            if not isinstance(size, int):
                return {"forward": "NOT_RUN", "reason": "input size not a single integer"}
            output = network(torch.zeros(1, channels, size, size))
            expected = (payload.get("arch_params") or {}).get("out_channels")
            ok = expected is None or output.shape[1] == expected
            return {"forward": "OK" if ok else "FAILED", "output_shape": list(output.shape), "expected_outputs": expected}
        if kind == "object_detector":
            output = network([torch.zeros(3, 256, 256)])
            ok = isinstance(output, list) and {"boxes", "scores", "labels"} <= set(output[0])
            return {"forward": "OK" if ok else "FAILED", "output_keys": sorted(output[0]) if output else []}
    return {"forward": "NOT_RUN", "reason": f"no synthetic input contract for {kind}; covered by the backend tests listed"}


def _load(model: dict) -> dict:
    """The model's own serving loader. Every one re-verifies the registered SHA-256 before deserialising."""
    import psutil

    route = model.get("inference_input", "image_2d")
    started, process = time.perf_counter(), psutil.Process()
    try:
        if model.get("adapter") in DEDICATED_RUNTIMES:
            # Third-party checkpoints are full pickles served by their own libraries; they are never unpickled here.
            import importlib

            status = importlib.import_module(model["adapter"]).availability()
            result = ({"outcome": "LOADED", "kind": f"dedicated_runtime:{status.get('status')}", "forward": "NOT_RUN",
                       "reason": "served by its own library; availability() checked dependency and weights"}
                      if status.get("available") else {"outcome": "LOAD_FAILED", "error": f"{status.get('status')}: {status.get('reason')}"})
        elif route == "tabular_classification":
            from app.services import tabular_inference

            checkpoint = tabular_inference._load(model)
            missing = [key for key in ("pipeline", "platt", "features") if key not in checkpoint]
            tabular_inference._checkpoint.cache_clear()
            result = {"outcome": "LOADED" if not missing else "LOAD_FAILED", "kind": "tabular", "missing_keys": missing,
                      "forward": "NOT_RUN", "reason": "scored by backend tabular tests"}
        elif route == "tabular_survival":
            from app.services import survival_inference

            contract = survival_inference.contract(model["model_id"])  # verifies the input envelope's SHA-256
            path = Path(model["artifact_bundle"]["checkpoint_path"])
            raw = (path if path.is_absolute() else ROOT / path).read_bytes()
            if hashlib.sha256(raw).hexdigest() != model["artifact_bundle"]["checkpoint_sha256"]:
                return {"outcome": "LOAD_FAILED", "error": "SURVIVAL_CHECKPOINT_HASH_MISMATCH"}
            payload = survival_inference._decode(model["artifact_bundle"]["checkpoint_sha256"], raw)
            survival_inference._decode.cache_clear()
            result = {"outcome": "LOADED", "kind": "survival", "payload_keys": sorted(payload)[:8], "contract_fields": len(contract.get("fields", [])),
                      "forward": "NOT_RUN", "reason": "scored by backend survival tests"}
        else:
            from app.services import model_inference

            network, payload, device = model_inference.load_model(model)
            parameters = sum(parameter.numel() for parameter in network.parameters())
            result: dict[str, Any] = {"outcome": "LOADED", "kind": payload.get("kind"), "arch": payload.get("arch"), "device": str(device), "parameters": parameters}
            result.update(_forward_check(network, payload, payload.get("kind")))
            del network, payload
            model_inference._resident_networks.clear()
            model_inference._load.cache_clear()
    except Exception as exc:  # noqa: BLE001 - recorded per model; the audit continues
        result = {"outcome": "LOAD_FAILED", "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    gc.collect()
    result["seconds"] = round(time.perf_counter() - started, 2)
    result["rss_mib_after"] = round(process.memory_info().rss / 2**20)
    return result


def run(junit: Path | None, min_available_gib: float) -> dict:
    import psutil

    if os.environ.get("CUDA_VISIBLE_DEVICES") != "-1":
        raise SystemExit("REFUSED: set CUDA_VISIBLE_DEVICES=-1; this audit must not compete with GPU training")
    available = psutil.virtual_memory().available / 2**30
    if available < min_available_gib:
        raise SystemExit(f"DEFER_LOW_RAM: {available:.1f} GiB available, {min_available_gib:g} GiB required")
    # Both served environments import ml_training: Docker sets PYTHONPATH=/app/project, and scripts/dev.ps1 runs uvicorn
    # with `python -m` from the repository root. The audit mirrors that, or loaders that import ml_training fail here only.
    sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
    from app.services import model_inference

    models = json.loads(REGISTRY.read_text(encoding="utf-8"))["models"]
    test_files = [path for directory in TEST_DIRS for path in directory.glob("test_*.py")]
    coverage = test_coverage([model["model_id"] for model in models], test_files, junit)
    science = scientific_status(ROOT / "docs" / "research" / "MODEL_EVALUATION_LEDGER.json")
    rows = []
    for model in models:
        bundle = model.get("artifact_bundle") or {}
        check = integrity(ROOT, bundle)
        gate = model_inference.research_gate(model) if check["verdict"] != "NO_CHECKPOINT" else None
        load = _load(model) if check["verdict"] == "VERIFIED_INTACT" else None
        state = readiness(check["verdict"], gate["allowed"] if gate else None, load)
        if state != "INFERENCE_LOADABLE":
            contract = {"input_compatibility": "NOT_APPLICABLE", "output_validity": "NOT_APPLICABLE", "detail": state}
        else:
            contract = contract_check(model)
        rows.append({"model_id": model["model_id"], "registry_status": model.get("status"), "inference_input": model.get("inference_input", "image_2d"),
                     "integrity": check, "gate": gate, "load": load, "contract": contract, "coverage": coverage[model["model_id"]],
                     "scientific_validation": science.get(model["model_id"], ["NO_SCORED_RECORD"]), "readiness": state})
    counts: dict[str, int] = {}
    for row in rows:
        counts[row["readiness"]] = counts.get(row["readiness"], 0) + 1
    contract_counts: dict[str, int] = {}
    for row in rows:
        if row["readiness"] == "INFERENCE_LOADABLE":
            key = f"{row['contract']['input_compatibility']}/{row['contract']['output_validity']}"
            contract_counts[key] = contract_counts.get(key, 0) + 1
    return {"schema": "medtwin.model-readiness-audit.v1", "observed_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "registry_sha256": sha256_file(REGISTRY), "junit": str(junit) if junit else None, "available_gib_at_start": round(available, 1),
            "counts": counts, "contract_counts": contract_counts, "models": rows}


def markdown(report: dict) -> str:
    lines = ["# Model readiness audit (generated)", "",
             f"Generated by `scripts/audit_model_readiness.py` at {report['observed_utc']}; registry SHA-256 `{report['registry_sha256'][:16]}…`.",
             "Read-only: nothing in the registry, checkpoints, datasets or databases was written. CUDA was hidden; every load ran on CPU.",
             "", "**Readiness counts:** " + ", ".join(f"{count} {status}" for status, count in sorted(report["counts"].items())), "",
             "**Contract checks on loadable models (input/output):** " + ", ".join(f"{count} {key}" for key, count in sorted(report.get("contract_counts", {}).items())), "",
             "Six separate dimensions per model: checkpoint integrity, loading (serving loader), input compatibility and output validity "
             "(synthetic inputs through each model's real serving contract, including OOD/quality/modality/corrupt-file refusals and "
             "output-schema checks for all 2-D image networks; `GATED_BY_EVIDENCE` when the model's own scientific gate blocks "
             "new-value prediction), inference readiness, and scientific validation from `docs/research/MODEL_EVALUATION_LEDGER.json` "
             "(none meets 0.98).", "",
             "`INFERENCE_LOADABLE` with `PASS/PASS` proves the serving software contract executes and refuses out-of-contract inputs. "
             "It says nothing about clinical validity or medical accuracy: see `docs/research/MODEL_EVALUATION_LEDGER.md`.", "",
             "| Model | Registry status | Input | Integrity | Gate | Load (kind, s) | Input compat. | Output validity | Scientific | Tests naming it (last run pass/fail) | Readiness |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for row in report["models"]:
        gate = "—" if row["gate"] is None else ("allowed" if row["gate"]["allowed"] else "blocked: " + ", ".join(row["gate"]["blockers"]))
        load = row["load"] or {}
        load_text = "—" if not load else (f"{load.get('kind')}, {load.get('seconds')} s" if load.get("outcome") == "LOADED" else load.get("error", load.get("outcome")))
        junit = row["coverage"]["junit"]
        tests = ", ".join(f"`{name}` ({result['passed']}/{result['failed']})" for name, result in junit.items()) or \
            (", ".join(f"`{name}`" for name in row["coverage"]["test_files"]) or "none")
        contract = row.get("contract") or {}
        lines.append(f"| `{row['model_id']}` | {row['registry_status']} | {row['inference_input']} | {row['integrity']['verdict']} | {gate} | "
                     f"{load_text} | {contract.get('input_compatibility', '—')} | {contract.get('output_validity', '—')} | "
                     f"{', '.join(row.get('scientific_validation', []))} | {tests} | **{row['readiness']}** |")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--junit", type=Path)
    parser.add_argument("--json-out", type=Path, required=True)
    parser.add_argument("--md-out", type=Path)
    parser.add_argument("--min-available-gib", type=float, default=3.0)
    args = parser.parse_args(argv)
    report = run(args.junit, args.min_available_gib)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    if args.md_out:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        args.md_out.write_text(markdown(report), encoding="utf-8")
    print(json.dumps(report["counts"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
