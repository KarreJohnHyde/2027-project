"""Frozen-cohort rule and paired differences of the detector comparison, on synthetic rows and boxes."""
import json

import pytest

from scripts import compare_detectors_frozen_cohort as cmp
from scripts import evaluate_detector_validation as ev


def row(entry, split, annotation="data/annotations/val.json"):
    return {"entry": entry, "split": split, "annotation_file": annotation}


def test_the_cohort_is_option_b_validation_from_the_original_validation_file_only():
    run = [row("a", "val"), row("b", "val", "data/annotations/train.json"), row("c", "train"), row("d", "val")]
    canonical = [row("a", "val"), row("b", "train"), row("c", "val"), row("d", "val")]
    assert [r["entry"] for r in cmp.cohort_rows(run, canonical)] == ["a", "d"]


def test_an_image_the_registered_model_trained_on_is_refused():
    with pytest.raises(ValueError, match="COHORT_IMAGE_NOT_CANONICAL_VALIDATION"):
        cmp.cohort_rows([row("a", "val")], [row("a", "train")])


def test_cohort_images_near_duplicating_the_registered_training_data_are_found():
    run = [{"entry": "t1", "canonical_split": "train", "audit_component": "7"},
           {"entry": "v1", "canonical_split": "val", "audit_component": "7"},
           {"entry": "v2", "canonical_split": "val", "audit_component": "8"},
           {"entry": "v3", "canonical_split": "val", "audit_component": "8"}]
    cohort = [r for r in run if r["canonical_split"] == "val"]
    assert cmp.registered_training_overlap(run, cohort) == {"v1"}


def test_paired_differences_are_first_minus_second_on_the_same_resampled_images():
    ref = [[0, 0, 10, 10]]
    good = [{"boxes": [[0, 0, 10, 10]], "scores": [0.9], "references": ref} for _ in range(6)]
    poor = [{"boxes": [[0, 0, 10, 10]] if i % 2 else [[50, 50, 60, 60]], "scores": [0.9], "references": ref} for i in range(6)]
    first, second = ev.precompute(good, 0.5), ev.precompute(poor, 0.5)
    out = cmp.paired_differences(first, second, resamples=200, seed=1)
    assert out["ap_50"]["value"] == pytest.approx(ev.ap_at(first, 0.5) - ev.ap_at(second, 0.5))
    assert out["ap_50"]["value"] > 0 and out["ap_50"]["ci95"]["low"] > 0 and out["ap_50"]["interval_excludes_zero"]
    same = cmp.paired_differences(first, first, resamples=200, seed=1)
    assert same["map_50_95"]["value"] == 0 and same["map_50_95"]["ci95"] == {"low": 0.0, "high": 0.0}


def test_group_resampling_moves_a_whole_near_duplicate_component_together():
    ref = [[0, 0, 10, 10]]
    good = [{"boxes": [[0, 0, 10, 10]], "scores": [0.9], "references": ref} for _ in range(6)]
    poor = [{"boxes": [[0, 0, 10, 10]] if i % 2 else [[50, 50, 60, 60]], "scores": [0.9], "references": ref} for i in range(6)]
    first, second = ev.precompute(good, 0.5), ev.precompute(poor, 0.5)
    by_image = cmp.paired_differences(first, second, resamples=200, seed=1)
    one_group = cmp.paired_differences(first, second, resamples=200, seed=1, groups=["c"] * 6)
    assert one_group["ap_50"]["value"] == by_image["ap_50"]["value"]
    # One component holds every image, so every resample is the whole cohort and the interval collapses to the point.
    assert one_group["ap_50"]["ci95"]["low"] == one_group["ap_50"]["ci95"]["high"] == pytest.approx(by_image["ap_50"]["value"])
    assert by_image["ap_50"]["ci95"]["low"] < by_image["ap_50"]["ci95"]["high"]


def test_frozen_run_rejects_changed_predictions(tmp_path):
    report = {"model_id": cmp.MODEL_ID, "run_id": "frozen", "checkpoint_sha256": "a" * 64}
    for name in ("report.json", "thresholds.json", "predictions-validation.json", "split-manifest.csv"):
        (tmp_path / name).write_text(json.dumps(report) if name == "report.json" else "fixture", encoding="utf-8")
    frozen = {**report, "inputs_sha256": {p.name: cmp.sha256_file(p) for p in tmp_path.iterdir()}}
    assert cmp.verify_option_b(tmp_path, frozen) == report
    (tmp_path / "predictions-validation.json").write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="OPTION_B_INPUT_HASH_MISMATCH:predictions-validation.json"):
        cmp.verify_option_b(tmp_path, frozen)
