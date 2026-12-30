"""Generated software controls for binding runs to V9 protocols; never medical performance evidence."""
import json

import pytest

from ml_training import v9_protocol


def write(tmp_path, **changes):
    protocol = {"schema_version": v9_protocol.SCHEMA, "protocol_id": "p", "model_id": "m", "task_id": "t",
                "state": "RUNS_APPROVED", "runs_approved": True,
                "training": {"candidates": ["convnext_tiny", "efficientnet_b2"], "input_resolution_px": [256, 320]}}
    protocol.update(changes)
    path = tmp_path / "p-v9.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    return path


def bind(path, **changes):
    arguments = {"model_id": "m", "task_id": "t", "candidates": ["convnext_tiny"], "training": True, "input_size": 256}
    arguments.update(changes)
    return v9_protocol.bind(path, **arguments)


def test_an_approved_matching_run_is_bound_with_the_protocol_hash(tmp_path):
    record = bind(write(tmp_path))
    assert record["protocol_id"] == "p" and record["state"] == "RUNS_APPROVED" and len(record["sha256"]) == 64


@pytest.mark.parametrize("protocol, run, code", [
    ({"state": "PROPOSED_AWAITING_OWNER_APPROVAL", "runs_approved": False}, {}, "PROTOCOL_RUNS_NOT_APPROVED"),
    ({"runs_approved": False}, {}, "PROTOCOL_RUNS_NOT_APPROVED"),
    ({"schema_version": "other"}, {}, "V9_PROTOCOL_SCHEMA_REQUIRED"),
    ({}, {"task_id": "x"}, "PROTOCOL_TASK_OR_MODEL_MISMATCH"),
    ({}, {"candidates": ["resnet18"]}, "PROTOCOL_CANDIDATE_MISMATCH"),
    ({}, {"candidates": []}, "PROTOCOL_CANDIDATE_MISMATCH"),
    ({}, {"input_size": 224}, "PROTOCOL_INPUT_SIZE_MISMATCH"),
])
def test_unapproved_or_mismatched_runs_are_refused(tmp_path, protocol, run, code):
    with pytest.raises((PermissionError, ValueError), match=code):
        bind(write(tmp_path, **protocol), **run)


def test_prepare_only_may_bind_an_unapproved_protocol(tmp_path):
    path = write(tmp_path, state="PROPOSED_AWAITING_OWNER_APPROVAL", runs_approved=False)
    assert bind(path, training=False)["state"] == "PROPOSED_AWAITING_OWNER_APPROVAL"
