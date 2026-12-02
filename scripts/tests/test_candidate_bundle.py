import importlib.util
from pathlib import Path
import pytest
from ml_training.candidate_bundle import ROLES, seal, verify


def test_candidate_bundle_is_immutable_and_tampering_fails(tmp_path):
    inputs = tmp_path / "inputs"; inputs.mkdir()
    sources = {}
    for role in ROLES:
        source = inputs / role; source.write_bytes(b"SYNTHETIC SOFTWARE CONTROL"); sources[role] = str(source)
    target = tmp_path / "candidate-v1"
    result = seal(sources, target, model_id="synthetic-control", version="v1")
    assert result["cryptographic_integrity"] and not result["clinical_activation"]
    assert verify(target,result["bundle_sha256"])["expected_manifest_hash_matched"]
    assert not verify(target,result["bundle_sha256"])["independent_review_performed"]
    assert len(result["artifact_roles_verified"]) == 8
    with pytest.raises(ValueError): seal(sources, target, model_id="synthetic-control", version="v1")
    (target/"weights.artifact").write_bytes(b"TAMPERED SYNTHETIC CONTROL")
    with pytest.raises(ValueError, match="INTEGRITY"): verify(target)
    assert all(Path(path).read_bytes() == b"SYNTHETIC SOFTWARE CONTROL" for path in sources.values())


def test_bounded_benchmark_summary_uses_nearest_rank_p95():
    from scripts.benchmark_registered_model import summarize
    assert summarize(list(range(1,21)))["p95_ms"] == 19
    with pytest.raises(ValueError): summarize([float("nan")])
