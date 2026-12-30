"""Encryption at rest: round trips, tamper detection, key handling and API integration.

All payloads are synthetic test fixtures."""

import hashlib
import io
import os
import secrets
from pathlib import Path

import pytest

from app.services import upload_store
from app.services.storage_crypto import (
    HEADER,
    KeyRing,
    StorageCryptoError,
    StorageKeyError,
    StorageLimitError,
    encrypt_file,
    encrypt_stream,
    generate_key,
    is_encrypted,
    key_id_for,
    load_keyring,
    plaintext_path,
    read_plaintext,
)
from tests.conftest import get_auth_headers

CHUNK = 64


def ring(*encoded: str) -> KeyRing:
    return load_keyring({"MEDTWIN_STORAGE_KEYS": ",".join(encoded)})


def sealed(tmp_path: Path, data: bytes, keys: KeyRing, name: str = "blob.bin") -> Path:
    plain = tmp_path / f"{name}.plain"
    plain.write_bytes(data)
    target = tmp_path / name
    encrypt_file(plain, target, keys, chunk_size=CHUNK)
    return target


@pytest.mark.parametrize("size", [0, 1, CHUNK - 1, CHUNK, CHUNK + 1, 3 * CHUNK + 5])
def test_round_trip_preserves_every_byte(tmp_path, size):
    keys = ring(generate_key())
    data = os.urandom(size)
    target = sealed(tmp_path, data, keys)
    assert is_encrypted(target)
    assert read_plaintext(target, keys) == data
    assert target.stat().st_size == HEADER.size + size + 16 * max(1, -(-size // CHUNK))


def corrupt(path: Path, offset: int) -> None:
    data = bytearray(path.read_bytes())
    data[offset] ^= 0x01
    path.write_bytes(bytes(data))


def test_any_modification_truncation_or_reordering_is_rejected(tmp_path):
    keys = ring(generate_key())
    data = os.urandom(3 * CHUNK + 5)
    for name, damage in {
        "body": lambda p: corrupt(p, HEADER.size + 10),
        "header-size": lambda p: corrupt(p, HEADER.size - 1),
        "header-nonce": lambda p: corrupt(p, 15),
        "tag": lambda p: corrupt(p, p.stat().st_size - 1),
        "truncated": lambda p: p.write_bytes(p.read_bytes()[:-20]),
        "appended": lambda p: p.write_bytes(p.read_bytes() + b"x"),
    }.items():
        target = sealed(tmp_path, data, keys, name=name)
        damage(target)
        with pytest.raises(StorageCryptoError):
            read_plaintext(target, keys)
    # Swapping two equal-length chunks breaks the position binding.
    target = sealed(tmp_path, data, keys, name="swapped")
    raw = bytearray(target.read_bytes())
    first = slice(HEADER.size, HEADER.size + CHUNK + 16)
    second = slice(HEADER.size + CHUNK + 16, HEADER.size + 2 * (CHUNK + 16))
    raw[first], raw[second] = raw[second], raw[first]
    target.write_bytes(bytes(raw))
    with pytest.raises(StorageCryptoError):
        read_plaintext(target, keys)


def test_unknown_key_and_missing_configuration_are_typed(tmp_path):
    target = sealed(tmp_path, b"fixture", ring(generate_key()))
    with pytest.raises(StorageKeyError):
        read_plaintext(target, ring(generate_key()))
    with pytest.raises(StorageKeyError):
        encrypt_stream(io.BytesIO(b"x"), io.BytesIO(), 1, KeyRing(keys={}, active_id=None))


def test_declared_plaintext_limit_refuses_before_ciphertext_read_or_decrypt(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    from app.services import storage_crypto
    keys=ring(generate_key())
    path=sealed(tmp_path,b'fictional',keys)
    raw=path.read_bytes();header=list(HEADER.unpack(raw[:HEADER.size]));header[-1]=2**64-1
    path.write_bytes(HEADER.pack(*header)+raw[HEADER.size:])
    reads=[]
    original_open=open
    @contextmanager
    def observed_open(*args,**kwargs):
        with original_open(*args,**kwargs) as handle:
            def read(size):reads.append(size);return handle.read(size)
            yield SimpleNamespace(read=read)
    def forbidden_decryption(*args,**kwargs):raise AssertionError('OVERSIZED_HEADER_MUST_REFUSE_BEFORE_DECRYPTION')
    monkeypatch.setattr(storage_crypto,'open',observed_open,raising=False)
    monkeypatch.setattr(storage_crypto,'AESGCM',forbidden_decryption)
    with pytest.raises(StorageLimitError):
        list(storage_crypto.iter_plaintext(path,keys,max_plaintext_bytes=25*1024**2))
    assert reads==[HEADER.size]


def test_legacy_plaintext_limit_never_yields_bytes_over_the_limit(tmp_path):
    from app.services.storage_crypto import iter_plaintext
    path=tmp_path/'fictional-legacy.txt';path.write_bytes(b'x'*129)
    seen=[]
    with pytest.raises(StorageLimitError):
        for block in iter_plaintext(path,KeyRing({},None),max_plaintext_bytes=64):seen.append(block)
    assert len(b''.join(seen))<=64


def test_rotation_keeps_old_files_readable_and_writes_with_the_new_key(tmp_path):
    old, new = generate_key(), generate_key()
    before = sealed(tmp_path, b"written before rotation", ring(old), "before")
    rotated = ring(new, old)
    assert read_plaintext(before, rotated) == b"written before rotation"
    after = sealed(tmp_path, b"written after rotation", rotated, "after")
    assert after.read_bytes()[6:14] == key_id_for(__import__("base64").b64decode(new))


def test_reencrypt_in_place_handles_legacy_and_rotated_files(tmp_path):
    from app.services.storage_crypto import file_key_id, reencrypt_in_place

    old, new = generate_key(), generate_key()
    legacy = tmp_path / "legacy.bin"
    legacy.write_bytes(os.urandom(3 * CHUNK + 7))
    legacy_bytes = legacy.read_bytes()
    rotated = sealed(tmp_path, os.urandom(2 * CHUNK), ring(old), "rotated.bin")
    rotated_bytes = read_plaintext(rotated, ring(old))
    keys = ring(new, old)
    reencrypt_in_place(legacy, keys, chunk_size=CHUNK)
    reencrypt_in_place(rotated, keys, chunk_size=CHUNK)
    assert file_key_id(legacy) == file_key_id(rotated) == keys.active_id
    assert read_plaintext(legacy, ring(new)) == legacy_bytes and read_plaintext(rotated, ring(new)) == rotated_bytes
    assert not list(tmp_path.glob("*.enc-part"))
    with pytest.raises(StorageKeyError):
        reencrypt_in_place(legacy, KeyRing(keys={}, active_id=None))


def test_storage_keys_cli_is_a_dry_run_unless_applied(tmp_path, monkeypatch, capsys):
    import importlib.util

    spec = importlib.util.spec_from_file_location("storage_keys", Path(__file__).resolve().parents[2] / "scripts" / "storage_keys.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    old, new = generate_key(), generate_key()
    (tmp_path / "a.png").write_bytes(b"legacy upload fixture")
    sealed(tmp_path, b"older key fixture", ring(old), "b.dcm")
    (tmp_path / "b.dcm.plain").unlink()  # the helper's plaintext source is not a stored upload
    (tmp_path / ".work").mkdir()
    (tmp_path / ".work" / "scratch.bin").write_bytes(b"never touched")
    monkeypatch.setenv("MEDTWIN_STORAGE_KEYS", f"{new},{old}")
    monkeypatch.delenv("MEDTWIN_STORAGE_KEY_FILE", raising=False)
    def snapshot():
        return {path.name: path.read_bytes() for path in tmp_path.iterdir() if path.is_file()}

    before = snapshot()
    assert cli.main(["rotate", "--upload-dir", str(tmp_path)]) == 0
    assert snapshot() == before, "dry run changes nothing"
    assert cli.main(["rotate", "--upload-dir", str(tmp_path), "--apply"]) == 0
    groups = cli.classify(cli.stored_files(tmp_path), ring(new, old))
    assert len(groups["active_key"]) == 2 and not groups["plaintext"] and not groups["other_known_key"]
    assert (tmp_path / ".work" / "scratch.bin").read_bytes() == b"never touched"
    assert "rewritten" in capsys.readouterr().out


def test_plaintext_copies_exist_only_inside_the_block(tmp_path):
    keys = ring(generate_key())
    target = sealed(tmp_path, b"volume fixture", keys, "scan.nii.gz")
    work = tmp_path / "work"
    with plaintext_path(target, keys, work) as plain:
        assert plain.name == "scan.nii.gz" and plain.read_bytes() == b"volume fixture"
    assert not any(work.iterdir())
    legacy = tmp_path / "legacy.txt"
    legacy.write_bytes(b"plaintext legacy upload")
    with plaintext_path(legacy, keys, work) as plain:
        assert plain == legacy


@pytest.fixture
def encrypted_storage(monkeypatch):
    monkeypatch.setenv("MEDTWIN_STORAGE_KEYS", generate_key())
    monkeypatch.setenv("MEDTWIN_STORAGE_ENCRYPTION", "required")
    upload_store.reset()
    yield
    upload_store.reset()


def test_uploads_are_encrypted_on_disk_and_every_reader_still_works(client, test_users, db_session, encrypted_storage):
    from app.models.entities import UploadedFile

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-ENCRYPTED"}, headers=headers).json()["id"]
    marker = f"FIXTURE-{secrets.token_hex(6)}"
    report = f"Synthetic test report {marker}. Creatinine 1.1 mg/dL. No evidence of pneumothorax.".encode()
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": ("enc.txt", report, "text/plain")},
                         data={"deidentified": "true"}, headers=headers).json()
    assert upload["is_associated"] is True, upload
    stored = Path(db_session.get(UploadedFile, upload["id"]).file_path)
    assert is_encrypted(stored)
    assert marker.encode() not in stored.read_bytes()
    job = client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=headers)
    assert job.status_code == 201, job.text
    measurements = client.get(f"/api/v1/cases/{case_id}/measurements", headers=headers).json()
    assert [m["name"] for m in measurements] == ["creatinine"]
    assert marker in client.get(f"/api/v1/uploads/{upload['id']}/text", headers=headers).json()["text"]
    assert client.get(f"/api/v1/uploads/{upload['id']}/content", headers=headers).content == report
    assert not any(upload_store.work_dir().glob("*/*")), "decrypted copies must not outlive the request"
    readiness = client.get("/api/v1/system/readiness").json()["checks"]["storage_encryption"]
    assert readiness["ready"] and readiness["encryption_active"] and readiness["mode"] == "required"


def test_encrypted_dicom_still_renders(client, test_users, encrypted_storage):
    from tests.test_medtwin2_capabilities import _dicom_bytes

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-ENC-DICOM"}, headers=headers).json()["id"]
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (f"{secrets.token_hex(4)}.dcm", _dicom_bytes(), "application/dicom")},
                         data={"deidentified": "true"}, headers=headers)
    assert upload.status_code == 201, upload.text
    rendered = client.get(f"/api/v1/uploads/{upload.json()['id']}/imaging/render", headers=headers)
    assert rendered.status_code == 200 and rendered.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_a_download_under_another_key_is_refused_with_the_error_contract_before_any_byte_is_sent(client, test_users, encrypted_storage, monkeypatch):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-ENC-OTHER-KEY"}, headers=headers).json()["id"]
    marker = f"FIXTURE-{secrets.token_hex(6)}"
    upload = client.post(f"/api/v1/cases/{case_id}/uploads",
                         files={"file": (f"{secrets.token_hex(4)}.txt", f"Synthetic test report {marker}.".encode(), "text/plain")},
                         data={"deidentified": "true"}, headers=headers)
    assert upload.status_code == 201, upload.text
    monkeypatch.setenv("MEDTWIN_STORAGE_KEYS", generate_key())
    upload_store.reset()
    old = client._transport.raise_server_exceptions
    client._transport.raise_server_exceptions = False
    try:
        response = client.get(f"/api/v1/uploads/{upload.json()['id']}/content", headers=headers)
    finally:
        client._transport.raise_server_exceptions = old
    assert response.status_code == 500, (response.status_code, response.headers.get("content-length"), len(response.content))
    assert set(response.json()) == {"error", "error_code", "message", "request_id"}
    assert response.json()["error_code"] == "INTERNAL_ERROR" and marker not in response.text
    assert response.json()["message"] == "The request could not be completed."


