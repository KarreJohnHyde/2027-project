"""The private-artifact guard: skip on public CI, fail under private validation, pass when the artifact is present."""
import pytest

from scripts.tests.private_artifact_guard import REQUIRE_ENV, require_private_path


def test_a_missing_artifact_skips_and_names_the_path_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv(REQUIRE_ENV, raising=False)
    with pytest.raises(pytest.skip.Exception, match="absent.pt"):
        require_private_path(tmp_path / "absent.pt")


def test_a_missing_artifact_fails_under_private_validation(tmp_path, monkeypatch):
    monkeypatch.setenv(REQUIRE_ENV, "1")
    with pytest.raises(pytest.fail.Exception, match="private validation requires it"):
        require_private_path(tmp_path / "absent.pt")


def test_only_the_exact_value_1_turns_private_validation_on(tmp_path, monkeypatch):
    monkeypatch.setenv(REQUIRE_ENV, "true")
    with pytest.raises(pytest.skip.Exception):
        require_private_path(tmp_path / "absent.pt")


def test_present_artifacts_pass_in_both_modes_and_a_file_is_not_a_directory(tmp_path, monkeypatch):
    (tmp_path / "model.pt").write_bytes(b"x")
    (tmp_path / "derived").mkdir()
    for value in ("0", "1"):
        monkeypatch.setenv(REQUIRE_ENV, value)
        require_private_path(tmp_path / "model.pt")
        require_private_path(tmp_path / "derived", directory=True)
    monkeypatch.setenv(REQUIRE_ENV, "1")
    with pytest.raises(pytest.fail.Exception):
        require_private_path(tmp_path / "model.pt", directory=True)
