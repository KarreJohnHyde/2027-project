"""Stored-object reads are confined to UPLOAD_DIR (NEXT_INTEGRATION item 3); synthetic files only."""
import os

import pytest

from app import config
from app.services import upload_store


@pytest.fixture
def root(tmp_path, monkeypatch):
    managed = tmp_path / "uploads"
    managed.mkdir()
    monkeypatch.setattr(config, "UPLOAD_DIR", managed)
    return managed


def test_object_inside_the_managed_root_is_readable(root):
    stored = root / "ab12.txt"
    stored.write_bytes(b"SYNTHETIC ONLY")
    assert upload_store.require_managed_object(stored) == stored.resolve()
    with upload_store.materialize(stored) as plain:
        assert plain.read_bytes() == b"SYNTHETIC ONLY"
    assert b"".join(upload_store.stream(stored)) == b"SYNTHETIC ONLY"


@pytest.mark.parametrize("where", ["outside", "traversal", "root_itself"])
def test_paths_outside_the_managed_root_are_refused_before_reading(root, tmp_path, where, monkeypatch):
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"NOT AN UPLOAD")
    target = {"outside": outside, "traversal": root / ".." / "secret.txt", "root_itself": root}[where]
    opened = []
    monkeypatch.setattr(upload_store, "plaintext_path", lambda *args, **kwargs: opened.append(args) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(upload_store, "iter_plaintext", lambda *args, **kwargs: opened.append(args) or iter(()))
    with pytest.raises(upload_store.ManagedStorageReadError) as refused:
        with upload_store.materialize(target):
            pass
    assert refused.value.code == "UPLOAD_OUTSIDE_MANAGED_STORAGE" and refused.value.status_code == 409
    with pytest.raises(upload_store.ManagedStorageReadError):
        upload_store.stream(target)
    assert opened == []
    assert str(outside) not in str(refused.value.detail)


def test_symbolic_link_is_refused_even_when_it_points_inside(root):
    stored = root / "cd34.txt"
    stored.write_bytes(b"SYNTHETIC ONLY")
    link = root / "link.txt"
    try:
        os.symlink(stored, link)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create symbolic links")
    with pytest.raises(upload_store.ManagedStorageReadError) as refused:
        upload_store.require_managed_object(link)
    assert refused.value.code == "UPLOAD_SYMLINK_REFUSED"


def test_symbolic_link_escaping_the_root_is_refused(root, tmp_path):
    outside = tmp_path / "secret.txt"
    outside.write_bytes(b"NOT AN UPLOAD")
    link = root / "escape.txt"
    try:
        os.symlink(outside, link)
    except (OSError, NotImplementedError):
        pytest.skip("this account cannot create symbolic links")
    with pytest.raises(upload_store.ManagedStorageReadError) as refused:
        upload_store.require_managed_object(link)
    assert refused.value.code in {"UPLOAD_OUTSIDE_MANAGED_STORAGE", "UPLOAD_SYMLINK_REFUSED"}
