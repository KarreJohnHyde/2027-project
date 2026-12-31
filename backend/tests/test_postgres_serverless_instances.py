"""Separate serverless instances that share one PostgreSQL database, one private object store and one signing key, as
the persistent Vercel configuration does (docs/deployment/VERCEL_SERVICES.md). Opt-in: set MEDTWIN_TEST_POSTGRES_URL
to an empty, disposable database.

Each instance is its own process. Like a Vercel Function instance, it keeps uploads under the same temporary path as
every other instance, but finds that path empty when it starts. A file-backed stand-in for vercel.blob.sync plays the
private Blob store, so no network service is used. Only the demo's fictional documents are stored."""

import json
import os
import secrets
import subprocess
import sys
import textwrap
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

POSTGRES_URL = os.getenv("MEDTWIN_TEST_POSTGRES_URL", "").strip()
needs_postgres = pytest.mark.skipif(not POSTGRES_URL, reason="MEDTWIN_TEST_POSTGRES_URL is not set")
BACKEND_DIR = Path(__file__).resolve().parents[1]

BLOB_STANDIN = textwrap.dedent(
    '''
    """File-backed stand-in for the parts of vercel.blob.sync that app.services.object_store uses. Tests only."""
    import os
    import types
    from pathlib import Path


    class BlobNotFoundError(Exception):
        pass


    def _path(pathname):
        return Path(os.environ["MEDTWIN_TEST_BLOB_DIR"]) / pathname


    def put_blob(pathname, body, *, access, allow_overwrite=False, **_):
        assert access == "private"
        target = _path(pathname)
        if target.exists() and not allow_overwrite:
            raise RuntimeError("pathname exists")
        target.parent.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part")
        partial.write_bytes(body.read() if hasattr(body, "read") else bytes(body))
        os.replace(partial, target)


    def get_blob(pathname, *, access):
        assert access == "private"
        target = _path(pathname)
        if not target.is_file():
            raise BlobNotFoundError(pathname)
        return types.SimpleNamespace(body=target.read_bytes())


    def delete_blob(pathname, **_):
        _path(pathname).unlink(missing_ok=True)
    '''
)

