"""The slow reader must not retain a pooled connection or commit caller work."""
from concurrent.futures import ThreadPoolExecutor
import threading

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.entities import User
from app.services.read_only_preparation import ReadOnlyPreparation, PreparationNotReadOnly


@pytest.fixture
def engine(tmp_path):
    value = create_engine(f"sqlite:///{(tmp_path/'preparation.db').as_posix()}",
                          pool_size=1, max_overflow=0, pool_timeout=.2,
                          connect_args={"check_same_thread": False})
    Base.metadata.create_all(value)
    yield value
    value.dispose()


def test_releases_read_snapshot_and_restores_writable_pool_connection(engine):
    with ReadOnlyPreparation(engine) as preparation:
        preparation.execute(text("SELECT 1"))
        assert engine.pool.checkedout() == 1
        preparation.finish()
        assert engine.pool.checkedout() == 0
    with engine.begin() as connection:
        assert connection.exec_driver_sql("PRAGMA query_only").scalar_one() == 0
        connection.exec_driver_sql("CREATE TABLE synthetic_write (id INTEGER)")


def test_constructor_failure_does_not_return_read_only_connection_to_pool(engine, monkeypatch):
    def fail(*_, **__):
        raise RuntimeError("SYNTHETIC_SESSION_INIT_FAILURE")
    with monkeypatch.context() as patch:
        patch.setattr(Session, "__init__", fail)
        with pytest.raises(RuntimeError, match="SYNTHETIC_SESSION_INIT_FAILURE"):
            ReadOnlyPreparation(engine)
    assert engine.pool.checkedout() == 0
    with engine.begin() as connection:
        assert connection.exec_driver_sql("PRAGMA query_only").scalar_one() == 0
        connection.exec_driver_sql("CREATE TABLE writable_after_failure (id INTEGER)")


@pytest.mark.parametrize("kind", ["orm", "core", "driver", "pending"])
def test_writes_cannot_be_committed_or_silently_discarded_as_read_only(engine, kind):
    with ReadOnlyPreparation(engine) as preparation:
        user = User(username="synthetic", email="synthetic@test.invalid", hashed_password="unused")
        if kind in {"orm", "pending"}:
            preparation.add(user)
            with pytest.raises(PreparationNotReadOnly):
                preparation.flush() if kind == "orm" else preparation.finish()
        elif kind == "core":
            with pytest.raises(DBAPIError):
                preparation.execute(text("INSERT INTO users (username) VALUES ('synthetic')"))
        else:
            with pytest.raises(DBAPIError):
                preparation.connection().exec_driver_sql("CREATE TABLE forbidden (id INTEGER)")
    with Session(engine) as observer:
        assert observer.query(User).count() == 0


def test_does_not_end_or_commit_unrelated_caller_transaction(engine):
    # Pending work has not checked out the sole connection. Preparation uses
    # its own session; its finish must leave the caller's unit of work intact.
    with Session(engine) as caller:
        user = User(username="pending", email="pending@test.invalid", hashed_password="unused")
        caller.add(user)
        with ReadOnlyPreparation(engine) as preparation:
            preparation.execute(text("SELECT 1"))
            preparation.finish()
        assert user in caller.new and caller.in_transaction()
        caller.flush()
        assert caller.in_transaction()
        caller.rollback()
    with Session(engine) as observer:
        assert observer.query(User).count() == 0


def test_stalled_readers_release_sole_connection_before_storage_wait(engine):
    barrier = threading.Barrier(4, timeout=5)
    def reader(_):
        with ReadOnlyPreparation(engine) as preparation:
            assert preparation.execute(text("SELECT 1")).scalar_one() == 1
            preparation.finish()
            barrier.wait()  # stand-in for independently stalled storage readers
        return True
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(pool.map(reader, range(4)))
    assert engine.pool.checkedout() == 0


def test_flushed_caller_writes_remain_uncommitted_and_rollbackable(tmp_path):
    engine = create_engine(f"sqlite:///{(tmp_path/'flushed-caller.db').as_posix()}", pool_size=2, max_overflow=0)
    Base.metadata.create_all(engine)
    try:
        with Session(engine) as caller:
            caller.add(User(username="flushed", email="flushed@test.invalid", hashed_password="unused"))
            caller.flush()
            assert not caller.new and caller.in_transaction()
            with ReadOnlyPreparation(engine) as preparation:
                assert preparation.query(User).count() == 0
                preparation.finish()
            assert caller.in_transaction() and caller.query(User).count() == 1
            caller.rollback()
        with Session(engine) as observer:
            assert observer.query(User).count() == 0
    finally:
        engine.dispose()
