from app.services.model_registry import list_models
from tests.private_artifacts import require_model_artifacts


def test_catalogue_does_not_confuse_research_gate_and_real_execution_path():
    # Execution states below depend on each frozen checkpoint being present; they stay out of the public repository.
    require_model_artifacts("heart_failure_survival_cox", "ecg_mitbih_beat_classifier", "tabular_cervical_biopsy_uci",
                            "pbc_mayo_survival_cox")
    models={m['model_id']:m for m in list_models()['models']}
    for identity in ['heart_failure_survival_cox','ecg_mitbih_beat_classifier','tabular_cervical_biopsy_uci']:
        assert models[identity]['execution']['state']=='EVALUATION_ONLY'
        assert not models[identity]['execution']['can_run_new_inputs']
    assert models['pbc_mayo_survival_cox']['execution']['workflow']=='/risk'
    assert models['pbc_mayo_survival_cox']['execution']['can_run_new_inputs']
    assert models['brain_imaging_adapter']['execution']['state']=='LEGACY_PLACEHOLDER'
    assert 'brain_ct_rsna_ich_classifier' in models['brain_imaging_adapter']['execution']['alternatives']
    assert models['medcat_adapter']['execution']['state']=='MEDCAT_MODEL_PACK_UNAVAILABLE'
    assert not models['ct_kidney_tumour_segresnet']['execution']['can_run_new_inputs']
