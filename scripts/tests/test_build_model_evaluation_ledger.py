"""scripts/build_model_evaluation_ledger.py copies recorded numbers, keeps real zeros and ties, and never upgrades a record."""
import hashlib
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import build_model_evaluation_ledger as ledger  # noqa: E402

REAL_RECORDS = Path(__file__).resolve().parents[2] / "docs" / "validation" / "models"


def build(tmp_path, monkeypatch, records: dict | None = None) -> tuple[dict, str, dict]:
    if records is not None:
        source = tmp_path / "records"
        source.mkdir()
        for name, record in records.items():
            (source / name).write_text(json.dumps(record), encoding="utf-8")
        monkeypatch.setattr(ledger, "RECORDS", source)
    summary = ledger.build(tmp_path / "LEDGER.md", tmp_path / "LEDGER.json")
    return summary, (tmp_path / "LEDGER.md").read_text(encoding="utf-8"), json.loads((tmp_path / "LEDGER.json").read_text(encoding="utf-8"))


def by_file(data: dict) -> dict:
    return {row["file"]: row for row in data["records"]}


def test_one_metric_below_the_target_means_target_not_met(tmp_path, monkeypatch):
    summary, text, _ = build(tmp_path, monkeypatch, {
        "strong.json": {"model_id": "strong", "metrics": {"accuracy": 0.99, "macro_f1": 0.985, "auroc": 0.999}},
        "weak.json": {"model_id": "weak", "test_n": 40, "metrics": {"accuracy": 0.995, "sensitivity": 0.41,
                                                                    "accuracy_95ci": {"low": 0.99, "high": 0.998}}},
    })
    assert summary["TARGET_MET_0.98"] == 1 and summary["TARGET_NOT_MET"] == 1
    assert "accuracy 0.995 [0.990, 0.998] (n=40)" in text and "| sensitivity 0.410 (n=40) | **TARGET_NOT_MET** |" in text


def test_records_without_comparable_metrics_are_never_counted_as_met(tmp_path, monkeypatch):
    summary, _, _ = build(tmp_path, monkeypatch, {
        "regression.json": {"model_id": "ef", "test": {"metrics": {"mae": 5.1, "rmse": 6.9, "r2": 0.6}}},
        "odd.json": {"model_id": "odd", "results": {"deep": {"dice": 0.7}}},
        "empty.json": {"model_id": "empty", "notes": "no metrics"},
        "gate.ood.json": {"model_id": "gate", "metrics": {"accuracy": 0.2}},
    })
    assert summary["TARGET_MET_0.98"] == 0 and summary["NOT_COMPARABLE_TO_98_PERCENT"] == 1
    assert summary["UNSUPPORTED_SCHEMA"] == 1 and summary["NO_METRICS_RECORDED"] == 1 and summary["auxiliary"] == 1


def test_a_recorded_zero_is_flagged_measured_zero_and_ties_are_all_kept(tmp_path, monkeypatch):
    _, text, data = build(tmp_path, monkeypatch, {
        "seg.json": {"model_id": "seg", "test": {"mean_foreground_dice_per_image": 0.5, "n_images": 30, "per_segment": [
            {"segment": "1", "images": 30, "mean_dice": 0.9}, {"segment": "10", "images": 14, "mean_dice": 0.0},
            {"segment": "16c", "images": 25, "mean_dice": 0.0}, {"segment": "10a", "images": None, "mean_dice": None}]}},
    })
    segments = [item for item in by_file(data)["seg.json"]["metrics"] if item["name"].startswith("dice_segment_")]
    assert [(item["name"], item["value"], item["support"], item["flag"]) for item in segments] == [
        ("dice_segment_10", 0.0, 14, "MEASURED_ZERO"), ("dice_segment_16c", 0.0, 25, "MEASURED_ZERO")]
    assert "dice_segment_10 0.000 (n=14) MEASURED_ZERO" in text  # a missing segment (10a) is not turned into a zero


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    before = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in REAL_RECORDS.glob("*.json")}
    out = tmp_path_factory.mktemp("ledger")
    summary = ledger.build(out / "LEDGER.md", out / "LEDGER.json")
    after = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in REAL_RECORDS.glob("*.json")}
    return summary, json.loads((out / "LEDGER.json").read_text(encoding="utf-8")), before == after


def test_the_real_ledger_has_39_scored_records_none_meeting_the_target_and_leaves_sources_unchanged(real):
    summary, data, sources_unchanged = real
    assert sources_unchanged
    assert summary["scored"] == 39 and summary["TARGET_MET_0.98"] == 0 and summary["UNSUPPORTED_SCHEMA"] == 0
    assert all(len(row["source_sha256"]) == 64 for row in data["records"])


def test_coronary_syntax_segment_10_survives_as_literal_text_with_14_images_and_dice_zero(real):
    _, data, _ = real
    row = by_file(data)["angiography_syntax_segmenter.json"]
    [segment] = [item for item in row["metrics"] if item["name"] == "dice_segment_10"]
    assert segment["value"] == 0.0 and segment["support"] == 14 and segment["flag"] == "MEASURED_ZERO"
    assert segment["source"] == "test.per_segment[10].mean_dice"
    assert isinstance(json.loads(json.dumps(segment))["name"].split("dice_segment_")[1], str)  # "10", not the number 10
    assert row["status"] == "TARGET_NOT_MET"


def test_the_known_weak_results_stay_visible_and_distinct(real):
    _, data, _ = real
    rows = by_file(data)

    def metric(file, name):
        return [item for item in rows[file]["metrics"] if item["name"] == name][0]

    kidney = metric("ct_kidney_tumour_segresnet.json", "dice_renal_tumour")
    assert kidney["value"] == 0.0 and kidney["flag"] == "MEASURED_ZERO" and kidney["support"] == 32  # scored_cases
    parkinsons = metric("tabular_parkinsons_voice_uci.json", "specificity")
    assert parkinsons["value"] == 0.0 and parkinsons["flag"] == "MEASURED_ZERO" and parkinsons["support"] == 25
    fracture = metric("bone_fracture_detector.json", "map_50_95")
    assert round(fracture["value"], 3) == 0.047 and fracture["flag"] == "MEASURED"
    # The 2026-11-20 polyp test result (0.8494) is its own record, never merged with later validation numbers.
    assert round(metric("gi_kvasir_seg_polyp_segmenter.resnet18unet-2026-11-20.json", "mean_foreground_dice_per_image")["value"], 4) == 0.8494
