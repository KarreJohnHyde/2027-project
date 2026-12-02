"""Experimental BiomedBERT serving: off by default, integrity-bound, spans without scores, researcher-only."""
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import torch
from torch import nn

from app.models.entities import User, UserRole, VerificationStatus
from app.services import biomedbert_experimental as experimental
from app.services.auth import get_password_hash
from tests.conftest import get_auth_headers

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def switched_on(monkeypatch):
    monkeypatch.setenv(experimental.SWITCH, "on")
    monkeypatch.setattr(experimental, "_LOADED", {})


def _never(*_args, **_kwargs):
    raise AssertionError("a model must not be loaded for a refused request")


def test_disabled_by_default_refuses_before_any_load(monkeypatch):
    monkeypatch.delenv(experimental.SWITCH, raising=False)
    assert experimental.enabled() is False
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.extract("bc5cdr-ner", "Aspirin caused headache.", encoder=_never, head_loader=_never)
    assert refused.value.code == "DISABLED"


@pytest.mark.parametrize("value", ["", "1", "true", "yes", "ON "])
def test_only_the_exact_switch_value_enables(monkeypatch, value):
    monkeypatch.setenv(experimental.SWITCH, value)
    assert experimental.enabled() is (value.strip().lower() == "on")


@pytest.mark.parametrize(("task", "text", "code"), [
    ("bioscope-scope", "No evidence of fracture.", "TASK_NOT_SERVED"),
    ("radiology-ner", "No evidence of fracture.", "UNKNOWN_TASK"),
    ("bc5cdr-ner", "   ", "TEXT_LENGTH"),
    ("bc5cdr-ner", "a" * (experimental.MAX_CHARACTERS + 1), "TEXT_LENGTH"),
], ids=["scope-not-served", "unknown-task", "blank-text", "text-over-cap"])
def test_refusals_happen_before_any_load(switched_on, task, text, code):
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.extract(task, text, encoder=_never, head_loader=_never)
    assert refused.value.code == code


def test_memory_floor_refuses_before_the_first_encoder_load(switched_on, monkeypatch):
    monkeypatch.setattr(experimental, "_encoder", _never)
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.extract("ncbi-disease-ner", "Familial adenomatous polyposis.", available_gib=lambda: 1.0)
    assert refused.value.code == "MEMORY_BELOW_FLOOR"


def _experiment(tmp_path: Path, *, head_bytes: bytes = b"weights", protocol_bytes: bytes = b"{}") -> tuple[Path, Path]:
    experiment, protocol = tmp_path / "experiment", tmp_path / "protocol.json"
    protocol.write_bytes(protocol_bytes)
    folder = experiment / "bc5cdr-ner"
    folder.mkdir(parents=True)
    (folder / "frozen-head.pt").write_bytes(head_bytes)
    record = {"candidate": {"head": "linear"}, "weights_file_sha256": _sha(b"weights"),
              "protocol_sha256": _sha(b"{}"), "head_state_sha256": "x", "frozen_at": "2026-11-27T07:53:45+00:00"}
    (folder / "frozen-candidate.json").write_text(json.dumps(record), encoding="utf-8")
    return experiment, protocol


def test_candidate_integrity_states(tmp_path):
    assert experimental.candidate_integrity("bc5cdr-ner", experiment=tmp_path / "none", protocol=tmp_path / "p")["status"] == "FROZEN_RECORD_MISSING"
    experiment, protocol = _experiment(tmp_path)
    assert experimental.candidate_integrity("bc5cdr-ner", experiment=experiment, protocol=protocol)["status"] == "VERIFIED"
    (experiment / "bc5cdr-ner" / "frozen-head.pt").write_bytes(b"changed")
    assert experimental.candidate_integrity("bc5cdr-ner", experiment=experiment, protocol=protocol)["status"] == "HEAD_FILE_CHANGED"
    (experiment / "bc5cdr-ner" / "frozen-head.pt").unlink()
    assert experimental.candidate_integrity("bc5cdr-ner", experiment=experiment, protocol=protocol)["status"] == "HEAD_FILE_MISSING"
    (experiment / "bc5cdr-ner" / "frozen-head.pt").write_bytes(b"weights")
    protocol.write_bytes(b'{"amended": true}')
    assert experimental.candidate_integrity("bc5cdr-ner", experiment=experiment, protocol=protocol)["status"] == "PROTOCOL_CHANGED_SINCE_FREEZE"


