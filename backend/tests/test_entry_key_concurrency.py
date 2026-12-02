"""Concurrent first requests with one Idempotency-Key open one account. The database's unique (kind, key_hash)
constraint on entry_keys decides, not a lock in one process, so this holds for threads, separate connections and
separate backend processes. Every database here is disposable: a temporary SQLite file, or a throwaway schema in the
empty PostgreSQL database named by MEDTWIN_TEST_POSTGRES_URL. Synthetic accounts only."""

import json
import os
import secrets
import subprocess
import sys
import textwrap
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, inspect, make_url, text, update
from sqlalchemy.orm import sessionmaker

from app.database import Base, build_engine, get_db
from app.main import app
from app.migrations import MIGRATIONS, MigrationApprovalRequired, require_approved_migrations, run_migrations
from app.models.entities import (
    BrowserSession,
    EntryKey,
    User,
    UserRole,
    VerificationStatus,
)
from app.services import browser_sessions

POSTGRES_URL = os.getenv("MEDTWIN_TEST_POSTGRES_URL", "").strip()
BACKEND_DIR = Path(__file__).resolve().parents[1]
WEB = {browser_sessions.CLIENT_HEADER: "web"}
ENTRY_MIGRATION = "2026_11_28_001_entry_keys"


@pytest.fixture(params=["sqlite", "postgresql"])
def database_url(request, tmp_path):
    """An empty disposable database URL; the PostgreSQL variant gets its own schema, dropped afterwards."""
    if request.param == "sqlite":
        yield f"sqlite:///{(tmp_path / 'entry-keys.db').as_posix()}"
        return
    if not POSTGRES_URL:
        pytest.skip("MEDTWIN_TEST_POSTGRES_URL is not set")
    schema = f"entry_keys_{secrets.token_hex(4)}"
    admin = create_engine(POSTGRES_URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        yield make_url(POSTGRES_URL).update_query_dict({"options": f"-csearch_path={schema}"}).render_as_string(hide_password=False)
    finally:
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.fixture
def engine(database_url):
    engine = build_engine(database_url, "off", None)  # the production engine settings for this dialect
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


def _together(count, work):
    """Run work(index) in ``count`` threads released at the same instant; each thread has its own session."""
    barrier = threading.Barrier(count)

    def run(index):
        barrier.wait(timeout=30)
        return work(index)

    with ThreadPoolExecutor(max_workers=count) as pool:
        return list(pool.map(run, range(count)))


def _claim(engine, key, kind="VISITOR"):
    db = sessionmaker(bind=engine)()
    try:
        owns, row = browser_sessions.claim_entry_key(db, key, kind)
        return owns, row.id, row.user_id
    finally:
        db.close()


def _user(db, name):
    user = User(username=name, email=f"{name}@visitor.invalid", hashed_password="not-a-password", full_name="Synthetic visitor",
                role=UserRole.PUBLIC, verification_status=VerificationStatus.UNVERIFIED, is_active=True, is_visitor=True)
    db.add(user)
    db.flush()
    return user


@pytest.mark.parametrize("count", [2, 8])
def test_simultaneous_claims_with_one_key_have_exactly_one_owner(engine, count):
    results = _together(count, lambda _: _claim(engine, "same-key-0001"))
    assert sum(owns for owns, _, _ in results) == 1
    assert len({row_id for _, row_id, _ in results}) == 1  # every request sees the same claim
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM entry_keys")).scalar() == 1


def test_different_keys_and_the_entry_and_demo_kinds_are_independent(engine):
    results = _together(6, lambda index: _claim(engine, f"key-{index // 2}", "VISITOR" if index % 2 == 0 else "GUEST"))
    assert all(owns for owns, _, _ in results)  # three keys x two kinds: six independent claims
    assert len({row_id for _, row_id, _ in results}) == 6


@pytest.mark.parametrize("bound, age, taken_over", [
    (True, browser_sessions.ENTRY_KEY_WINDOW + timedelta(minutes=1), True),  # expired: a new account, never the old one
    (False, browser_sessions.PENDING_STALE_AFTER + timedelta(minutes=1), True),  # its request died: one retry takes over
    (False, timedelta(minutes=1), False),  # its request may still be running: nobody takes over
])
def test_an_expired_or_abandoned_claim_is_taken_over_by_exactly_one_request(engine, bound, age, taken_over):
    db = sessionmaker(bind=engine)()
    earlier = _user(db, "visitor-earlier") if bound else None
    db.add(EntryKey(kind="VISITOR", key_hash=browser_sessions.digest("aged-key-0001"), user_id=earlier.id if earlier else None,
                    created_at=browser_sessions._now() - age))
    db.commit()
    db.close()
    results = _together(6, lambda _: _claim(engine, "aged-key-0001"))
    assert sum(owns for owns, _, _ in results) == (1 if taken_over else 0)
    if taken_over:  # the losers see the new, still pending claim, so none of them can reopen the old account
        assert {user_id for _, _, user_id in results} == {None}


def test_a_released_claim_leaves_nothing_and_a_bound_claim_is_never_released(engine):
    db = sessionmaker(bind=engine)()
    owns, claim = browser_sessions.claim_entry_key(db, "release-key-0001", "VISITOR")
    assert owns
    browser_sessions.release_entry_key(db, claim)  # the account could not be created
    assert db.query(EntryKey).count() == 0
    owns, claim = browser_sessions.claim_entry_key(db, "release-key-0001", "VISITOR")
    assert owns  # a retry after a failure creates the account as before
    browser_sessions.bind_entry_key(db, claim, _user(db, "visitor-bound"))
    db.commit()
    browser_sessions.release_entry_key(db, claim)
    assert db.query(EntryKey).one().user_id is not None
    db.close()


def test_a_request_whose_claim_was_taken_over_keeps_no_account_and_frees_nothing(engine):
    """A request that ran past PENDING_STALE_AFTER: a retry took its claim over, so the slow request's binding is
    refused (its account is rolled back) and its release leaves the retry's claim alone."""
    factory = sessionmaker(bind=engine)
    slow, retry = factory(), factory()
    owns, claim = browser_sessions.claim_entry_key(slow, "slow-key-0001", "VISITOR")
    aged = claim.created_at - browser_sessions.PENDING_STALE_AFTER - timedelta(minutes=1)
    slow.execute(update(EntryKey).where(EntryKey.id == claim.id).values(created_at=aged))
    slow.commit()
    claim = browser_sessions.EntryClaim(claim.id, aged, None)  # what the slow request holds
    taken, fresh = browser_sessions.claim_entry_key(retry, "slow-key-0001", "VISITOR")
    assert owns and taken and fresh.id == claim.id and fresh.created_at != aged
    with pytest.raises(browser_sessions.EntryKeyTakenOver):
        browser_sessions.bind_entry_key(slow, claim, _user(slow, "visitor-slow"))
    browser_sessions.release_entry_key(slow, claim)
    assert slow.query(User).count() == 0  # the slow request's account was rolled back
    assert slow.query(EntryKey).one().user_id is None  # the retry's claim survives the slow request's release
    browser_sessions.bind_entry_key(retry, fresh, _user(retry, "visitor-retry"))
    retry.commit()
    assert slow.query(EntryKey).one().user_id == slow.query(User).one().id
    slow.close()
    retry.close()


@pytest.fixture
def api(engine, monkeypatch):
    """The API with one session per request on the disposable database, so concurrent requests really overlap."""
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")  # the demo's analyses stay queued: no background work here
    factory = sessionmaker(bind=engine, autoflush=False)

    def per_request():
        db = factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = per_request
    try:
        with TestClient(app, raise_server_exceptions=False) as client:  # a server error is asserted as a 500
            yield client
    finally:
        app.dependency_overrides.pop(get_db, None)


def _post(client, path, key):
    body = {"json": {"name": "Synthetic visitor", "role": "researcher"}} if path.endswith("enter") else {}
    reply = client.post(path, headers={**WEB, "Idempotency-Key": key}, **body)
    return reply.status_code, reply.json().get("user", {}).get("id") if reply.status_code == 201 else None, \
        browser_sessions.COOKIE_NAME in reply.cookies


@pytest.mark.parametrize("path, flag", [("/api/v1/auth/enter", "is_visitor"), ("/api/v1/auth/guest", "is_guest")])
def test_simultaneous_entry_and_demo_requests_with_one_key_open_one_account(api, engine, path, flag):
    results = _together(5, lambda _: _post(api, path, "burst-key-0001"))
    opened = {user_id for status, user_id, _ in results if status == 201}
    # A request that arrives while the first is still creating the account is told to retry (409), with no cookie.
    assert all(status in (201, 409) for status, _, _ in results) and len(opened) == 1
    assert all(cookie == (status == 201) for status, _, cookie in results)
    with engine.connect() as connection:
        assert connection.execute(text(f"SELECT COUNT(*) FROM users WHERE {flag}")).scalar() == 1
        assert connection.execute(text("SELECT COUNT(*) FROM cases")).scalar() == (1 if flag == "is_guest" else 0)
        assert connection.execute(text("SELECT user_id FROM entry_keys")).scalars().all() == list(opened)
    status, user_id, _ = _post(api, path, "burst-key-0001")  # an ordinary retry afterwards reopens that account
    assert status == 201 and {user_id} == opened


def test_simultaneous_entries_with_different_keys_open_separate_accounts(api, engine):
    results = _together(4, lambda index: _post(api, "/api/v1/auth/enter", f"own-key-{index}"))
    assert [status for status, _, _ in results] == [201] * 4 and len({user_id for _, user_id, _ in results}) == 4


def test_a_failed_demo_creation_leaves_no_claim_account_or_case(api, engine, monkeypatch):
    from app.routers import auth as auth_router

    original = auth_router.create_guest_demo

    async def fails(db, defer_analysis=False, entry_claim=None):
        raise RuntimeError("synthetic failure before the demo account exists")

    monkeypatch.setattr(auth_router, "create_guest_demo", fails)
    status, _, cookie = _post(api, "/api/v1/auth/guest", "failing-key-0001")
    assert status == 500 and not cookie
    with engine.connect() as connection:
        for table in ("entry_keys", "users", "cases", "browser_sessions"):
            assert connection.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar() == 0, table
    monkeypatch.setattr(auth_router, "create_guest_demo", original)
    status, user_id, cookie = _post(api, "/api/v1/auth/guest", "failing-key-0001")
    assert status == 201 and user_id and cookie  # the retry creates the demo


def test_an_entry_whose_key_was_taken_over_answers_409_and_keeps_no_visitor(api, engine, monkeypatch):
    def taken_over(db, claim, user):
        raise browser_sessions.EntryKeyTakenOver("synthetic takeover")

    monkeypatch.setattr(browser_sessions, "bind_entry_key", taken_over)
    status, _, cookie = _post(api, "/api/v1/auth/enter", "taken-key-0001")
    assert status == 409 and not cookie
    with engine.connect() as connection:
        assert connection.execute(text("SELECT COUNT(*) FROM users")).scalar() == 0


WORKER = textwrap.dedent(
    """
    import json, sys, time
    from pathlib import Path
    from sqlalchemy.orm import sessionmaker
    from app.database import engine
    from app.services import browser_sessions

    ready, go = Path(sys.argv[1]), Path(sys.argv[2])
    db = sessionmaker(bind=engine)()
    ready.touch()
    deadline = time.monotonic() + 120
    while not go.exists() and time.monotonic() < deadline:
        time.sleep(0.002)
    owns, row = browser_sessions.claim_entry_key(db, "process-key-0001", "VISITOR")
    print(json.dumps({"owns": owns, "id": row.id}))
    """
)


def test_separate_backend_processes_claiming_one_key_have_exactly_one_owner(database_url, engine, tmp_path):
    """Like several API workers: separate processes, connections and connection pools share only the database."""
    env = {**os.environ, "ENVIRONMENT": "test", "DATABASE_URL": database_url, "DEV_SEED_ENABLED": "false",
           "UPLOAD_DIR": str(tmp_path / "uploads"), "MEDTWIN_STORAGE_ENCRYPTION": "off", "MEDTWIN_DB_ENCRYPTION": "off"}
    go = tmp_path / "go"
    ready = [tmp_path / f"ready-{index}" for index in range(3)]
    workers = [subprocess.Popen([sys.executable, "-c", WORKER, str(marker), str(go)], cwd=BACKEND_DIR, env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for marker in ready]
    try:
        deadline = time.monotonic() + 120
        while not all(marker.exists() for marker in ready) and time.monotonic() < deadline:
            time.sleep(0.05)
        assert all(marker.exists() for marker in ready), "a worker process did not start"
        go.touch()
        outputs = [worker.communicate(timeout=120) for worker in workers]
    finally:
        for worker in workers:
            if worker.poll() is None:
                worker.kill()
    results = [json.loads(out.strip().splitlines()[-1]) for out, err in outputs]
    assert sum(result["owns"] for result in results) == 1 and len({result["id"] for result in results}) == 1


# --- the migration that introduces entry_keys -------------------------------------------------------------------


@pytest.fixture
def legacy_engine(database_url):
    """A database as it was before 2026_11_28_001: every earlier migration recorded, no entry_keys table, and entry
    keys recorded on sessions, including a duplicate visitor left by a concurrent race under the old code."""
    engine = build_engine(database_url, "off", None)
    Base.metadata.create_all(engine, tables=[table for table in Base.metadata.sorted_tables if table.name != "entry_keys"])
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (version VARCHAR(64) PRIMARY KEY, applied_at VARCHAR(40) NOT NULL)"))
        for version, _ in MIGRATIONS:
            if version != ENTRY_MIGRATION:
                connection.execute(text("INSERT INTO schema_migrations (version, applied_at) VALUES (:v, 'before')"), {"v": version})
    db = sessionmaker(bind=engine)()
    now = browser_sessions._now()
    first, raced, demo, registered = (_user(db, name) for name in ("visitor-first", "visitor-raced", "guest-demo", "account-one"))
    rows = [(first, "VISITOR", "legacy-key-0001", 10), (raced, "VISITOR", "legacy-key-0001", 9),
            (first, "VISITOR", "legacy-key-0001", 8), (demo, "GUEST", "legacy-key-0001", 7),
            (registered, "ACCOUNT", "legacy-key-0002", 6), (first, "VISITOR", None, 5)]
    for user, kind, key, minutes in rows:
        db.add(BrowserSession(user_id=user.id, token_hash=secrets.token_hex(32), kind=kind,
                              entry_key_hash=browser_sessions.digest(key) if key else None,
                              created_at=now - timedelta(minutes=minutes), last_used_at=now, expires_at=now + timedelta(days=1)))
        db.commit()  # one at a time, so session ids follow creation order as they did in use
    ids = {"first": first.id, "raced": raced.id, "demo": demo.id}
    db.close()
    yield engine, ids
    engine.dispose()


def _snapshot(engine):
    with engine.connect() as connection:
        return {table: connection.execute(text(f"SELECT * FROM {table} ORDER BY id")).all() for table in ("users", "browser_sessions", "cases")}


def _entry_keys(engine):
    with engine.connect() as connection:
        if "entry_keys" not in inspect(connection).get_table_names():
            return None
        return sorted(connection.execute(text("SELECT kind, key_hash, user_id FROM entry_keys")).all())


def test_the_migration_carries_each_key_over_once_and_changes_no_account_or_session(legacy_engine):
    engine, ids = legacy_engine
    before = _snapshot(engine)
    assert run_migrations(engine) == [ENTRY_MIGRATION]
    legacy = browser_sessions.digest("legacy-key-0001")
    # Bound to the earliest session's account; the raced duplicate keeps its account and sessions, nothing is merged.
    assert _entry_keys(engine) == sorted([("GUEST", legacy, ids["demo"]), ("VISITOR", legacy, ids["first"])])
    assert _snapshot(engine) == before
    assert run_migrations(engine) == [] and _snapshot(engine) == before  # recorded once; a restart applies nothing
    db = sessionmaker(bind=engine)()
    owns, claim = browser_sessions.claim_entry_key(db, "legacy-key-0001", "VISITOR")
    assert not owns and claim.user_id == ids["first"]  # a retry within the window reopens the same visitor as before
    db.close()


def test_an_existing_database_is_not_migrated_without_the_owners_approval(legacy_engine, monkeypatch):
    """The owner approves applying this migration to an existing database separately: until then every startup path
    refuses before create_all, so the refused start changes nothing."""
    from app import main

    engine, _ = legacy_engine
    before = _snapshot(engine)
    monkeypatch.delenv("MEDTWIN_APPROVED_MIGRATIONS", raising=False)
    with pytest.raises(MigrationApprovalRequired, match=ENTRY_MIGRATION):
        require_approved_migrations(engine)
    monkeypatch.setattr(main, "engine", engine)  # the API's own startup
    with pytest.raises(MigrationApprovalRequired), TestClient(app):
        pass
    assert _entry_keys(engine) is None and _snapshot(engine) == before
    with engine.connect() as connection:
        assert ENTRY_MIGRATION not in connection.execute(text("SELECT version FROM schema_migrations")).scalars().all()
    monkeypatch.setenv("MEDTWIN_APPROVED_MIGRATIONS", ENTRY_MIGRATION)
    require_approved_migrations(engine)  # approved: startup proceeds and applies it
    assert run_migrations(engine) == [ENTRY_MIGRATION]


def test_a_new_database_needs_no_approval(engine, monkeypatch):
    monkeypatch.delenv("MEDTWIN_APPROVED_MIGRATIONS", raising=False)
    require_approved_migrations(engine)  # no schema_migrations yet: a fresh install or test database
    run_migrations(engine)
    require_approved_migrations(engine)  # and once recorded, nothing is waiting


def test_a_failure_during_the_migration_records_nothing_and_a_rerun_recovers(legacy_engine):
    engine, ids = legacy_engine
    before = _snapshot(engine)

    def fail_backfill(conn, cursor, statement, parameters, context, executemany):
        if statement.lstrip().upper().startswith("INSERT INTO ENTRY_KEYS"):
            raise RuntimeError("synthetic failure during the backfill")

    event.listen(engine, "before_cursor_execute", fail_backfill)
    with pytest.raises(Exception, match="synthetic failure"):
        run_migrations(engine)
    event.remove(engine, "before_cursor_execute", fail_backfill)
    with engine.connect() as connection:
        assert ENTRY_MIGRATION not in connection.execute(text("SELECT version FROM schema_migrations")).scalars().all()
    # PostgreSQL rolls the new table back; SQLite's driver commits CREATE TABLE at once, so it may remain, empty.
    assert _entry_keys(engine) in (None, []) and (engine.dialect.name != "postgresql" or _entry_keys(engine) is None)
    assert _snapshot(engine) == before
    assert run_migrations(engine) == [ENTRY_MIGRATION]
    legacy = browser_sessions.digest("legacy-key-0001")
    assert _entry_keys(engine) == sorted([("GUEST", legacy, ids["demo"]), ("VISITOR", legacy, ids["first"])])
    assert _snapshot(engine) == before