def _refused_before_any_byte(client, path, headers, marker):
    old = client._transport.raise_server_exceptions
    client._transport.raise_server_exceptions = False
    try:
        response = client.get(path, headers=headers)
    finally:
        client._transport.raise_server_exceptions = old
    assert response.status_code == 500, (response.status_code, response.headers.get("content-length"), len(response.content))
    assert set(response.json()) == {"error", "error_code", "message", "request_id"}
    assert response.json()["error_code"] == "INTERNAL_ERROR" and marker not in response.text
    assert response.json()["message"] == "The request could not be completed."


def _stored_upload(client, db_session, headers, content, name="enc.txt"):
    from app.models.entities import UploadedFile

    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": f"CASE-ENC-{secrets.token_hex(3)}"}, headers=headers).json()["id"]
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (name, content, "text/plain")},
                         data={"deidentified": "true"}, headers=headers)
    assert upload.status_code == 201, upload.text
    return case_id, upload.json()["id"], Path(db_session.get(UploadedFile, upload.json()["id"]).file_path)


def _flip(path: Path, offset: int) -> None:
    data = bytearray(path.read_bytes())
    data[offset] ^= 0x01
    path.write_bytes(bytes(data))


def test_a_later_damaged_chunk_is_refused_before_the_first_chunk_is_sent(client, test_users, db_session, encrypted_storage):
    """The first 1 MiB chunk is intact; only the second fails authentication. Nothing may be sent under a 200."""
    from app.services.storage_crypto import DEFAULT_CHUNK

    headers = get_auth_headers(test_users["clinician_a"])
    marker = f"FIXTURE-{secrets.token_hex(6)}"
    line = f"Synthetic test report line {marker}. No evidence of pneumothorax.\n".encode()
    content = line * (DEFAULT_CHUNK // len(line) + 200)
    assert DEFAULT_CHUNK < len(content) < 2 * DEFAULT_CHUNK
    _case, upload_id, stored = _stored_upload(client, db_session, headers, content)
    _flip(stored, HEADER.size + DEFAULT_CHUNK + 16 + 10)
    _refused_before_any_byte(client, f"/api/v1/uploads/{upload_id}/content", headers, marker)


def test_a_damaged_encryption_marker_is_not_served_as_a_legacy_plaintext_file(client, test_users, db_session, encrypted_storage):
    headers = get_auth_headers(test_users["clinician_a"])
    marker = f"FIXTURE-{secrets.token_hex(6)}"
    _case, upload_id, stored = _stored_upload(client, db_session, headers, f"Synthetic test report {marker}.".encode())
    _flip(stored, 0)
    assert not is_encrypted(stored)
    _refused_before_any_byte(client, f"/api/v1/uploads/{upload_id}/content", headers, marker)


def test_a_changed_legacy_plaintext_file_is_refused(client, test_users, db_session, monkeypatch):
    monkeypatch.delenv("MEDTWIN_STORAGE_KEYS", raising=False)
    monkeypatch.delenv("MEDTWIN_STORAGE_KEY_FILE", raising=False)
    monkeypatch.setenv("MEDTWIN_STORAGE_ENCRYPTION", "off")
    upload_store.reset()
    try:
        headers = get_auth_headers(test_users["clinician_a"])
        marker = f"FIXTURE-{secrets.token_hex(6)}"
        _case, upload_id, stored = _stored_upload(client, db_session, headers, f"Synthetic test report {marker}.".encode())
        assert not is_encrypted(stored)
        _flip(stored, 3)
        _refused_before_any_byte(client, f"/api/v1/uploads/{upload_id}/content", headers, marker)
    finally:
        upload_store.reset()


def _seal_into(path: Path, data: bytes) -> None:
    plain = path.with_name(f"{path.name}.plain")
    plain.write_bytes(data)
    encrypt_file(plain, path, upload_store.keyring())
    plain.unlink()


def test_a_verified_download_sends_the_bytes_it_checked_even_if_the_file_is_replaced_before_sending(managed_upload_dir, encrypted_storage):
    """A writer that replaces the stored object between the check and the send (key rotation and durable-copy fetches
    both use os.replace) must not change what is sent. The replacement is valid ciphertext under the same key and the
    same size, so a second read from the path would authenticate and serve it under the 200 already sent."""
    original, replacement = b"Synthetic fixture A. " * 4000, b"Synthetic fixture B. " * 4000
    target = managed_upload_dir / f"{secrets.token_hex(8)}.txt"
    _seal_into(target, original)
    body = upload_store.verified_stream(target, sha256=hashlib.sha256(original).hexdigest(), size=len(original))
    swap = managed_upload_dir / f"{target.name}.swap"
    _seal_into(swap, replacement)
    try:
        os.replace(swap, target)
    except PermissionError:  # Windows refuses to replace a file that is open; POSIX replaces the name, not the open file
        swap.unlink()
    assert b"".join(body) == original


def test_a_legacy_file_larger_than_its_record_is_refused_at_the_recorded_size(managed_upload_dir, monkeypatch):
    """A small upload whose stored file was replaced by a much larger one is refused once the recorded size is
    passed, not after reading and hashing the whole file."""
    monkeypatch.setenv("MEDTWIN_STORAGE_ENCRYPTION", "off")
    upload_store.reset()
    try:
        target = managed_upload_dir / f"{secrets.token_hex(8)}.txt"
        target.write_bytes(b"x" * (3 * 1024 * 1024))
        with pytest.raises(StorageLimitError):
            upload_store.verified_stream(target, sha256=hashlib.sha256(b"x" * 10).hexdigest(), size=10)
    finally:
        upload_store.reset()


def test_an_encrypted_file_declaring_more_than_its_record_is_refused_before_decryption(managed_upload_dir, encrypted_storage):
    target = managed_upload_dir / f"{secrets.token_hex(8)}.txt"
    _seal_into(target, b"Synthetic fixture. " * 50)
    with pytest.raises(StorageLimitError):
        upload_store.verified_stream(target, sha256=hashlib.sha256(b"Synthetic fixture. ").hexdigest(), size=19)


def _tracked_opens(monkeypatch) -> list:
    """Every file upload_store opens, so a test can check that each was closed."""
    handles = []

    def tracking_open(*args, **kwargs):
        handle = open(*args, **kwargs)  # noqa: SIM115 - returned to the code under test, which must close it
        handles.append(handle)
        return handle

    monkeypatch.setattr(upload_store, "open", tracking_open, raising=False)
    return handles


def test_a_verified_body_closed_before_it_is_read_releases_the_file(managed_upload_dir, encrypted_storage, monkeypatch):
    handles = _tracked_opens(monkeypatch)
    target = managed_upload_dir / f"{secrets.token_hex(8)}.txt"
    _seal_into(target, b"Synthetic fixture. ")
    body = upload_store.verified_stream(target, sha256=hashlib.sha256(b"Synthetic fixture. ").hexdigest(), size=19)
    body.close()
    assert handles and all(handle.closed for handle in handles)


@pytest.mark.private_workspace
def test_a_portal_download_whose_audit_record_fails_releases_the_checked_file(client, test_users, db_session, encrypted_storage, monkeypatch):
    from app.routers import portal
    from tests.test_patient_portal import _personal

    clinician = get_auth_headers(test_users["clinician_a"])
    patient = get_auth_headers(_personal(db_session, "portal_audit_patient"))
    case_id, upload_id, _stored = _stored_upload(client, db_session, clinician, b"Synthetic test report.")
    granted = client.post(f"/api/v1/cases/{case_id}/members", json={"username": "portal_audit_patient", "role": "PATIENT"}, headers=clinician)
    assert granted.status_code == 201, granted.text
    handles = _tracked_opens(monkeypatch)

    def failing_audit(**_):
        raise RuntimeError("synthetic audit failure")

    monkeypatch.setattr(portal, "log_audit_event", failing_audit)
    with pytest.raises(RuntimeError, match="synthetic audit failure"):
        client.get(f"/api/v1/portal/cases/{case_id}/documents/{upload_id}", headers=patient)
    assert handles and all(handle.closed for handle in handles)


def _unencodable_content_type(db_session, upload_id) -> None:
    """A stored media type outside Latin-1 cannot become a response header, so building the response fails."""
    from app.models.entities import UploadedFile

    db_session.get(UploadedFile, upload_id).mime_type = "text/plain; name=synthetic-☃"
    db_session.commit()


def test_a_download_whose_response_cannot_be_built_releases_the_checked_file(client, test_users, db_session, encrypted_storage, monkeypatch):
    clinician = get_auth_headers(test_users["clinician_a"])
    # Stored files are named by content, so unique bytes keep this file from being one stored under another test's key.
    _case_id, upload_id, _stored = _stored_upload(client, db_session, clinician, f"Synthetic test report {secrets.token_hex(4)}.".encode())
    _unencodable_content_type(db_session, upload_id)
    handles = _tracked_opens(monkeypatch)
    with pytest.raises(UnicodeEncodeError):
        client.get(f"/api/v1/uploads/{upload_id}/content", headers=clinician)
    assert handles and all(handle.closed for handle in handles)


@pytest.mark.private_workspace
def test_a_portal_download_whose_response_cannot_be_built_releases_the_checked_file(client, test_users, db_session, encrypted_storage, monkeypatch):
    from tests.test_patient_portal import _personal

    clinician = get_auth_headers(test_users["clinician_a"])
    patient = get_auth_headers(_personal(db_session, "portal_header_patient"))
    case_id, upload_id, _stored = _stored_upload(client, db_session, clinician, f"Synthetic test report {secrets.token_hex(4)}.".encode())
    granted = client.post(f"/api/v1/cases/{case_id}/members", json={"username": "portal_header_patient", "role": "PATIENT"}, headers=clinician)
    assert granted.status_code == 201, granted.text
    _unencodable_content_type(db_session, upload_id)
    handles = _tracked_opens(monkeypatch)
    with pytest.raises(UnicodeEncodeError):
        client.get(f"/api/v1/portal/cases/{case_id}/documents/{upload_id}", headers=patient)
    assert handles and all(handle.closed for handle in handles)


def test_an_empty_stored_upload_downloads_as_an_empty_body(managed_upload_dir, encrypted_storage):
    target = managed_upload_dir / f"{secrets.token_hex(8)}.txt"
    _seal_into(target, b"")
    assert b"".join(upload_store.verified_stream(target, sha256=hashlib.sha256(b"").hexdigest(), size=0)) == b""


@pytest.mark.private_workspace
def test_a_portal_download_under_another_key_is_refused_and_not_recorded_as_downloaded(client, test_users, db_session, encrypted_storage, monkeypatch):
    from app.models.entities import AuditEvent
    from tests.test_patient_portal import _personal

    clinician = get_auth_headers(test_users["clinician_a"])
    patient = get_auth_headers(_personal(db_session, "portal_key_patient"))
    marker = f"FIXTURE-{secrets.token_hex(6)}"
    case_id, upload_id, _stored = _stored_upload(client, db_session, clinician, f"Synthetic test report {marker}.".encode())
    granted = client.post(f"/api/v1/cases/{case_id}/members", json={"username": "portal_key_patient", "role": "PATIENT"}, headers=clinician)
    assert granted.status_code == 201, granted.text
    monkeypatch.setenv("MEDTWIN_STORAGE_KEYS", generate_key())
    upload_store.reset()
    _refused_before_any_byte(client, f"/api/v1/portal/cases/{case_id}/documents/{upload_id}", patient, marker)
    assert db_session.query(AuditEvent).filter(AuditEvent.action == "PORTAL_DOCUMENT_DOWNLOADED").count() == 0


def test_required_mode_without_a_key_refuses_to_store(client, test_users, monkeypatch):
    monkeypatch.delenv("MEDTWIN_STORAGE_KEYS", raising=False)
    monkeypatch.delenv("MEDTWIN_STORAGE_KEY_FILE", raising=False)
    monkeypatch.setenv("MEDTWIN_STORAGE_ENCRYPTION", "required")
    upload_store.reset()
    try:
        headers = get_auth_headers(test_users["clinician_a"])
        case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-NO-KEY"}, headers=headers).json()["id"]
        response = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (f"{secrets.token_hex(4)}.txt", b"fixture text", "text/plain")},
                               data={"deidentified": "true"}, headers=headers)
        assert response.status_code == 503
        readiness = client.get("/api/v1/system/readiness").json()
        assert readiness["ready"] is False and readiness["checks"]["storage_encryption"]["ready"] is False
    finally:
        upload_store.reset()
