"""Authentication returns its pooled connection before the endpoint runs (2026-11-15 pool-exhaustion fix).

Under CPU load, 40 authenticated requests that computed for tens of seconds without the database each kept the
connection their sign-in query had opened, exhausting the pool (20 + 20) so that sign-in itself timed out.
"""
from sqlalchemy import Column, Integer, String, create_engine, event
from sqlalchemy.orm import declarative_base, sessionmaker
from sqlalchemy.pool import QueuePool

from app.services import auth

Base = declarative_base()


class Account(Base):
    __tablename__ = "release_accounts"
    id = Column(Integer, primary_key=True)
    name = Column(String(32))


def make_session():
    engine = create_engine("sqlite://", poolclass=QueuePool, pool_size=2, max_overflow=0, connect_args={"check_same_thread": False})
    Base.metadata.create_all(engine)
    factory = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    with factory() as setup:
        setup.add(Account(name="clinician"))
        setup.commit()
    checkouts = []
    event.listen(engine, "checkout", lambda *args: checkouts.append(1))
    return engine, factory, checkouts


def test_release_returns_the_connection_and_keeps_the_loaded_user():
    engine, factory, checkouts = make_session()
    session = factory()
    user = session.query(Account).first()
    assert engine.pool.checkedout() == 1
    auth.release_connection(session)
    assert engine.pool.checkedout() == 0 and not session.in_transaction()
    before = len(checkouts)
    assert user.name == "clinician"  # still loaded: no reload, no new connection
    assert len(checkouts) == before
    assert session.expire_on_commit is True  # the session's own setting is restored
    session.close()


def test_pending_authentication_writes_are_committed_not_lost():
    engine, factory, _ = make_session()
    session = factory()
    user = session.query(Account).first()
    user.name = "refreshed"  # e.g. a browser-session refresh made during authentication
    auth.release_connection(session)
    with factory() as other:
        assert other.query(Account).one().name == "refreshed"
    session.close()


def test_get_current_user_releases_the_connection(monkeypatch, client, test_users):
    from tests.conftest import get_auth_headers

    calls = []
    original = auth.release_connection
    monkeypatch.setattr(auth, "release_connection", lambda db: (calls.append(1), original(db))[1])
    response = client.get("/api/v1/models", headers=get_auth_headers(test_users["clinician_a"]))
    assert response.status_code == 200 and calls
