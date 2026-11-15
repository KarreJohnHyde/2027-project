"""Import-context probe for scripts/tests/test_verify_harness.py.

Not collected by normal discovery (the name does not match test_*.py); the harness test passes it explicitly. It
imports from backend/ and from the repository root, the two places the backend tests import from.
"""


def test_backend_and_repository_root_packages_import():
    import app.config  # noqa: F401  (backend/)
    import ml_training.volumetric_manifest  # noqa: F401  (repository root)
