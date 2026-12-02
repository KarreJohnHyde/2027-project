"""The registration authority gate: without an independent real reference, only L1 mapping is ever shown."""
import enum

import pytest

from app.services import registration_authority as authority


class _Level(enum.Enum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


def test_capability_never_enables_clinical_mapping():
    capability = authority.capability()
    assert capability["state"] == "UNVALIDATED"
    assert capability["clinical_mapping_enabled"] is False
    assert capability["real_independent_reference_registered"] is False
    assert capability["reason_code"] == "REGISTRATION_EVIDENCE_UNAVAILABLE"
    assert capability["predictive_anatomy_status"] == "PREDICTIVE_ANATOMY_UNVALIDATED"


@pytest.mark.parametrize("level", ["L2", "L3", _Level.L2, _Level.L3, "L9", None])
def test_any_level_above_l1_is_shown_as_l1_without_a_region(level):
    shown = authority.public_mapping_state(level, "left lower lobe", "MAPPED: atlas fit")
    assert shown["representation_level"] == "L1"
    assert shown["anatomical_region"] is None
    assert shown["mapping_status"].startswith("UNVALIDATED: REGISTRATION_EVIDENCE_UNAVAILABLE")
    assert shown["independent_reference_status"] == "UNVALIDATED"
    # the historical record is kept for review, not erased
    assert shown["recorded_representation_level"] == getattr(level, "value", level)
    assert shown["recorded_anatomical_region"] == "left lower lobe"
    assert shown["recorded_mapping_status"] == "MAPPED: atlas fit"


@pytest.mark.parametrize("level", ["L1", _Level.L1])
def test_l1_passes_through_but_never_shows_a_region(level):
    shown = authority.public_mapping_state(level, "liver", "L1 organ-level link")
    assert shown["representation_level"] == "L1"
    assert shown["mapping_status"] == "L1 organ-level link"
    assert shown["anatomical_region"] is None
    assert shown["recorded_anatomical_region"] == "liver"