# One instance: reads its order from stdin (so no session token appears on a command line) and prints one JSON line.
# With MEDTWIN_TEST_BARRIER set, instances meet before their lifespans start (so their start-ups run together) and
# again inside them (so their lifespans demonstrably overlap).
INSTANCE = textwrap.dedent(
    """
    import hashlib
    import json
    import os
    import sys
    import time
    from pathlib import Path

    order = json.loads(sys.stdin.read())


    def meet(stage):
        barrier = os.environ.get("MEDTWIN_TEST_BARRIER")
        if not barrier:
            return
        root = Path(barrier)
        (root / f"{stage}-{os.environ['MEDTWIN_TEST_INSTANCE']}").write_text("")
        deadline = time.monotonic() + 120
        while len(list(root.glob(f"{stage}-*"))) < int(os.environ["MEDTWIN_TEST_PARTIES"]):
            if time.monotonic() > deadline:
                raise SystemExit(f"barrier {stage} timed out")
            time.sleep(0.02)


    from fastapi.testclient import TestClient

    from app import config
    from app.main import app

    web = {"X-MedTwin-Client": "web"}
    upload_dir = config.UPLOAD_DIR
    result = {"files_before": sum(1 for p in upload_dir.rglob("*") if p.is_file()) if upload_dir.is_dir() else 0, "calls": []}
    meet("start")
    # A deployed instance answers an unhandled error with the error contract's 500; an order that expects such
    # answers receives them instead of the test client re-raising the error.
    with TestClient(app, base_url="https://testserver", raise_server_exceptions=not order.get("answer_server_errors")) as client:
        meet("inside")
        cookie = order.get("cookie")
        if order.get("guest"):
            reply = client.post("/api/v1/auth/guest", headers=web)
            assert reply.status_code == 201, reply.text
            cookie = reply.cookies.get("medtwin_session")
            result.update(cookie=cookie, user_id=reply.json()["user"]["id"], case_id=reply.json()["case_id"])
        headers = {**web, "Cookie": f"medtwin_session={cookie}"} if cookie else web
        if order.get("session"):
            reply = client.get("/api/v1/auth/session", headers=headers)
            result["session"] = [reply.status_code, reply.json()["user"]["id"] if reply.status_code == 200 else None]
        if order.get("uploads"):
            case_id = result.get("case_id", order.get("case_id"))
            listing = client.get(f"/api/v1/cases/{case_id}/uploads", headers=headers)
            assert listing.status_code == 200, listing.text
            result["uploads"] = {}
            for upload in listing.json():
                content = client.get(f"/api/v1/uploads/{upload['id']}/content", headers=headers)
                result["uploads"][str(upload["id"])] = [content.status_code, hashlib.sha256(content.content).hexdigest()]
                if content.status_code != 200:
                    result.setdefault("upload_refusals", []).append(content.json())
        if order.get("drop_connections"):
            # The database ends every connection this instance holds, as a hosted database does on a restart or an
            # idle timeout. A separately named connection does it, so it does not end itself.
            from sqlalchemy import create_engine, text
            from sqlalchemy.engine import make_url
            from sqlalchemy.pool import NullPool

            url = make_url(os.environ["DATABASE_URL"])
            name = url.query["application_name"]
            killer = create_engine(url.update_query_dict({"application_name": name + "_killer"}), poolclass=NullPool)
            with killer.connect() as connection:
                result["terminated"] = connection.execute(text(
                    "SELECT count(*) FILTER (WHERE pg_terminate_backend(pid)) FROM pg_stat_activity "
                    "WHERE application_name = :name"), {"name": name}).scalar()
            killer.dispose()
            reply = client.get("/api/v1/auth/session", headers=headers)
            result["session_after_drop"] = [reply.status_code, reply.json()["user"]["id"] if reply.status_code == 200 else None]
        if order.get("exhaust_pool"):
            # Other work holds every connection the instance's pool may open; a request then waits for the pool's
            # timeout. Once the connections are returned, the instance serves again.
            from app.database import engine

            pool = engine.pool
            result["pool"] = {"size": pool.size(), "max_overflow": pool._max_overflow, "timeout": pool.timeout()}
            held = [engine.connect() for _ in range(pool.size() + pool._max_overflow)]
            started = time.monotonic()
            reply = client.get("/api/v1/auth/session", headers=headers)
            result["exhausted"] = {"status": reply.status_code, "seconds": round(time.monotonic() - started, 1),
                                   "body": reply.json() if reply.headers.get("content-type", "").startswith("application/json") else reply.text}
            for connection in held:
                connection.close()
            reply = client.get("/api/v1/auth/session", headers=headers)
            result["session_after_release"] = [reply.status_code, reply.json()["user"]["id"] if reply.status_code == 200 else None]
        for method, path in order.get("calls", []):
            result["calls"].append(client.request(method, path, headers=headers).status_code)
        checks = client.get("/api/v1/system/readiness").json()["checks"]
        result["readiness"] = {name: checks[name] for name in ("database", "migrations", "upload_storage")}
    print(json.dumps(result))
    """
)


