"""Validation-only subgroup analysis, on synthetic rows."""
import pytest

from scripts import analyze_validation_subgroups as sub


def case(entry, dice, precision, recall, error):
    return {"entry": entry, "dice": dice, "precision": precision, "recall_sensitivity": recall,
            "measurement": {"status": "MEASURED", "error_mm": error}}


def sample(entry, split, hc):
    return {"entry": entry, "split": split, "head_circumference_mm": str(hc)}


def test_head_size_bands_hold_validation_scores_and_training_counts():
    samples = [sample("a", "val", 60), sample("b", "val", 99.9), sample("c", "val", 100), sample("t1", "train", 80),
               sample("t2", "train", 180), sample("held-out", "test", 70)]
    cases = [case("a", 0.8, 0.7, 1.0, 12), case("b", 0.9, 0.8, 1.0, 6), case("c", 0.98, 0.98, 0.98, -1)]
    bands = {b["head_circumference_mm"]: b for b in sub.head_size_bands(cases, samples)}
    small = bands["<100"]
    assert (small["validation_images"], small["training_images"]) == (2, 1)
    assert small["mean_dice"] == pytest.approx(0.85) and small["mean_precision"] == pytest.approx(0.75)
    assert small["mean_circumference_error_mm"] == pytest.approx(9)
    assert bands["100-150"]["validation_images"] == 1 and bands["150-200"]["mean_dice"] is None


def test_a_held_out_head_is_refused():
    with pytest.raises(ValueError, match="NOT_A_VALIDATION_ROW"):
        sub.head_size_bands([case("x", 0.9, 0.9, 0.9, 0)], [sample("x", "test", 120)])


def cell(entry, group, true, predicted):
    return {"entry": entry, "group_id": group, "y_true": true, "y_pred": predicted}


def test_missed_cells_are_grouped_by_patient_without_naming_one():
    rows = [cell("1", "secret-1", "parasitized", "uninfected"), cell("2", "secret-1", "parasitized", "uninfected"),
            cell("3", "secret-2", "parasitized", "uninfected"), cell("4", "secret-2", "parasitized", "parasitized"),
            cell("5", "secret-2", "uninfected", "parasitized")]
    manifest = [{"entry": r["entry"], "split": "val"} for r in rows]
    out = sub.missed_by_patient(rows, manifest, {"secret-1": -2.8, "secret-2": 0.1})
    assert out["missed"] == 3 and out["infected_cells"] == 4
    assert out["patients"][0] == {"infected_cells": 2, "missed": 2, "miss_rate": 1.0, "green_sd_from_training": -2.8}
    assert out["sensitivity"] == pytest.approx(0.25) and out["sensitivity_without_the_worst_patient"] == pytest.approx(0.5)
    assert "secret" not in str(out)


def test_a_prediction_outside_validation_is_refused():
    with pytest.raises(ValueError, match="NOT_A_VALIDATION_ROW"):
        sub.missed_by_patient([cell("1", "p", "parasitized", "parasitized")], [{"entry": "1", "split": "test"}], {})


def test_colour_is_measured_against_the_training_patients():
    assert sub.standardised({"a": 10.0, "b": 14.0}, {"v": 8.0}) == {"v": pytest.approx(-2.0)}