def test_head_state_hash_is_checked_when_the_head_loads(tmp_path, monkeypatch):
    from ml_training import biomedbert_phase1 as phase1

    head = phase1.make_head("linear", 4, len(phase1.tags_for(experimental.SERVED_TASKS["bc5cdr-ner"])))
    weights = tmp_path / "head.pt"
    torch.save(head.state_dict(), weights)
    experiment, protocol = _experiment(tmp_path, head_bytes=weights.read_bytes())
    record_path = experiment / "bc5cdr-ner" / "frozen-candidate.json"
    record = json.loads(record_path.read_text(encoding="utf-8"))
    record["weights_file_sha256"] = _sha(weights.read_bytes())
    record_path.write_text(json.dumps(record), encoding="utf-8")
    monkeypatch.setattr(experimental, "_LOADED", {})
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental._head("bc5cdr-ner", 4, experiment, protocol)
    assert refused.value.code == "HEAD_STATE_CHANGED"
    record["head_state_sha256"] = phase1.head_sha256(head)
    record_path.write_text(json.dumps(record), encoding="utf-8")
    loaded = experimental._head("bc5cdr-ner", 4, experiment, protocol)
    assert phase1.head_sha256(loaded) == record["head_state_sha256"] and not loaded.training
    (experiment / "bc5cdr-ner" / "frozen-head.pt").write_bytes(b"tampered after load")
    monkeypatch.setattr(experimental, "_LOADED", {})
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental._head("bc5cdr-ner", 4, experiment, protocol)
    assert refused.value.code == "HEAD_FILE_CHANGED"


def test_encoder_bundle_must_match_receipt_and_protocol(tmp_path):
    bundle, protocol = tmp_path / "bundle", tmp_path / "protocol.json"
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.verify_encoder_bundle(bundle, protocol)
    assert refused.value.code == "ENCODER_RECEIPT_OR_PROTOCOL_MISSING"
    (bundle / "safetensors").mkdir(parents=True)
    (bundle / "safetensors" / "model.safetensors").write_bytes(b"tensors")
    (bundle / "safetensors" / "vocab.txt").write_bytes(b"vocab")
    files = {"model.safetensors": {"sha256": _sha(b"tensors")}, "vocab.txt": {"sha256": _sha(b"vocab")}}
    (bundle / "receipt.json").write_text(json.dumps({"conversion": {"files": files}}), encoding="utf-8")
    protocol.write_text(json.dumps({"encoder": {"safetensors_sha256": _sha(b"tensors")}}), encoding="utf-8")
    experimental.verify_encoder_bundle(bundle, protocol)
    (bundle / "safetensors" / "vocab.txt").write_bytes(b"other vocab")
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.verify_encoder_bundle(bundle, protocol)
    assert refused.value.code == "ENCODER_FILE_CHANGED"
    protocol.write_text(json.dumps({"encoder": {"safetensors_sha256": "another encoder"}}), encoding="utf-8")
    with pytest.raises(experimental.ExperimentalUnavailable) as refused:
        experimental.verify_encoder_bundle(bundle, protocol)
    assert refused.value.code == "ENCODER_NOT_THE_REGISTERED_ONE"


_TOKEN_TAGS = {"aspirin": 1, "headache": 3}


class _Tokenizer:
    """Whitespace tokens whose ids are the tag each token should receive (the fake encoder echoes them one-hot)."""
    is_fast, cls_token_id, sep_token_id = True, 0, 0

    def __call__(self, text, **_kwargs):
        ids, offsets, position = [], [], 0
        for word in text.split():
            start = text.index(word, position)
            position = start + len(word)
            ids.append(_TOKEN_TAGS.get(word.lower().strip("."), 0))
            offsets.append((start, position))
        return {"input_ids": ids, "offset_mapping": offsets}


class _Encoder(nn.Module):
    config = SimpleNamespace(hidden_size=5)

    def forward(self, input_ids):
        return SimpleNamespace(last_hidden_state=torch.eye(5)[input_ids])


