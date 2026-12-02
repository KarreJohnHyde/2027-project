"""Algorithms use original synthetic arrays; no clinical checkpoint is trained."""
import numpy as np
import pytest
from ml_training.replacement_cpu import assert_patient_disjoint, beat_features, fit_beats_development, fit_survival_development, independent_records


def test_shared_mitbih_person_is_excluded_from_development():
    development, held, excluded = independent_records([101, 201, 203], [202, 234])
    assert excluded == [201] and development == [101, 203]
    assert_patient_disjoint({"train": development, "test": held})
    with pytest.raises(ValueError, match="PATIENT_SPLIT_LEAKAGE"):
        assert_patient_disjoint({"train": [201], "test": [202]})


def test_survival_selection_uses_only_supplied_development_and_probability_loss():
    rng = np.random.default_rng(52)
    X = rng.normal(size=(80, 3)); time = rng.uniform(60, 250, 80); event = np.tile([0, 1], 40)
    model, receipt = fit_survival_development(X, time, event, ["synthetic_a", "synthetic_b", "synthetic_c"])
    assert receipt["selection_metric"] == "DEVELOPMENT_FOLD_INTEGRATED_BRIER"
    assert receipt["fold_local_scaling"] and not receipt["test_used_for_selection"]
    assert np.isfinite(model["beta"]).all() and np.all(np.diff(model["baseline_hazard"]) >= 0)
    with pytest.raises(ValueError, match="TARGET_LEAKAGE"):
        fit_survival_development(X, time, event, ["time", "synthetic_b", "synthetic_c"])


def test_beat_candidate_controls_all_classes_and_cpu_feature_contract():
    rng = np.random.default_rng(52)
    windows = rng.normal(size=(160, 256)); rr = rng.uniform(.5, 1.5, size=(160, 3))
    X = beat_features(windows, rr); assert X.shape == (160, 67)
    y = np.tile(np.arange(4), 40)
    # Purely synthetic separability validates training/selection wiring, not clinical skill.
    X[:, 0] = y
    model, report = fit_beats_development(X[:120], y[:120], X[120:], y[120:])
    assert report["cpu_threads"] == 2 and not report["test_used_for_selection"]
    assert model.predict_proba(X[120:]).shape == (40, 4)
    with pytest.raises(ValueError, match="ALL_FOUR_CLASSES"):
        fit_beats_development(X[:120], y[:120], X[120:], np.zeros(40))
