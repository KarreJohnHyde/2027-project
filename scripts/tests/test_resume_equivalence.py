"""Exact continuation after an interruption needs every piece of training state (CPU, synthetic, a few seconds)."""
from scripts import resume_equivalence_experiment as experiment


def test_only_a_full_state_resume_continues_bit_for_bit():
    results = experiment.run()["results"]
    assert results["uninterrupted_repeat"] == {"bitwise_identical": True, "max_abs_difference": 0.0}
    assert results["full"] == {"bitwise_identical": True, "max_abs_difference": 0.0}
    for variant in ("no_loader_generator", "no_rng", "weights_only"):
        assert results[variant]["bitwise_identical"] is False and results[variant]["max_abs_difference"] > 0