def _environment(tmp_path: Path, database_url: str) -> dict:
    """What every instance shares: the database, the signing key, the storage key and the object store."""
    from app.services.storage_crypto import generate_key

    package = tmp_path / "standin" / "vercel" / "blob"
    package.mkdir(parents=True)
    (package.parent / "__init__.py").write_text("")
    (package / "__init__.py").write_text("")
    (package / "sync.py").write_text(BLOB_STANDIN)
    (tmp_path / "blob").mkdir()
    return {**os.environ, "ENVIRONMENT": "test", "DATABASE_URL": database_url, "SECRET_KEY": secrets.token_urlsafe(48),
            "MEDTWIN_STORAGE_KEYS": generate_key(), "MEDTWIN_STORAGE_ENCRYPTION": "required",
            "BLOB_READ_WRITE_TOKEN": "test-only-token", "MEDTWIN_TEST_BLOB_DIR": str(tmp_path / "blob"),
            "UPLOAD_DIR": str(tmp_path / "uploads"), "MEDTWIN_JOB_EXECUTION": "inline",
            "PYTHONPATH": os.pathsep.join(filter(None, [str(tmp_path / "standin"), os.environ.get("PYTHONPATH", "")]))}


def _instance(env: dict, order: dict) -> dict:
    completed = subprocess.run([sys.executable, "-c", INSTANCE], cwd=BACKEND_DIR, env=env, input=json.dumps(order),
                               capture_output=True, text=True, timeout=300, check=False)
    assert completed.returncode == 0, completed.stderr[-3000:]
    return json.loads(completed.stdout.strip().splitlines()[-1])


def _new_instance(tmp_path: Path, label: str) -> None:
    """The next instance starts with an empty temporary directory at the same path."""
    uploads = tmp_path / "uploads"
    if uploads.exists():
        uploads.rename(tmp_path / f"{label}-files")


def _schema_url(base_url: str, schema: str) -> str:
    """base_url with schema first on the search path and the connections named after it. Startup options already in
    base_url are kept and an existing application_name is replaced, so no query key appears twice."""
    from sqlalchemy.engine import make_url

    url = make_url(base_url)
    existing = url.query.get("options", ())
    options = " ".join([*((existing,) if isinstance(existing, str) else existing), f"-csearch_path={schema}"])
    return url.update_query_dict({"options": options, "application_name": schema}).render_as_string(hide_password=False)


def test_a_schema_url_keeps_existing_startup_options_and_names_its_connections_once():
    from sqlalchemy.engine import make_url

    url = make_url(_schema_url("postgresql+psycopg://user:secret@127.0.0.1:5432/db"
                               "?options=-cstatement_timeout%3D30000&application_name=other", "live01_x"))
    assert url.query["options"] == "-cstatement_timeout=30000 -csearch_path=live01_x"
    assert url.query["application_name"] == "live01_x"
    assert (url.username, url.password, url.host, url.port, url.database) == ("user", "secret", "127.0.0.1", 5432, "db")
    plain = make_url(_schema_url("postgresql+psycopg://user@localhost/db", "live01_y"))
    assert dict(plain.query) == {"options": "-csearch_path=live01_y", "application_name": "live01_y"}


@pytest.fixture
def database_url():
    """An empty schema of the disposable database for one test, named by the test's connections and dropped with
    everything in it afterwards, so no guest, case, session or upload row outlives the test."""
    from sqlalchemy import create_engine, text

    schema = f"live01_{secrets.token_hex(4)}"
    admin = create_engine(POSTGRES_URL)
    try:
        with admin.begin() as connection:
            connection.execute(text(f"CREATE SCHEMA {schema}"))
        yield _schema_url(POSTGRES_URL, schema)
    finally:
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {schema} CASCADE"))
        admin.dispose()


def _original_uploads(database_url: str, case_id: int) -> list[Path]:
    """The stored originals of a case's uploads, as recorded in the database (derived caches are not mirrored)."""
    from sqlalchemy import create_engine, text

    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            return [Path(path) for (path,) in connection.execute(
                text("SELECT file_path FROM uploaded_files WHERE case_id = :case ORDER BY id"), {"case": case_id})]
    finally:
        engine.dispose()


