"""The backend private-artifact guard: skip on public CI, fail under private validation, pass when present."""
import pytest
from tests.private_artifacts import REQUIRE_ENV, require_files


def test_a_missing_artifact_skips_and_names_the_file_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv(REQUIRE_ENV, raising=False)
    with pytest.raises(pytest.skip.Exception, match="absent.pt"):
        require_files(tmp_path / "absent.pt")


def test_a_missing_artifact_fails_under_private_validation(tmp_path, monkeypatch):
    monkeypatch.setenv(REQUIRE_ENV, "1")
    with pytest.raises(pytest.fail.Exception, match="private validation requires it"):
        require_files(tmp_path / "present.pt", tmp_path / "absent.pt")


def test_present_files_pass_in_both_modes(tmp_path, monkeypatch):
    (tmp_path / "present.pt").write_bytes(b"x")
    for value in ("0", "1"):
        monkeypatch.setenv(REQUIRE_ENV, value)
        require_files(tmp_path / "present.pt")
