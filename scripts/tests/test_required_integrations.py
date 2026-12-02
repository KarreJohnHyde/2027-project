from scripts.verify_all_integrations import accept_counts
import pytest


@pytest.mark.parametrize("key", ["failed", "errors", "skipped"])
def test_no_failure_error_or_skip_is_accepted(key):
    counts = {"passed": 100, "failed": 0, "errors": 0, "skipped": 0}
    counts[key] = 1
    assert not accept_counts(counts, 0)


def test_empty_and_nonzero_runs_cannot_be_accepted():
    assert not accept_counts({"passed": 0}, 0)
    assert not accept_counts({"passed": 100}, 1)
    assert accept_counts({"passed": 100, "failed": 0, "errors": 0, "skipped": 0}, 0)