@needs_postgres
def test_a_guest_session_and_its_documents_move_to_another_instance(tmp_path, database_url):
    from app.services.storage_crypto import is_encrypted

    env = _environment(tmp_path, database_url)
    first = _instance(env, {"guest": True, "session": True, "uploads": True})
    assert first["session"] == [200, first["user_id"]]
    assert len(first["uploads"]) == 3 and all(status == 200 for status, _ in first["uploads"].values())
    originals = _original_uploads(database_url, first["case_id"])
    assert len(originals) == 3
    for path in originals:  # every original is encrypted and has a durable copy with the same bytes
        copy = tmp_path / "blob" / "uploads" / path.name
        assert path.parent == tmp_path / "uploads" and is_encrypted(path) and copy.read_bytes() == path.read_bytes()
    _new_instance(tmp_path, "first")
    second = _instance(env, {"cookie": first["cookie"], "case_id": first["case_id"], "session": True, "uploads": True})
    assert second["files_before"] == 0
    assert second["session"] == [200, first["user_id"]]
    assert second["uploads"] == first["uploads"]
    assert second["readiness"]["upload_storage"]["durable_copies"] == "OBJECT_STORE"
    assert second["readiness"]["database"]["ready"] and second["readiness"]["migrations"]["ready"]


@needs_postgres
def test_a_guest_cannot_open_another_guests_case_from_another_instance(tmp_path, database_url):
    env = _environment(tmp_path, database_url)
    first = _instance(env, {"guest": True, "uploads": True})
    upload_id = next(iter(first["uploads"]))
    _new_instance(tmp_path, "first")
    other = _instance(env, {"guest": True, "calls": [["GET", f"/api/v1/cases/{first['case_id']}/uploads"],
                                                    ["GET", f"/api/v1/uploads/{upload_id}/content"]]})
    assert other["user_id"] != first["user_id"]
    assert other["calls"] == [403, 403]


@needs_postgres
def test_signing_out_or_expiry_on_one_instance_ends_the_session_on_another(tmp_path, database_url):
    from app.services.browser_sessions import digest
    from sqlalchemy import create_engine, text

    env = _environment(tmp_path, database_url)
    signed_out = _instance(env, {"guest": True, "calls": [["POST", "/api/v1/auth/logout"]]})
    assert signed_out["calls"] == [204]
    expired = _instance(env, {"guest": True, "session": True})
    assert expired["session"] == [200, expired["user_id"]]
    engine = create_engine(database_url)
    try:
        with engine.begin() as connection:
            moved = connection.execute(text("UPDATE browser_sessions SET expires_at = :past WHERE token_hash = :token"),
                                       {"past": datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1),
                                        "token": digest(expired["cookie"])})
            assert moved.rowcount == 1
    finally:
        engine.dispose()
    _new_instance(tmp_path, "first")
    for session in (signed_out, expired):
        later = _instance(env, {"cookie": session["cookie"], "session": True})
        assert later["session"] == [401, None]