def test_extract_runs_the_evaluated_encode_predict_decode_path(switched_on):
    identity = nn.Linear(5, 5)
    with torch.no_grad():
        identity.weight.copy_(torch.eye(5))
        identity.bias.zero_()
    text = "Aspirin caused headache in two patients."
    result = experimental.extract("bc5cdr-ner", text, encoder=lambda: (_Encoder(), _Tokenizer()),
                                  head_loader=lambda task, hidden: identity)
    assert result["spans"] == [{"start": 0, "end": 7, "label": "CHEMICAL", "text": "Aspirin"},
                               {"start": 15, "end": 23, "label": "DISEASE", "text": "headache"}]
    assert result["scores"] is None
    assert result["output_status"] == "EXPERIMENTAL_RESEARCH_OUTPUT_NOT_VALIDATED"
    assert result["lifecycle"] == "EXPERIMENTAL_NOT_VALIDATED"


def test_constants_match_the_phase1_runner_and_bundle():
    from scripts import biomedbert_bundle as bundle
    from scripts import run_biomedbert_phase1 as runner

    assert experimental.BUNDLE == bundle.BUNDLE
    assert experimental.PROTOCOL == runner.PROTOCOL
    assert experimental.EXPERIMENT == runner.OUT
    for task, labels in experimental.SERVED_TASKS.items():
        assert runner.SPAN_TASKS[task][1] == labels
    assert set(experimental.SERVED_TASKS) | set(experimental.NOT_SERVED) == set(runner.TASKS)


@pytest.mark.skipif(not (experimental.EXPERIMENT / "bc5cdr-ner" / "frozen-candidate.json").is_file(),
                    reason="Local Phase 1 records are not present on this machine")
def test_status_reports_the_recorded_candidates_without_loading_models(monkeypatch):
    monkeypatch.delenv(experimental.SWITCH, raising=False)
    monkeypatch.setattr(experimental, "_encoder", _never)
    report = experimental.status()
    assert report["lifecycle"] == "EXPERIMENTAL_NOT_VALIDATED" and report["serving_enabled"] is False
    assert report["replaces"] == [] and report["feeds_reports"] is False
    assert report["promotion"] == "REQUIRES_SEPARATE_OWNER_APPROVAL"
    tasks = {task["task_id"]: task for task in report["tasks"]}
    assert set(tasks) == {"ncbi-disease-ner", "bc5cdr-ner", "bioscope-cues", "bioscope-scope"}
    assert tasks["bioscope-scope"]["served"] is False and tasks["bioscope-scope"]["not_served_reason"]
    for task in experimental.SERVED_TASKS:
        assert tasks[task]["integrity"] == "VERIFIED"
        assert tasks[task]["held_out"]["status"] == "EVALUATED_ONCE"
    assert round(tasks["ncbi-disease-ner"]["held_out"]["micro"]["f1"], 3) == 0.777
    assert "predictions" not in json.dumps(report)


def _user(db_session, role: UserRole, verified: bool) -> User:
    user = User(username=f"bert_{role.value}_{verified}", email=f"bert_{role.value}_{verified}@test.medtwin",
                hashed_password=get_password_hash("ResearcherPass1!"), full_name="Test account", role=role,
                verification_status=VerificationStatus.VERIFIED if verified else VerificationStatus.UNVERIFIED, is_active=True)
    db_session.add(user)
    db_session.commit()
    return user


def test_status_endpoint_needs_a_signed_in_account(client, test_users, monkeypatch):
    monkeypatch.delenv(experimental.SWITCH, raising=False)
    monkeypatch.setattr(experimental, "status", lambda: {"lifecycle": experimental.LIFECYCLE, "serving_enabled": False})
    assert client.get("/api/v1/research/biomedbert/status").status_code == 401
    response = client.get("/api/v1/research/biomedbert/status", headers=get_auth_headers(test_users["clinician_a"]))
    assert response.status_code == 200 and response.json()["serving_enabled"] is False


def test_extract_endpoint_is_researcher_only_and_off_by_default(client, test_users, db_session, monkeypatch):
    monkeypatch.delenv(experimental.SWITCH, raising=False)
    url = "/api/v1/research/biomedbert/bc5cdr-ner/extract"
    body = {"text": "Aspirin caused headache."}
    assert client.post(url, json=body).status_code == 401
    assert client.post(url, json=body, headers=get_auth_headers(test_users["clinician_a"])).status_code == 403
    assert client.post(url, json=body, headers=get_auth_headers(_user(db_session, UserRole.PUBLIC, True))).status_code == 403
    assert client.post(url, json=body, headers=get_auth_headers(_user(db_session, UserRole.RESEARCHER, False))).status_code == 403
    researcher = get_auth_headers(_user(db_session, UserRole.RESEARCHER, True))
    response = client.post(url, json=body, headers=researcher)
    assert response.status_code == 503 and response.json()["detail"]["code"] == "DISABLED"
    monkeypatch.setenv(experimental.SWITCH, "on")
    response = client.post("/api/v1/research/biomedbert/bioscope-scope/extract", json=body, headers=researcher)
    assert response.status_code == 409 and response.json()["detail"]["code"] == "TASK_NOT_SERVED"
    response = client.post("/api/v1/research/biomedbert/unknown/extract", json=body, headers=researcher)
    assert response.status_code == 404
    too_long = {"text": "a" * (experimental.MAX_CHARACTERS + 1)}
    assert client.post(url, json=too_long, headers=researcher).status_code == 422


