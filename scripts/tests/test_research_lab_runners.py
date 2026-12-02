"""Offline exchange and frozen recipe controls, without training or clinical data."""
import hashlib
import json
import sys

import pytest
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption

from scripts import research_lab_exchange as exchange, research_lab_experiment as experiment


def raw_private(key):
    return key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption())


def test_site_runner_checks_coordinator_and_keeps_rows_local():
    coordinator, site = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    payload = {"schema_version": "medtwin.site-evaluation-package.v1", "network_id": "synthetic-network", "checkpoint_sha256": "a"*64,
        "protocol_sha256": "b"*64, "minimum_cell_size": 5, "task": "binary_classification", "site_ids": ["site-a"], "clinical_activation": False}
    package = {"package": payload, "signature": coordinator.sign(exchange.canonical(payload)).hex(), "sha256": hashlib.sha256(exchange.canonical(payload)).hexdigest()}
    public = coordinator.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    rows = [{"subject": f"s-{i}", "prediction": int(i >= 5), "outcome": int(i >= 5)} for i in range(10)]
    result = exchange.evaluate(package, public, "site-a", rows, raw_private(site))
    assert result["aggregate"]["true_positive"] == result["aggregate"]["true_negative"] == 5
    assert "subject" not in json.dumps(result)
    site.public_key().verify(bytes.fromhex(result["signature"]), exchange.canonical(result["aggregate"]))
    payload["checkpoint_sha256"] = "c"*64
    with pytest.raises(InvalidSignature):
        exchange.evaluate(package, public, "site-a", rows, raw_private(site))


def test_site_runner_refuses_small_cells_and_missing_outcomes():
    coordinator, site = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    payload = {"schema_version": "medtwin.site-evaluation-package.v1", "network_id": "synthetic-network", "checkpoint_sha256": "a"*64,
        "protocol_sha256": "b"*64, "minimum_cell_size": 5, "task": "binary_classification", "site_ids": ["site-a"], "clinical_activation": False}
    package = {"package": payload, "signature": coordinator.sign(exchange.canonical(payload)).hex(), "sha256": hashlib.sha256(exchange.canonical(payload)).hexdigest()}
    public = coordinator.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    rows = [{"subject": f"s-{i}", "prediction": 1, "outcome": int(i > 0)} for i in range(10)]
    with pytest.raises(ValueError, match="RARE_CELLS"):
        exchange.evaluate(package, public, "site-a", rows, raw_private(site))
    rows[0]["outcome"] = None
    with pytest.raises(ValueError, match="ADJUDICATED"):
        exchange.evaluate(package, public, "site-a", rows, raw_private(site))


def frozen_files(tmp_path):
    manifest, splits, preprocessing = [tmp_path/name for name in ["manifest.json", "splits.json", "preprocessing.json"]]
    cases = [{"case_id": f"case-{i}", "patient_id": f"patient-{i}", "split": split} for i, split in enumerate(["train", "val", "test"])]
    manifest.write_text(json.dumps({"cases": cases}))
    splits.write_text(json.dumps({r["case_id"]: {"patient_id": r["patient_id"], "split": r["split"]} for r in cases}))
    preprocessing.write_text('{"intensity":"ct"}')
    recipe = {"epochs": 2, "iterations_per_epoch": 2, "init_filters": 8, "batch_size": 1, "validate_every": 1,
        "learning_rate": .0003, "foreground_probability": .67, "channel_names": ["CT"], "class_weights": [.5, 1, 3],
        "patch_size": [16, 16, 16], "intensity": "ct", "selection": "minimum_structure"}
    payload = {"model_id": "synthetic-control", "seed": 1, "selection_metric": "tumour_dice", "maximum_gpu_hours": 1,
        "maximum_memory_gb": 4, "dataset_manifest_sha256": experiment.sha(manifest), "split_manifest_sha256": experiment.sha(splits),
        "preprocessing_sha256": experiment.sha(preprocessing), "code_sha256": experiment.sha(experiment.TRAINER),
        "recipe_sha256": hashlib.sha256(json.dumps(recipe, sort_keys=True, separators=(",", ":")).encode()).hexdigest()}
    record = {"kind": "experiment_protocol", "id": "synthetic-protocol", "digest": "d"*64, "freshness": "CURRENT", "review": {"decision": "APPROVED"}, "payload": payload}
    return record, manifest, splits, preprocessing, recipe


def test_experiment_plan_binds_recipe_and_never_publishes(tmp_path):
    args = frozen_files(tmp_path)
    plan = experiment.plan(*args, tmp_path/"new-run")
    assert "--development-only" in plan["command"]
    assert "--registry" not in plan["command"]
    assert plan["test_evaluated"] is plan["registry_promotion"] is False
    args[-1]["epochs"] = 3
    with pytest.raises(ValueError, match="RECIPE_HASH_MISMATCH"):
        experiment.plan(*args, tmp_path/"other-run")


def test_experiment_plan_rejects_shell_recipe_fields(tmp_path):
    args = frozen_files(tmp_path)
    args[-1]["command"] = "untrusted shell text"
    args[0]["payload"]["recipe_sha256"] = hashlib.sha256(json.dumps(args[-1], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    with pytest.raises(ValueError, match="UNSUPPORTED_EXPERIMENT_RECIPE_FIELD"):
        experiment.plan(*args, tmp_path/"new-run")


def test_experiment_plan_rejects_split_drift(tmp_path):
    args = frozen_files(tmp_path)
    args[2].write_text('{}')
    args[0]["payload"]["split_manifest_sha256"] = experiment.sha(args[2])
    with pytest.raises(ValueError, match="SPLIT_FILE_DOES_NOT_MATCH"):
        experiment.plan(*args, tmp_path/"new-run")


def test_completed_candidate_is_sealed_without_activation(tmp_path):
    args = frozen_files(tmp_path)
    output = tmp_path/"new-run"
    prepared = experiment.plan(*args, output)
    (output/"candidate").mkdir(parents=True)
    (output/"candidate/best.pt").write_bytes(b"SYNTHETIC INTEGRITY CONTROL NOT A MODEL")
    (output/"candidate/execution.json").write_text('{"execution_status":"SYNTHETIC_CONTROL"}')
    sealed = experiment.seal_development_candidate(prepared, output)
    assert sealed["cryptographic_integrity"] is True
    assert sealed["clinical_activation"] is False
    assert len(sealed["artifact_roles_verified"]) == 8


def test_supervisor_stops_over_budget_child_and_preserves_failure(tmp_path):
    args = frozen_files(tmp_path)
    output = tmp_path/"bounded-control"
    prepared = experiment.plan(*args, output)
    prepared["command"] = [sys.executable, "-c", "import time; time.sleep(5)"]
    prepared["maximum_wall_seconds"] = .05
    result = experiment.execute(prepared, output)
    assert result["state"] == "failed"
    assert result["failure_reason"] == "WALL_TIME_BUDGET_EXCEEDED"
    assert (output/"execution-receipt.json").is_file()
    assert not (output/"sealed-candidate").exists()
