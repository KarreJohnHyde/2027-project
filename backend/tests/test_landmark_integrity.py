import numpy as np
import pytest
from app.services.landmark_integrity import validate_partitions
from app.services.registration_service import evaluate_registration_gate

FIT = [[0.,0.,0.], [20.,0.,0.], [0.,20.,0.], [0.,0.,20.]]
HELD = [[5.,5.,5.], [10.,8.,7.], [6.,9.,11.]]


@pytest.mark.parametrize("side", ["source", "target"])
def test_reusing_one_coordinate_is_leakage_even_when_partner_changed(side):
    hs, ht = np.asarray(HELD).copy(), np.asarray(HELD).copy()
    (hs if side == "source" else ht)[0] = np.asarray(FIT)[0] + [.0001, 0., 0.]
    with pytest.raises(ValueError, match="REUSES_FITTING"):
        validate_partitions(FIT, FIT, hs, ht)
    result = evaluate_registration_gate(FIT + hs.tolist(), FIT + ht.tolist(), held_out_count=3,
        requested_region="synthetic_region", evidence_manifest_id="SYNTHETIC_CONTROL", landmarks_are_independently_held_out=True)
    assert not result["passed_gate"] and result["transform_matrix"] is None


def test_duplicate_and_degenerate_points_do_not_supply_independent_support():
    with pytest.raises(ValueError, match="DUPLICATE"):
        validate_partitions(FIT, FIT, [HELD[0], HELD[0]], HELD[:2])
    with pytest.raises(ValueError, match="COLLINEAR"):
        validate_partitions([[0,0,0], [1,0,0], [2,0,0]], FIT[:3], HELD, HELD)
    result = evaluate_registration_gate(FIT + HELD, FIT + HELD, tau_tre=float("nan"), held_out_count=3)
    assert not result["passed_gate"]