@needs_postgres
def test_instances_starting_together_on_an_empty_database_wait_for_one_schema_creation(tmp_path, database_url):
    """Two instances enter their lifespans at the same moment on an empty schema. One creates the schema and runs the
    migrations while the other waits on the start-up advisory lock; both then serve requests at the same time."""
    import threading

    from app.database import SCHEMA_LOCK_KEY
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import make_url

    name = make_url(database_url).query["application_name"]  # names only this test's connections
    env = _environment(tmp_path, database_url)
    barrier = tmp_path / "barrier"
    barrier.mkdir()
    waiting, finished = [0], threading.Event()
    observer = create_engine(POSTGRES_URL)

    def watch_schema_lock():  # the most of this test's instances seen waiting for the lock at once
        with observer.connect() as connection:
            while not finished.is_set():
                count = connection.execute(text(
                    "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE l.locktype = 'advisory' "
                    "AND NOT l.granted AND l.classid = 0 AND l.objid = :key AND a.application_name = :name"),
                    {"key": SCHEMA_LOCK_KEY, "name": name}).scalar()
                waiting[0] = max(waiting[0], count)
                connection.rollback()
                finished.wait(0.01)

    watcher = threading.Thread(target=watch_schema_lock, daemon=True)
    watcher.start()
    processes = []
    try:
        for number in (1, 2):  # output goes to files, so no pipe is read after its stdin is closed
            with open(tmp_path / f"instance-{number}.out", "w") as stdout, open(tmp_path / f"instance-{number}.err", "w") as stderr:
                processes.append(subprocess.Popen(
                    [sys.executable, "-c", INSTANCE], cwd=BACKEND_DIR, stdin=subprocess.PIPE, stdout=stdout, stderr=stderr, text=True,
                    env={**env, "UPLOAD_DIR": str(tmp_path / f"instance-{number}"), "MEDTWIN_TEST_BARRIER": str(barrier),
                         "MEDTWIN_TEST_INSTANCE": str(number), "MEDTWIN_TEST_PARTIES": "2"}))
        for process in processes:  # both orders are delivered before either instance is awaited
            process.stdin.write("{}")
            process.stdin.close()
        for process in processes:
            process.wait(timeout=300)
        finished.set()
        watcher.join(timeout=10)
        for number, process in enumerate(processes, 1):
            assert process.returncode == 0, (tmp_path / f"instance-{number}.err").read_text()[-3000:]
            checks = json.loads((tmp_path / f"instance-{number}.out").read_text().strip().splitlines()[-1])["readiness"]
            assert checks["database"]["ready"] and checks["migrations"]["ready"]
        assert waiting[0] >= 1, "neither instance was seen waiting for the schema lock"
        assert sorted(path.name for path in barrier.iterdir()) == ["inside-1", "inside-2", "start-1", "start-2"]
        engine = create_engine(database_url)
        try:
            with engine.connect() as connection:
                versions = connection.execute(text("SELECT version FROM schema_migrations")).scalars().all()
        finally:
            engine.dispose()
        assert versions and len(versions) == len(set(versions))
    finally:
        finished.set()
        for process in processes:  # a stalled instance never outlives the test or races the schema's removal
            if process.poll() is None:
                process.kill()
            process.wait(timeout=60)
        watcher.join(timeout=10)
        observer.dispose()


@needs_postgres
def test_an_instance_keeps_serving_after_the_database_ends_its_connections(tmp_path, database_url):
    env = _environment(tmp_path, database_url)
    result = _instance(env, {"guest": True, "session": True, "drop_connections": True})
    assert result["session"] == [200, result["user_id"]]
    assert result["terminated"] >= 1, "the instance held no pooled connection to end"
    assert result["session_after_drop"] == [200, result["user_id"]]
    assert result["readiness"]["database"]["ready"]


def _assert_refused_without_bytes(instance: dict, expected: dict) -> None:
    """Every document was refused with the generic error contract: no key id, path, exception text or document byte."""
    assert instance["uploads"].keys() == expected.keys()
    for upload_id, (status, digest) in instance["uploads"].items():
        assert status == 500 and digest != expected[upload_id][1]
    assert len(instance["upload_refusals"]) == len(expected)
    for refusal in instance["upload_refusals"]:
        _assert_generic_error(refusal)


def _assert_generic_error(body: dict) -> None:
    """The error contract's 500 body, word for word apart from the request id."""
    assert set(body) == {"error", "error_code", "message", "request_id"}, body
    assert (body["error"], body["error_code"], body["message"]) == (
        "InternalServerError", "INTERNAL_ERROR", "The request could not be completed."), body


