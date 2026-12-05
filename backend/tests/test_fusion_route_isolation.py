"""Fusion result routes: a run is only readable through its own case, and only by users with access to that case.

Synthetic cases with no evidence (fusion abstains), so no model or patient data is involved.
"""
from tests.conftest import get_auth_headers


def _case(client, headers, name):
    return client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": name}).json()["id"]


def test_a_run_cannot_be_read_through_another_case_or_by_another_user(client, test_users):
    alice, bob = get_auth_headers(test_users["clinician_a"]), get_auth_headers(test_users["clinician_b"])
    case_a, case_b = _case(client, alice, "SYNTHETIC-FUSION-A"), _case(client, bob, "SYNTHETIC-FUSION-B")
    run_b = client.post(f"/api/v1/cases/{case_b}/fusion", headers=bob)
    assert run_b.status_code == 200 and run_b.json()["fused_prediction"] is None
    run_b_id = run_b.json()["id"]
    # the owner reads it through its own case
    assert client.get(f"/api/v1/cases/{case_b}/fusion/results/{run_b_id}", headers=bob).status_code == 200
    # another user's run id through one's own case is not found, not returned
    assert client.get(f"/api/v1/cases/{case_a}/fusion/results/{run_b_id}", headers=alice).status_code == 404
    # and the other user's case itself is refused
    assert client.get(f"/api/v1/cases/{case_b}/fusion/results/{run_b_id}", headers=alice).status_code in (403, 404)
    assert client.get(f"/api/v1/cases/{case_b}/fusion", headers=alice).status_code in (403, 404)
    assert client.get(f"/api/v1/fusion/{case_b}", headers=alice).status_code in (403, 404)
    assert client.post(f"/api/v1/cases/{case_b}/fusion", headers=alice).status_code in (403, 404)


def test_latest_fusion_is_null_before_any_run_and_then_the_newest_run_of_that_case(client, test_users):
    alice = get_auth_headers(test_users["clinician_a"])
    case_a, case_c = _case(client, alice, "SYNTHETIC-FUSION-LATEST"), _case(client, alice, "SYNTHETIC-FUSION-OTHER")
    assert client.get(f"/api/v1/cases/{case_a}/fusion", headers=alice).json() is None
    client.post(f"/api/v1/cases/{case_c}/fusion", headers=alice)  # a run on a different case must not leak in
    assert client.get(f"/api/v1/cases/{case_a}/fusion", headers=alice).json() is None
    first = client.post(f"/api/v1/cases/{case_a}/fusion", headers=alice).json()["id"]
    second = client.post(f"/api/v1/fusion/{case_a}/evaluate", headers=alice).json()["id"]
    latest = client.get(f"/api/v1/fusion/{case_a}", headers=alice).json()
    assert latest["case_id"] == case_a and latest["id"] in (first, second) and latest["id"] == max(first, second)
    assert latest["fused_prediction"] is None
    assert client.get(f"/api/v1/cases/{case_a}/fusion/results/999999", headers=alice).status_code == 404


def test_runs_with_the_same_timestamp_resolve_to_the_newest_run(client, test_users, db_session):
    # created_at comes from the system clock; on Windows two quick runs can get the same value.
    from app.models.entities import MultimodalFusionRecord

    alice = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, alice, "SYNTHETIC-FUSION-TIE")
    first = client.post(f"/api/v1/cases/{case_id}/fusion", headers=alice).json()["id"]
    second = client.post(f"/api/v1/cases/{case_id}/fusion", headers=alice).json()["id"]
    db_session.get(MultimodalFusionRecord, second).created_at = db_session.get(MultimodalFusionRecord, first).created_at
    db_session.flush()
    assert client.get(f"/api/v1/cases/{case_id}/fusion", headers=alice).json()["id"] == max(first, second)


def test_case_stats_report_the_status_of_the_newest_run_when_timestamps_tie(client, test_users, db_session):
    from app.models.entities import EvidenceStatus, MultimodalFusionRecord

    alice = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, alice, "SYNTHETIC-FUSION-STATS-TIE")
    first = client.post(f"/api/v1/cases/{case_id}/fusion", headers=alice).json()["id"]
    second = client.post(f"/api/v1/cases/{case_id}/fusion", headers=alice).json()["id"]
    older, newer = db_session.get(MultimodalFusionRecord, first), db_session.get(MultimodalFusionRecord, second)
    assert older.fused_status == EvidenceStatus.ABSTAIN  # an empty case abstains
    newer.created_at, newer.fused_status = older.created_at, EvidenceStatus.NOT_RUN
    db_session.flush()
    assert client.get(f"/api/v1/cases/{case_id}/stats", headers=alice).json()["fusion_status"] == "NOT_RUN"
