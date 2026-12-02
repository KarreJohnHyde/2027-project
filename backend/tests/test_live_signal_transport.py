import time
import pytest
from pydantic import ValidationError
from app.services import live_signal
from app.models.entities import Case
from tests.conftest import get_auth_headers


@pytest.fixture(autouse=True)
def clean_live_transport(monkeypatch):
    monkeypatch.setenv("MEDTWIN_LIVE_SIGNAL_SINGLE_PROCESS","1")
    with live_signal.lock: live_signal.sessions.clear()
    yield
    with live_signal.lock: live_signal.sessions.clear()


def test_device_contract_gaps_stale_data_and_bounded_history(monkeypatch):
    config = live_signal.Start.model_validate({"channels":[{"label":"ECG I","unit":"mV"}],"sample_rate_hz":10,"source_kind":"SYNTHETIC_SOFTWARE_TEST"})
    created = live_signal.create(1,1,config); session = live_signal.get(created["session_id"],1)
    live_signal.claim(session,created["producer_key"])
    start = time.time()
    for seq in range(10): live_signal.accept(session,live_signal.Packet(sequence=seq,device_time_s=start+seq*.1,samples=[[.1]],quality="UNKNOWN"))
    assert len(session.frames) == 8
    duplicate = live_signal.Packet(sequence=9,device_time_s=start+.9,samples=[[.1]],quality="UNKNOWN")
    assert live_signal.accept(session,duplicate)["duplicate_acknowledgement"] is True
    live_signal.accept(session,live_signal.Packet(sequence=12,device_time_s=start+1.5,samples=[[.2]],quality="UNKNOWN"))
    assert "SEQUENCE_GAP" in session.frames[-1]["quality_flags"]
    with pytest.raises(ValueError): live_signal.accept(session,live_signal.Packet(sequence=12,device_time_s=start+1.6,samples=[[.2]]))
    session.received = time.monotonic()-5
    assert live_signal.latest(session,-1)["status"] == "STALE"
    with pytest.raises(ValidationError): live_signal.Packet(sequence=13,device_time_s=start,samples=[[float("nan")]])
    with pytest.raises(ValueError): live_signal.claim(session,"incorrect")


@pytest.mark.private_workspace
def test_hardware_routes_are_absent_even_when_legacy_flag_is_set(client, db_session, test_users):
    from starlette.websockets import WebSocketDisconnect
    owner = test_users["clinician_a"]
    case = Case(pseudonymous_id="SYNTHETIC-RETIRED-DEVICE", created_by_id=owner.id)
    db_session.add(case); db_session.commit()
    headers = get_auth_headers(owner)
    paths = client.get("/openapi.json").json()["paths"]
    assert not any("device-signals" in path for path in paths)
    assert client.get("/api/v1/device-signals/capabilities", headers=headers).status_code == 404
    path = f"/api/v1/cases/{case.id}/device-signals"
    assert client.post(path, headers=headers, json={"source_kind":"SYNTHETIC_SOFTWARE_TEST"}).status_code == 404
    assert client.get(path+"/retired", headers=headers).status_code == 404
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(path+"/retired/producer"):
            pytest.fail("A retired hardware producer must not connect")
