"""Guard for scripts tests that need private local artifacts (the scripts-side twin of backend/tests/private_artifacts.py).

Public CI: a missing private artifact skips the test, and the skip message names the exact path.
Private validation (MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1): the same absence fails the test instead, so a run on the
private host cannot pass while a mandatory artifact is missing. Only absence is guarded: a file that is present but
altered still fails through the checks in the test itself.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

REQUIRE_ENV = "MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS"


def private_validation_required() -> bool:
    return os.environ.get(REQUIRE_ENV) == "1"


def require_private_path(*paths: Path | str, directory: bool = False) -> None:
    missing = [str(path) for path in paths if not (Path(path).is_dir() if directory else Path(path).is_file())]
    if not missing:
        return
    message = "Private local artifact not present on this host: " + ", ".join(missing)
    if private_validation_required():
        pytest.fail(f"{message} ({REQUIRE_ENV}=1: private validation requires it)")
    pytest.skip(message)
