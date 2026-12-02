"""Checkpoint selection rules of ml_training.volumetric_multichannel (no training)."""
import pytest

pytest.importorskip("monai")
from ml_training import volumetric_multichannel as trainer  # noqa: E402


def test_macro_rule_is_the_unchanged_default():
    assert trainer.Config.__dataclass_fields__["selection"].default == "macro"
    assert trainer.selection_score("macro", 0.4165, {"kidney": 0.833, "renal_tumour": 0.0}) == 0.4165


def test_minimum_structure_rule_requires_every_structure():
    # The 2026-11-09 run: a kidney-only model wins the macro rule but scores zero here.
    assert trainer.selection_score("minimum_structure", 0.4165, {"kidney": 0.833, "renal_tumour": 0.0}) == 0.0
    assert trainer.selection_score("minimum_structure", 0.6, {"kidney": 0.85, "renal_tumour": 0.35}) == 0.35
    assert trainer.selection_score("minimum_structure", 0.6, {"kidney": 0.85, "renal_tumour": None}) == -1.0
    with pytest.raises(ValueError):
        trainer.selection_score("best_guess", 0.5, {})
    assert set(trainer.SELECTION_CRITERIA) == {"macro", "minimum_structure"}
