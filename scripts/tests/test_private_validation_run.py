"""The private acceptance runner must run on CPU, whatever the caller's environment shows."""
import json
import os

import pytest

from scripts import private_validation_run as runner


def test_private_suites_run_with_the_gpu_hidden(tmp_path, monkeypatch):
    seen = {}

    def fake_main(args, plugins):
        seen["cuda"] = os.environ.get("CUDA_VISIBLE_DEVICES")
        junit = next(arg.split("=", 1)[1] for arg in args if arg.startswith("--junitxml="))
        with open(junit, "w", encoding="utf-8") as handle:
            handle.write("<testsuites/>")
        return 0

    monkeypatch.setenv("MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS", "1")
    monkeypatch.delenv("PYTEST_ADDOPTS", raising=False)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES", "0")
    monkeypatch.setattr(runner, "verify_checkout", lambda candidate: None)
    monkeypatch.setattr(pytest, "main", fake_main)
    junit = tmp_path / "scripts.xml"
    assert runner.main(["scripts", "--candidate", "0" * 40, "--junit", str(junit)]) == 0
    assert seen["cuda"] == "-1"
    receipt = json.loads(junit.with_suffix(".receipt.json").read_text(encoding="utf-8"))
    assert receipt["cuda_hidden"] is True and receipt["suite"] == "scripts"