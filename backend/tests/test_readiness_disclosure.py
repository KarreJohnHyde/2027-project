"""The readiness endpoint needs no sign-in, so a failing check reports its exception type only: never a server path,
key-file name or exception message. Synthetic configuration only."""

from app.services import upload_store

SENTINEL = "medtwin-readiness-sentinel-not-a-real-key-file.json"


def test_an_unusable_storage_key_file_is_reported_without_its_path(client, monkeypatch, tmp_path):
    missing = tmp_path / "private-config" / SENTINEL
    monkeypatch.setenv("MEDTWIN_STORAGE_KEY_FILE", str(missing))
    upload_store.reset()
    try:
        reply = client.get("/api/v1/system/readiness")
    finally:
        monkeypatch.delenv("MEDTWIN_STORAGE_KEY_FILE")
        upload_store.reset()
    assert reply.status_code == 200
    check = reply.json()["checks"]["storage_encryption"]
    assert check == {"ready": False, "error": "FileNotFoundError"}
    assert SENTINEL not in reply.text and "private-config" not in reply.text


def test_a_failing_model_registry_is_reported_by_type_only(client, monkeypatch):
    from app.routers import system

    def broken():
        raise RuntimeError(f"cannot read {SENTINEL}")

    monkeypatch.setattr(system, "list_models", broken)
    reply = client.get("/api/v1/system/readiness")
    assert reply.json()["checks"]["model_registry"] == {"ready": False, "error": "RuntimeError"}
    assert SENTINEL not in reply.text
