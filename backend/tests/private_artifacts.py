"""Skip guards for tests that need private local artifacts.

Checkpoints, OOD references, local cohorts and derived meshes stay out of the public repository by policy, so the
public CI cannot run the tests that load them. On a host that holds them, these tests run unchanged. Each skip names
the exact missing file, and CI's ``-rs`` report lists every one. Only absence is skipped: a file that is present but
altered still fails, through the hash checks in the code under test.

Private validation sets MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1: the same absence then fails the test instead of skipping
it, so a run on the private host cannot pass while a mandatory artifact is missing. scripts/tests uses the same switch
(scripts/tests/private_artifact_guard.py).
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

REQUIRE_ENV = "MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS"


def require_files(*paths: Path | str) -> None:
    missing = [str(path) for path in paths if not Path(path).is_file()]
    if not missing:
        return
    message = "Private local artifact not present on this host: " + ", ".join(missing)
    if os.environ.get(REQUIRE_ENV) == "1":
        pytest.fail(f"{message} ({REQUIRE_ENV}=1: private validation requires it)")
    pytest.skip(message)


def require_model_artifacts(*model_ids: str) -> None:
    """Skip unless each registered model's checkpoint and OOD reference (when it declares one) are present."""
    from app.services import model_inference

    # Read the registry entry directly: get_model() applies the research gate, which refuses a missing checkpoint.
    models = {model["model_id"]: model for model in model_inference._load_registry()["models"]}
    paths = []
    for model_id in model_ids:
        bundle = models[model_id].get("artifact_bundle") or {}
        for key in ("checkpoint_path", "ood_reference_path"):
            if bundle.get(key):
                paths.append(model_inference._resolve_artifact_path(bundle[key]))
    require_files(*paths)
