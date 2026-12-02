from types import SimpleNamespace

import pytest

from ml_training.clinical_bert import Page, _targets, _windows, verify_patient_split


def test_patient_and_exact_text_overlap_are_refused():
    training = [Page("train", "patient-a", "Training-only text")]
    with pytest.raises(ValueError, match="Patient overlap"):
        verify_patient_split(training, [Page("test", "patient-a", "Different document")])
    with pytest.raises(ValueError, match="Identical text"):
        verify_patient_split(training, [Page("test", "patient-b", training[0].text)])


def test_overlapping_context_windows_assign_each_original_token_once():
    tokenizer = SimpleNamespace(cls_token_id=101, sep_token_id=102)
    tokens = list(range(30))
    owned = []
    for window, local, original in _windows(tokens, tokenizer, max_tokens=10):
        assert window.shape[1] <= 10
        assert window[0, 0] == 101 and window[0, -1] == 102
        assert window[0, 1:-1][local].tolist() == tokens[original]
        owned.extend(tokens[original])
    assert owned == tokens


def test_token_boundary_mismatch_is_refused_instead_of_moving_gold():
    page = Page("doc", "patient", "pleural effusion", ({"start": 1, "end": 16},))
    with pytest.raises(ValueError, match="token boundaries"):
        _targets(page, [(0, 7), (8, 16)], ("O", "B:FINDING", "I:FINDING"))