def _identity_head(_task, _hidden):
    head = nn.Linear(5, 5)
    with torch.no_grad():
        head.weight.copy_(torch.eye(5))
        head.bias.zero_()
    return head


SENTINEL = "Zyxwvut Qponmlk aspirin headache 4711"  # a made-up marker standing in for identifiable text


def test_api_extraction_is_labelled_research_output_and_never_logs_the_text(client, db_session, monkeypatch, caplog):
    monkeypatch.setenv(experimental.SWITCH, "on")
    monkeypatch.setattr(experimental, "_LOADED", {})
    monkeypatch.setattr(experimental, "_available_gib", lambda: 8.0)
    monkeypatch.setattr(experimental, "_encoder", lambda: (_Encoder(), _Tokenizer()))
    monkeypatch.setattr(experimental, "_head", _identity_head)
    researcher = get_auth_headers(_user(db_session, UserRole.RESEARCHER, True))
    with caplog.at_level("DEBUG"):
        response = client.post("/api/v1/research/biomedbert/bc5cdr-ner/extract", json={"text": SENTINEL}, headers=researcher)
    assert response.status_code == 200
    body = response.json()
    assert body["output_status"] == "EXPERIMENTAL_RESEARCH_OUTPUT_NOT_VALIDATED" and body["scores"] is None
    assert body["domain"]["applicability_gate"] == "NONE"
    assert [span["label"] for span in body["spans"]] == ["CHEMICAL", "DISEASE"]
    assert not any(part in caplog.text for part in ("Zyxwvut", "Qponmlk", "4711"))


def test_validation_and_unexpected_errors_do_not_echo_or_log_the_text(client, db_session, monkeypatch, caplog):
    from fastapi.testclient import TestClient

    monkeypatch.setenv(experimental.SWITCH, "on")
    monkeypatch.setattr(experimental, "_LOADED", {})
    monkeypatch.setattr(experimental, "_available_gib", lambda: 8.0)
    researcher = get_auth_headers(_user(db_session, UserRole.RESEARCHER, True))
    url = "/api/v1/research/biomedbert/ncbi-disease-ner/extract"
    too_long = SENTINEL + " " + "x" * experimental.MAX_CHARACTERS
    response = client.post(url, json={"text": too_long}, headers=researcher)
    assert response.status_code == 422 and "Zyxwvut" not in response.text

    def failing_encoder():
        raise RuntimeError(f"tokenizer failed on {SENTINEL}")

    monkeypatch.setattr(experimental, "_encoder", failing_encoder)
    with TestClient(client.app, raise_server_exceptions=False) as quiet, caplog.at_level("DEBUG"):
        response = quiet.post(url, json={"text": SENTINEL}, headers=researcher)
    assert response.status_code == 500
    assert response.json()["error_code"] == "INTERNAL_ERROR"
    assert "Zyxwvut" not in response.text and "Zyxwvut" not in caplog.text


def test_status_states_the_evaluated_domain_and_that_scope_needs_a_predicted_cue_pipeline(tmp_path, monkeypatch):
    monkeypatch.delenv(experimental.SWITCH, raising=False)
    report = experimental.status(experiment=tmp_path, protocol=tmp_path / "protocol.json")
    assert report["domain"]["applicability_gate"] == "NONE"
    assert "Hospital reports" in report["domain"]["outside_evaluated_domain"]
    scope = next(task for task in report["tasks"] if task["task_id"] == "bioscope-scope")
    assert "predicted cues" in scope["not_served_reason"] and scope["integrity"] == "FROZEN_RECORD_MISSING"
    assert all(task["held_out"]["status"] == "NOT_EVALUATED" for task in report["tasks"])