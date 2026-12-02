"""Regression checks for preserving evidence and selecting original split envelopes."""

import numpy as np
import pandas as pd
import pytest

from scripts import build_tabular_envelopes
from scripts.reconcile_tabular_evidence import require_identity, write_json


def test_evidence_identity_mismatch_is_rejected():
    with pytest.raises(ValueError, match="CHECKPOINT_HASH_MISMATCH"):
        require_identity("changed", "registered", "CHECKPOINT_HASH_MISMATCH")


def test_original_evidence_file_cannot_be_overwritten(tmp_path):
    path = tmp_path / "report.json"
    path.write_text("preserved", encoding="utf-8")
    with pytest.raises(FileExistsError):
        write_json(path, {"new": "report"})
    assert path.read_text() == "preserved"


@pytest.mark.parametrize("group_duplicates", [True, False])
def test_envelope_uses_the_selected_split_policy(monkeypatch, group_duplicates):
    features = pd.DataFrame({"measurement": [1.0, 2.0, 99.0]})
    observed = []

    def split(truth, groups, duplicate_features):
        observed.append(duplicate_features)
        return np.array(["train", "train", "test"])

    monkeypatch.setattr(build_tabular_envelopes.tabular, "split", split)
    spec = {"model_id": "fixture", "uci": 1, "load": lambda: (features, pd.Series([0, 1, 0]), pd.Series([0, 1, 2]), "synthetic target")}
    result = build_tabular_envelopes.envelope("fixture", spec, group_duplicates=group_duplicates)
    assert (observed[0] is features) == group_duplicates
    assert result["fields"][0]["max"] == 2.0
    assert result["development_rows"] == 2
