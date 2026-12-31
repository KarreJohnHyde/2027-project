"""Checkpoint reproduction: an exact refit is accepted, anything continued, edited or fitted on other data is not."""

from __future__ import annotations

import types

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from scripts import reproduce_checkpoint_lineage as rcl


def _module(seed: int = 7, sparse: bool = False):
    """A stand-in for a historical ml_training.tabular: synthetic rows, the same function contract."""
    rng = np.random.default_rng(seed)
    features = pd.DataFrame(rng.normal(size=(240, 4)), columns=list("abcd"))
    outcome = pd.Series((features["a"] + rng.normal(scale=0.5, size=240) > 0).astype(int))
    groups = pd.Series(np.arange(240))
    parts = np.array(["train"] * 160 + ["val"] * 40 + ["test"] * 40, dtype=object)

    def candidates(frame):
        return {f"logistic_C{c}": Pipeline([("scale", StandardScaler()), ("model", LogisticRegression(C=c))]) for c in (0.01, 1.0)}

    def logit(p):
        p = np.clip(p, 1e-6, 1 - 1e-6)
        return np.log(p / (1 - p))

    return types.SimpleNamespace(
        COHORTS={"demo": {"model_id": "tab", "load": lambda: (features, outcome, groups, "target")}},
        split=lambda y, g: parts, candidates=candidates, _logit=logit)


@pytest.fixture
def checkpoint():
    return rcl.rebuild_tabular(_module(), "tab").checkpoint


def test_the_same_code_and_data_reproduce_every_parameter(checkpoint):
    result = rcl.compare(checkpoint, rcl.rebuild_tabular(_module(), "tab").checkpoint)
    assert result.identical and result.max_absolute_difference == 0.0
    assert result.parameters_compared > 8 and result.settings_differing == []


def test_the_rebuild_never_predicts_test_rows():
    module = _module()
    features = module.COHORTS["demo"]["load"]()[0]
    seen = []
    original = module.candidates

    def candidates(frame):
        models = original(frame)
        for model in models.values():
            fit, predict = model.fit, model.predict_proba
            model.fit = lambda x, y, fit=fit: (seen.extend(x.index), fit(x, y))[1]
            model.predict_proba = lambda x, predict=predict: (seen.extend(x.index), predict(x))[1]
        return models

    module.candidates = candidates
    rcl.rebuild_tabular(module, "tab")
    assert seen and max(seen) < 200 < len(features)


def test_a_parameter_changed_in_the_last_digit_is_found(checkpoint):
    other = rcl.rebuild_tabular(_module(), "tab").checkpoint
    model = other["pipeline"].steps[1][1]
    model.coef_ = np.nextafter(model.coef_, np.inf)
    result = rcl.compare(checkpoint, other)
    assert not result.identical and result.max_absolute_difference > 0
    assert any("coef_" in name for name in result.parameters_differing)


def test_an_estimator_continued_from_other_parameters_is_found(checkpoint):
    """The case the independent review raised: the family is right, the starting point is not."""
    module = _module()
    features, outcome, *_ = module.COHORTS["demo"]["load"]()
    continued = rcl.rebuild_tabular(module, "tab").checkpoint
    model = continued["pipeline"].steps[1][1]
    model.set_params(warm_start=True, max_iter=1)
    model.coef_ = model.coef_ + 5.0
    model.fit(continued["pipeline"].steps[0][1].transform(features[:160]), outcome[:160])
    assert not rcl.compare(checkpoint, continued).identical


def test_other_training_data_is_found(checkpoint):
    assert not rcl.compare(checkpoint, rcl.rebuild_tabular(_module(seed=8), "tab").checkpoint).identical


def test_learned_categories_are_compared_as_text():
    def encoder(values):
        return {"pipeline": OneHotEncoder().fit(pd.DataFrame({"x": values}))}
    assert rcl.compare(encoder(["a", "b"]), encoder(["a", "b"])).identical
    assert not rcl.compare(encoder(["a", "b"]), encoder(["a", "c"])).identical


def test_a_constructor_flag_is_reported_separately_from_learned_parameters():
    def encoder(sparse):
        return {"pipeline": OneHotEncoder(sparse_output=sparse).fit(pd.DataFrame({"x": ["a", "b"]}))}
    result = rcl.compare(encoder(True), encoder(False))
    assert result.identical and [name.rsplit(".", 1)[-1] for name in result.settings_differing] == ["sparse_output"]


def test_a_missing_or_extra_parameter_is_found(checkpoint):
    other = rcl.rebuild_tabular(_module(), "tab").checkpoint
    del other["platt"]
    assert not rcl.compare(checkpoint, other).identical


def test_matching_nan_markers_are_equal_and_a_lone_nan_is_not():
    assert rcl.compare({"a": np.array([np.nan, 1.0])}, {"a": np.array([np.nan, 1.0])}).identical
    assert not rcl.compare({"a": np.array([np.nan, 1.0])}, {"a": np.array([0.0, 1.0])}).identical


def test_the_receipt_is_written_only_for_an_identical_checkpoint(tmp_path, checkpoint):
    path = tmp_path / "model.joblib"
    joblib.dump(checkpoint, path)
    facts = {"model_id": "tab", "checkpoint_sha256": "1" * 64, "dataset_version": "v", "method": "REFIT",
             "initial_state": "NEW_ESTIMATOR", "code": {}, "source_files_sha256": {}}
    target = tmp_path / "receipt.json"
    changed = rcl.compare(checkpoint, rcl.rebuild_tabular(_module(seed=8), "tab").checkpoint)
    with pytest.raises(SystemExit, match="NOT_REPRODUCED"):
        rcl.write_receipt(target, changed, **facts)
    assert not target.exists()
    rcl.write_receipt(target, rcl.compare(joblib.load(path), checkpoint), **facts)
    with pytest.raises(FileExistsError):
        rcl.write_receipt(target, rcl.compare(checkpoint, checkpoint), **facts)