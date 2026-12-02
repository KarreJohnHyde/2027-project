"""The explicit workstation hold must stop before CUDA, training, or run writes."""
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from ml_training import authorization


def test_live_kidney_hold_and_unrelated_synthetic_work(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES",raising=False)  # the GPU hold; the CPU-only path is tested below
    record=json.loads(authorization.PROTOCOL.read_text())
    assert record["state"]=="BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW"
    assert not record["operational_authorization"]["gpu_training_authorized"]
    assert record["operational_authorization"]["proposed_limits_not_authorization"]=={"maximum_gpu_vram_gib":4,"maximum_wall_seconds":900}
    with pytest.raises(PermissionError,match="BLOCKED_PENDING"):authorization.require_training_authorization("ct_kidney_tumour_segresnet_r2")
    authorization.require_training_authorization("synthetic_smoke","generated_fixture")


def test_no_run_directory_or_device_initialization_under_hold(tmp_path,monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES",raising=False)
    from ml_training import volumetric_multichannel as trainer
    monkeypatch.setattr(trainer,"_device",lambda *a:pytest.fail("Device initialization reached"))
    config=SimpleNamespace(model_id="ct_kidney_tumour_segresnet_r2",manifest_path=tmp_path/"kits19-manifest.json",output_dir=tmp_path/"run")
    with pytest.raises(PermissionError):trainer.run_training(config)
    assert not config.output_dir.exists()


def test_editing_state_without_three_evidence_records_does_not_lift_hold(tmp_path,monkeypatch):
    p=tmp_path/"protocol.json";p.write_text(json.dumps({"state":"TRAINING_APPROVED","operational_authorization":{"gpu_training_authorized":True}}))
    monkeypatch.setattr(authorization,"PROTOCOL",p)
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES",raising=False)
    with pytest.raises(PermissionError,match="BLOCKED_PENDING"):authorization.require_training_authorization("kits19")


def test_owner_cpu_approval_opens_only_cpu_with_matching_evidence(tmp_path,monkeypatch):
    # The recorded 2026-11-19 CPU approval admits a kidney run only while CUDA is hidden from the process.
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES","-1")
    authorization.require_training_authorization("ct_kidney_tumour_segresnet_cpu_r2","kits19-labels")
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES","0")
    with pytest.raises(PermissionError,match="BLOCKED_PENDING"):authorization.require_training_authorization("ct_kidney_tumour_segresnet_cpu_r2")
    # The GPU hold record itself is untouched.
    assert json.loads(authorization.PROTOCOL.read_text())["state"]=="BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW"


@pytest.mark.parametrize("mutation",["sha","state","gpu","missing_field"])
def test_tampered_cpu_approval_is_refused(tmp_path,monkeypatch,mutation):
    record=json.loads(authorization.CPU_PROTOCOL.read_text())
    auth=record["operational_authorization"]
    if mutation=="sha": auth["owner_approval"]["sha256"]="0"*64
    if mutation=="state": record["state"]="TRAINING_APPROVED"
    if mutation=="gpu": auth["gpu_training_authorized"]=True
    if mutation=="missing_field": del auth["research_rights_decision"]
    target=tmp_path/"docs/validation/protocols/kits19-tumour-replacement-cpu-v1.json"
    target.parent.mkdir(parents=True)
    target.write_text(json.dumps(record))
    evidence=tmp_path/auth.get("owner_approval",{}).get("evidence_path","x")
    evidence.parent.mkdir(parents=True,exist_ok=True)
    evidence.write_bytes((authorization.CPU_PROTOCOL.parents[3]/"docs/validation/protocols/evidence/owner-decisions-2026-11-19.md").read_bytes())
    monkeypatch.setattr(authorization,"CPU_PROTOCOL",target)
    monkeypatch.setenv("CUDA_VISIBLE_DEVICES","-1")
    with pytest.raises(PermissionError):authorization.require_training_authorization("kits19")
