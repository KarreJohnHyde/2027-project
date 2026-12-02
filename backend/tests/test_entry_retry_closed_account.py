"""A retried entry or demo request never reopens an account that has since been deactivated, or a demo whose case is
gone: it is refused with 409 instead of crashing (500) or issuing a new session. Synthetic accounts only."""
from datetime import timedelta

import pytest

from app.models.entities import Case, EntryKey, User
from app.services import browser_sessions

WEB = {browser_sessions.CLIENT_HEADER: "web"}


@pytest.mark.private_workspace
def test_a_retried_visitor_entry_for_a_deactivated_account_is_refused(client, db_session):
    first = client.post("/api/v1/auth/enter", json={"name": "Synthetic visitor", "role": "researcher"},
                        headers={**WEB, "Idempotency-Key": "visitor-retry-0001"})
    assert first.status_code == 201, first.text
    retried = client.post("/api/v1/auth/enter", json={"name": "Synthetic visitor", "role": "researcher"},
                          headers={**WEB, "Idempotency-Key": "visitor-retry-0001"})
    assert retried.status_code == 201 and retried.json()["user"]["id"] == first.json()["user"]["id"]  # a live retry reopens
    user = db_session.get(User, first.json()["user"]["id"])
    user.is_active = False
    db_session.commit()
    refused = client.post("/api/v1/auth/enter", json={"name": "Synthetic visitor", "role": "researcher"},
                          headers={**WEB, "Idempotency-Key": "visitor-retry-0001"})
    assert refused.status_code == 409 and "set-cookie" not in {key.lower() for key in refused.headers}


@pytest.mark.private_workspace
def test_a_retried_demo_whose_case_is_gone_or_account_closed_is_refused(client, db_session):
    first = client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "demo-retry-0001"})
    assert first.status_code == 201, first.text
    db_session.query(Case).filter(Case.id == first.json()["case_id"]).delete()
    db_session.commit()
    assert client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "demo-retry-0001"}).status_code == 409
    second = client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "demo-retry-0002"})
    assert second.status_code == 201, second.text
    guest = db_session.get(User, second.json()["user"]["id"])
    guest.is_active = False
    db_session.commit()
    assert client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "demo-retry-0002"}).status_code == 409


def _as(client, raw, path="/api/v1/auth/session"):
    client.cookies.clear()
    return client.get(path, headers={**WEB, "Cookie": f"{browser_sessions.COOKIE_NAME}={raw}"})


def _enter(client, key):
    return client.post("/api/v1/auth/enter", json={"name": "Synthetic visitor", "role": "researcher"},
                       headers={**WEB, "Idempotency-Key": key})


@pytest.mark.private_workspace
def test_a_session_issued_before_a_concurrent_deactivation_stops_working(client, db_session):
    """Deactivation racing a retry cannot leave a usable session: every request re-checks that the account is active."""
    entered = _enter(client, "visitor-race-0001")
    raw = entered.cookies.get(browser_sessions.COOKIE_NAME)
    assert raw and _as(client, raw).status_code == 200
    user = db_session.get(User, entered.json()["user"]["id"])
    user.is_active = False
    db_session.commit()
    assert _as(client, raw).status_code == 401


@pytest.mark.private_workspace
def test_an_expired_request_key_never_reopens_the_earlier_visitor(client, db_session):
    first = _enter(client, "visitor-expiry-0001")
    claim = db_session.query(EntryKey).filter(EntryKey.user_id == first.json()["user"]["id"]).one()
    claim.created_at = browser_sessions._now() - browser_sessions.ENTRY_KEY_WINDOW - timedelta(minutes=1)
    db_session.commit()
    later = _enter(client, "visitor-expiry-0001")
    assert later.status_code == 201 and later.json()["user"]["id"] != first.json()["user"]["id"]


@pytest.mark.private_workspace
def test_a_visitor_key_does_not_reopen_anything_as_a_demo_and_a_refused_demo_sets_no_cookie(client, db_session):
    visitor = _enter(client, "shared-key-0001")
    demo = client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "shared-key-0001"})
    assert demo.status_code == 201 and demo.json()["user"]["id"] != visitor.json()["user"]["id"]
    guest = db_session.get(User, demo.json()["user"]["id"])
    guest.is_active = False
    db_session.commit()
    client.cookies.clear()
    refused = client.post("/api/v1/auth/guest", headers={**WEB, "Idempotency-Key": "shared-key-0001"})
    assert refused.status_code == 409 and browser_sessions.COOKIE_NAME not in refused.cookies