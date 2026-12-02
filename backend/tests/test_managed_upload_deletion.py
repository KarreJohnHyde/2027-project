"""Managed upload deletion and durable-copy failures stay confined and fail closed (synthetic files only)."""
import pytest
from fastapi import HTTPException

from app import config
from app.services import object_store, upload_store


@pytest.fixture
def root(tmp_path, monkeypatch):
    managed = tmp_path / "uploads"
    managed.mkdir()
    monkeypatch.setattr(config, "UPLOAD_DIR", managed)
    monkeypatch.setattr(object_store, "configured", lambda: False)
    return managed


@pytest.mark.parametrize("name", ["", "sub/ab12.txt", "../ab12.txt"])  # forward slashes separate paths on every platform
def test_a_stored_filename_that_is_not_a_plain_name_is_refused(root, name):
    with pytest.raises(upload_store.ManagedStorageDeletionError, match="plain filename"):
        upload_store.resolve_managed_file(root / "ab12.txt", name)


def test_a_recorded_path_outside_the_root_or_under_another_name_is_refused(root, tmp_path):
    outside = tmp_path / "ab12.txt"
    outside.write_bytes(b"NOT AN UPLOAD")
    with pytest.raises(upload_store.ManagedStorageDeletionError, match="outside the managed upload root"):
        upload_store.delete_managed_file(outside, "ab12.txt")
    (root / "cd34.txt").write_bytes(b"SYNTHETIC")
    with pytest.raises(upload_store.ManagedStorageDeletionError, match="outside the managed upload root"):
        upload_store.delete_managed_file(root / "cd34.txt", "ab12.txt")
    assert outside.exists() and (root / "cd34.txt").exists()


def test_a_directory_in_place_of_an_object_is_never_deleted(root):
    (root / "ab12.txt").mkdir()
    (root / "ab12.txt" / "inner.txt").write_bytes(b"SYNTHETIC")
    with pytest.raises(upload_store.ManagedStorageDeletionError, match="not a regular file"):
        upload_store.delete_managed_file(root / "ab12.txt", "ab12.txt")
    assert (root / "ab12.txt" / "inner.txt").exists()


def test_deleting_removes_the_object_and_only_its_own_derived_text(root):
    (root / "ab12.txt").write_bytes(b"SYNTHETIC")
    derived = root / ".derived"
    derived.mkdir()
    (derived / "ab12-masked.json").write_text("{}", encoding="utf-8")
    (derived / "ab99-masked.json").write_text("{}", encoding="utf-8")
    assert upload_store.delete_managed_file(root / "ab12.txt", "ab12.txt") is True
    assert not (root / "ab12.txt").exists() and not (derived / "ab12-masked.json").exists()
    assert (derived / "ab99-masked.json").exists()
    assert upload_store.delete_managed_file(root / "ab12.txt", "ab12.txt") is False  # idempotent


def test_a_durable_copy_that_cannot_be_deleted_is_reported(root, monkeypatch):
    (root / "ab12.txt").write_bytes(b"SYNTHETIC")
    monkeypatch.setattr(object_store, "configured", lambda: True)

    def refuse(_name):
        raise object_store.ObjectStoreError("durable store refused the deletion")

    monkeypatch.setattr(object_store, "delete", refuse)
    with pytest.raises(upload_store.ManagedStorageDeletionError, match="durable store refused"):
        upload_store.delete_managed_file(root / "ab12.txt", "ab12.txt")


def test_a_durable_fetch_failure_is_a_503_not_a_missing_file(root, monkeypatch):
    monkeypatch.setattr(object_store, "configured", lambda: True)

    def unreachable(_path):
        raise object_store.ObjectStoreError("durable store unreachable")

    monkeypatch.setattr(object_store, "fetch", unreachable)
    with pytest.raises(HTTPException) as refused:
        upload_store.available(root / "ab12.txt")
    assert refused.value.status_code == 503
