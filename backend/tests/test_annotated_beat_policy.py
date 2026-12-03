import pytest
from app.services import ecg_beat_inference as beat
from app.services.model_inference import InferenceNotPermitted
from app.services.model_registry import _resolve_artifact_path
from tests.private_artifacts import require_model_artifacts


@pytest.fixture(autouse=True)
def _frozen_checkpoint():
    # Both tests read the frozen beat checkpoint, which stays out of the public repository.
    require_model_artifacts(beat.MODEL)


def test_actual_beat_checkpoint_loads_without_enabling_failed_class_detection(monkeypatch):
    import hashlib
    model=beat.get_model(beat.MODEL);bundle=model['artifact_bundle'];raw=_resolve_artifact_path(bundle['checkpoint_path']).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==bundle['checkpoint_sha256']
    network,payload=beat._load(bundle['checkpoint_sha256'],raw)
    assert payload['classes']==['N','S','V','F'] and not network.training
    assert beat.contract(beat.MODEL)['runnable'] is False
    monkeypatch.setattr(beat,'_load',lambda *a:pytest.fail('Serving load reached despite the quality block'))
    with pytest.raises(InferenceNotPermitted,match='INSUFFICIENT_HELD_OUT_CLASS_DETECTION'):
        beat.predict(beat.MODEL,[0.]*256,1.,1.,1.,True)


def test_annotated_beat_contract_never_claims_online_detection():
    contract=beat.contract(beat.MODEL)
    assert 'next RR' in contract['notice'] and 'not real-time' in contract['notice']
    assert contract['clinical_activation'] is False and contract['stored'] is False
