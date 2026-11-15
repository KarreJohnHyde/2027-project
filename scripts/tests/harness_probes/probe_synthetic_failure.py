"""Deliberately failing probe for scripts/tests/test_verify_harness.py (passed explicitly; never collected by default)."""


def test_synthetic_verification_failure():
    assert False, "synthetic failure: the verification harness must report this run as failed"
