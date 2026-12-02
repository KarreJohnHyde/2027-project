import json
from pathlib import Path
from app.services.medcat_pack import checked_pack
from app.services import clinical_nlp_adapter as clinical


def test_bundled_example_is_ineligible_even_if_manifest_claims_verified(monkeypatch,tmp_path):
    from app.services import medcat_pack
    monkeypatch.setattr(medcat_pack,"PROJECT_ROOT",tmp_path)
    example=tmp_path/"cogstack-nlp-main/medcat-service/models/examples/example-medcat-v2-model-pack.zip"
    example.parent.mkdir(parents=True);example.write_bytes(b"SYNTHETIC POLICY CONTROL, NOT A CLINICAL MODEL")
    manifest=tmp_path/"review.json"
    manifest.write_text(json.dumps({"schema_version":"medtwin.medcat-pack.v1","status":"VERIFIED_GENERAL_CLINICAL_PACK","pack_path":str(example)}))
    monkeypatch.setenv("MEDTWIN_MEDCAT_PACK_MANIFEST",str(manifest))
    path,status=checked_pack()
    assert path is None and status["reason"]=="TWO_CONCEPT_EXAMPLE_NOT_ELIGIBLE"


def test_example_or_configured_path_does_not_bypass_manifest(monkeypatch,tmp_path):
    example=tmp_path/"two-concept-example.zip";example.write_bytes(b"SYNTHETIC TEST ONLY")
    monkeypatch.setenv("MEDTWIN_MEDCAT_MODEL_PACK",str(example))
    manifest=tmp_path/"review.json";manifest.write_text(json.dumps({"schema_version":"medtwin.medcat-pack.v1","status":"NOT_VERIFIED","pack_path":str(example)}))
    monkeypatch.setenv("MEDTWIN_MEDCAT_PACK_MANIFEST",str(manifest))
    path,status=checked_pack()
    assert path is None and status["status"]=="MEDCAT_MODEL_PACK_UNAVAILABLE"
    assert not status["general_clinical_linking_enabled"]


def test_missing_manifest_fails_closed_without_model_loading(monkeypatch,tmp_path):
    monkeypatch.setenv("MEDTWIN_MEDCAT_PACK_MANIFEST",str(tmp_path/"absent.json"))
    assert clinical.model_pack() is None


def test_pack_absence_does_not_gate_independent_medspacy(monkeypatch):
    monkeypatch.setattr(clinical,"model_pack",lambda:None)
    from app.services import model_usage_policy
    requested=[]
    def gate(identity):
        requested.append(identity)
        return {"allowed":identity=="medspacy_context_adapter","blockers":["MISSING_MEDCAT"]}
    monkeypatch.setattr(model_usage_policy,"registered_model_usage_gate",gate)
    def worker(text,spans,pack):
        assert pack is None
        return {"tools":{"medspacy":{"version":"SYNTHETIC_SOFTWARE_CONTROL"}},"context":[],"medcat":None}
    concepts,provenance=clinical.analyse("Synthetic report",[],worker)
    assert requested==["medspacy_context_adapter"] and concepts==[]
    assert provenance["status"]=="COMPLETED" and provenance["medcat"]["status"]=="MEDCAT_MODEL_PACK_UNAVAILABLE"


def test_capability_status_does_not_confuse_medspacy_runtime_with_medcat_pack(monkeypatch):
    from app.services import model_registry
    monkeypatch.setattr(clinical,"enabled",lambda:True)
    monkeypatch.setattr(clinical,"model_pack",lambda:None)
    capabilities={row["capability_id"]:row for row in model_registry.get_capabilities()["capabilities"]}
    assert capabilities["medspacy"]["operational"] is True
    assert capabilities["medcat"]["operational"] is False
    assert capabilities["medcat"]["verification_status"]=="MEDCAT_MODEL_PACK_UNAVAILABLE"