@needs_postgres
def test_an_instance_with_another_storage_key_releases_no_bytes_and_the_right_key_serves_them_again(tmp_path, database_url):
    from app.services.storage_crypto import generate_key, is_encrypted

    env = _environment(tmp_path, database_url)
    first = _instance(env, {"guest": True, "uploads": True})
    assert len(first["uploads"]) == 3 and all(status == 200 for status, _ in first["uploads"].values())
    _new_instance(tmp_path, "first")
    other = _instance({**env, "MEDTWIN_STORAGE_KEYS": generate_key()},
                      {"cookie": first["cookie"], "case_id": first["case_id"], "uploads": True, "answer_server_errors": True})
    _assert_refused_without_bytes(other, first["uploads"])
    restored = [path for path in (tmp_path / "uploads").rglob("*") if path.is_file()] if (tmp_path / "uploads").exists() else []
    assert all(is_encrypted(path) for path in restored)  # nothing this instance wrote is plaintext
    _new_instance(tmp_path, "other")
    again = _instance(env, {"cookie": first["cookie"], "case_id": first["case_id"], "uploads": True})
    assert again["uploads"] == first["uploads"]  # the failed reads changed nothing; the right key serves every byte


@needs_postgres
def test_a_damaged_durable_copy_is_refused_without_bytes_on_an_instance_that_restores_it(tmp_path, database_url):
    from app.services.storage_crypto import HEADER

    env = _environment(tmp_path, database_url)
    first = _instance(env, {"guest": True, "uploads": True})
    copies = [tmp_path / "blob" / "uploads" / path.name for path in _original_uploads(database_url, first["case_id"])]
    assert len(copies) == 3
    for copy in copies:  # one changed bit in the first encrypted chunk of each durable copy
        data = bytearray(copy.read_bytes())
        data[HEADER.size + 5] ^= 0x01
        copy.write_bytes(bytes(data))
    _new_instance(tmp_path, "first")
    restoring = _instance(env, {"cookie": first["cookie"], "case_id": first["case_id"], "uploads": True,
                                "answer_server_errors": True})
    assert restoring["files_before"] == 0
    _assert_refused_without_bytes(restoring, first["uploads"])


@needs_postgres
def test_an_instance_whose_connection_pool_is_exhausted_answers_with_the_error_contract_and_recovers(tmp_path, database_url):
    env = _environment(tmp_path, database_url)
    result = _instance(env, {"guest": True, "exhaust_pool": True, "answer_server_errors": True})
    assert result["pool"] == {"size": 5, "max_overflow": 10, "timeout": 30.0}  # 15 connections per instance
    exhausted = result["exhausted"]
    assert exhausted["status"] == 500 and exhausted["seconds"] >= 29, exhausted
    _assert_generic_error(exhausted["body"])
    assert result["session_after_release"] == [200, result["user_id"]]


@needs_postgres
def test_an_instance_with_a_malformed_storage_key_stores_no_document_and_opens_no_session(tmp_path, database_url):
    """No file, durable copy, upload row or browser session. The guest account and its empty case are committed before
    the first document is stored (guest_demo.create_guest_demo), so they remain; no session can reach them."""
    import base64

    from sqlalchemy import create_engine, text

    env = {**_environment(tmp_path, database_url), "MEDTWIN_STORAGE_KEYS": base64.b64encode(b"sixteen byte key").decode()}
    completed = subprocess.run([sys.executable, "-c", INSTANCE], cwd=BACKEND_DIR, env=env,
                               input=json.dumps({"calls": [["POST", "/api/v1/auth/guest"]]}),
                               capture_output=True, text=True, timeout=300, check=False)
    stored = [path for path in (tmp_path / "uploads").rglob("*") if path.is_file()] if (tmp_path / "uploads").exists() else []
    assert stored == [] and list((tmp_path / "blob").rglob("*")) == []
    engine = create_engine(database_url)
    try:
        with engine.connect() as connection:
            for table in ("uploaded_files", "browser_sessions"):
                if connection.execute(text("SELECT to_regclass(:table)"), {"table": table}).scalar() is not None:
                    assert connection.execute(text(f"SELECT count(*) FROM {table}")).scalar() == 0, table
    finally:
        engine.dispose()
    if completed.returncode == 0:
        result = json.loads(completed.stdout.strip().splitlines()[-1])
        assert result["calls"] == [500] and not result["readiness"]["upload_storage"]["ready"]
    else:
        assert "Storage keys must be 32 bytes" in completed.stderr
