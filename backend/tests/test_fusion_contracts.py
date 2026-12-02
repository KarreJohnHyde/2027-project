"""META-05 evidence contracts: alignment never fuses, never double-counts, and refuses incompatible evidence.
Synthetic items only; software behaviour, not fusion accuracy."""
from datetime import datetime, timezone

import pytest

from app.services.fusion_contracts import (EvidenceItem, FusionQuery, LearnedFusionModel, align, learned_fusion_decision,
                                           learned_fusion_refusals)

T = datetime(2026, 3, 1, tzinfo=timezone.utc)
Q = FusionQuery(patient_ref="case:1", case_id=1, finding="Fracture", structure="radius", laterality="LEFT")


def item(source, modality="XRAY", assertion="PRESENT", **kw):
    base = dict(patient_ref="case:1", case_id=1, examination_id=5, source_id=source, modality=modality,
                output_type="DETECTION", structure="radius", laterality="LEFT", finding="Fracture",
                assertion=assertion, observed_at=T)
    base.update(kw)
    return EvidenceItem(**base)


def test_two_independent_sources_that_agree_are_concordant_but_never_fused():
    result = align(Q, [item("xray-1", confidence=0.8, confidence_semantics="RAW_SCORE"),
                       item("report-1", "REPORT", output_type="REPORT_STATEMENT")])
    assert result["status"] == "CONCORDANT_PRESENT" and result["independent_lineages"] == 2
    assert result["combined_probability"] is None and result["method"] == "DETERMINISTIC_ALIGNMENT_NOT_LEARNED_FUSION"
    assert result["uncalibrated_confidences"] == 1
    assert result["learned_fusion"]["status"] == "DECLINED"


def test_a_report_read_from_the_same_scan_is_one_lineage_not_corroboration():
    result = align(Q, [item("xray-1"), item("report-1", "REPORT", output_type="REPORT_STATEMENT", derived_from=("xray-1",))])
    assert result["status"] == "SINGLE_LINEAGE" and result["independent_lineages"] == 1
    # Two model outputs on the same upload share that upload as their root.
    shared = align(Q, [item("finding:1", derived_from=("upload:9",)), item("finding:2", derived_from=("upload:9",))])
    assert shared["independent_lineages"] == 1


def test_duplicates_are_excluded_and_conflicting_duplicates_flagged():
    result = align(Q, [item("xray-1"), item("xray-1")])
    assert result["independent_lineages"] == 1
    assert {"source_id": "xray-1", "reasons": ["DUPLICATE_EVIDENCE"]} in result["excluded"]
    clash = align(Q, [item("xray-1"), item("xray-1", assertion="ABSENT")])
    assert clash["excluded"][0]["reasons"] == ["CONFLICTING_DUPLICATE_SOURCE_ID"]


def test_present_against_absent_is_a_preserved_conflict():
    result = align(Q, [item("xray-1"), item("ct-1", "CT", assertion="ABSENT")])
    assert result["status"] == "CONFLICTING"
    assert result["conflicts"] == {"present_lineages": ["xray-1"], "absent_lineages": ["ct-1"]}
    internal = align(Q, [item("xray-1"), item("report-1", "REPORT", assertion="ABSENT", derived_from=("xray-1",))])
    assert internal["status"] == "CONFLICTING" and internal["lineages"][0]["assertion"] == "INTERNALLY_CONFLICTING"


def test_evidence_from_another_patient_refuses_the_whole_question():
    result = align(Q, [item("xray-1"), item("xray-2", patient_ref="case:2")])
    assert result["status"] == "REFUSED" and result["reasons"] == ["DIFFERENT_PATIENT_EVIDENCE"]


@pytest.mark.parametrize("kwargs,reason", [
    ({"case_id": 2}, "DIFFERENT_CASE"),
    ({"finding": "Effusion"}, "DIFFERENT_FINDING"),
    ({"structure": "ulna"}, "INCOMPATIBLE_ANATOMICAL_STRUCTURE"),
    ({"structure": None}, "STRUCTURE_NOT_ESTABLISHED"),
    ({"laterality": "RIGHT"}, "INCORRECT_LATERALITY"),
    ({"laterality": "UNKNOWN"}, "LATERALITY_UNKNOWN"),
    ({"modality": "PET"}, "UNSUPPORTED_MODALITY"),
    ({"output_type": "SALIENCY"}, "UNSUPPORTED_OUTPUT_TYPE"),
    ({"observed_at": datetime(2026, 3, 1)}, "TIMESTAMP_WITHOUT_TIMEZONE"),
    ({"input_eligibility": "OUT_OF_DISTRIBUTION"}, "INPUT_OUT_OF_DISTRIBUTION"),
    ({"evaluation_status": "FAILED_EVALUATION"}, "MODEL_FAILED_EVALUATION"),
    ({"confidence": 1.5, "confidence_semantics": "RAW_SCORE"}, "INVALID_CONFIDENCE"),
    ({"confidence": 0.7}, "CONFIDENCE_WITHOUT_SEMANTICS"),
    ({"confidence": 0.7, "confidence_semantics": "CALIBRATED_PROBABILITY"}, "CALIBRATED_CLAIM_WITHOUT_CALIBRATION_VERSION"),
    ({"value": 3.2}, "VALUE_WITHOUT_UNIT"),
])
def test_incompatible_items_are_excluded_with_a_reason(kwargs, reason):
    result = align(Q, [item("x", **kwargs)])
    assert result["status"] == "NO_ELIGIBLE_EVIDENCE" and reason in result["excluded"][0]["reasons"]


def test_time_window_and_units():
    windowed = FusionQuery("case:1", 1, "Fracture", "radius", "LEFT", index_date=T, window_days=30)
    late = item("x", observed_at=datetime(2026, 6, 1, tzinfo=timezone.utc))
    assert "OUTSIDE_TIME_WINDOW" in align(windowed, [late])["excluded"][0]["reasons"]
    assert "TIMESTAMP_REQUIRED_FOR_TIME_WINDOW" in align(windowed, [item("y", observed_at=None)])["excluded"][0]["reasons"]
    labs = align(Q, [item("lab-1", "LAB", output_type="LAB_VALUE", value=1.2, unit="mg/dL"),
                     item("lab-2", "LAB", output_type="LAB_VALUE", value=106.0, unit="umol/L")])
    assert labs["status"] == "NO_ELIGIBLE_EVIDENCE"
    assert all(e["reasons"] == ["INCOMPATIBLE_UNITS"] for e in labs["excluded"])


def _model(**overrides):
    base = dict(model_id="synthetic-fusion", version="1", architecture="late", endpoint="fracture",
                modalities=frozenset({"XRAY", "REPORT"}), matched_patients_development=400,
                matched_patients_evaluation=200, patient_separated=True, dataset_rights_verified=True,
                best_unimodal_metric=0.80, fused_metric=0.86, fused_minus_unimodal_ci95=(0.02, 0.10),
                missing_modality_tested=True, calibration_artifact="cal-v1", independent_evaluation="eval-v1")
    base.update(overrides)
    return LearnedFusionModel(**base)


def test_learned_fusion_is_declined_until_every_requirement_holds():
    assert learned_fusion_decision({"XRAY", "REPORT"})["reasons"] == ["NO_VALIDATED_FUSION_MODEL_FOR_THESE_MODALITIES"]
    assert learned_fusion_decision({"XRAY", "REPORT"}, registry={"m": _model()})["status"] == "AVAILABLE"
    weak = _model(fused_minus_unimodal_ci95=(-0.01, 0.06))
    assert learned_fusion_refusals(weak) == ["NO_DEMONSTRATED_GAIN_OVER_BEST_UNIMODAL_BASELINE"]
    declined = learned_fusion_decision({"XRAY", "REPORT"}, registry={"m": weak})
    assert declined["status"] == "DECLINED" and declined["reasons"] == ["NO_DEMONSTRATED_GAIN_OVER_BEST_UNIMODAL_BASELINE"]
    for overrides, reason in (({"patient_separated": False}, "COHORTS_NOT_PATIENT_SEPARATED"),
                              ({"dataset_rights_verified": False}, "DATASET_RIGHTS_NOT_VERIFIED"),
                              ({"missing_modality_tested": False}, "MISSING_MODALITY_BEHAVIOUR_UNTESTED"),
                              ({"calibration_artifact": None}, "NOT_CALIBRATED"),
                              ({"independent_evaluation": None}, "NO_INDEPENDENT_EVALUATION"),
                              ({"matched_patients_evaluation": 0}, "NO_MATCHED_PATIENT_COHORT"),
                              ({"modalities": frozenset({"XRAY"})}, "FUSION_NEEDS_TWO_OR_MORE_MODALITIES"),
                              ({"architecture": "magic"}, "UNKNOWN_FUSION_ARCHITECTURE")):
        assert reason in learned_fusion_refusals(_model(**overrides))


def test_stored_findings_map_conservatively_and_same_upload_findings_share_one_lineage(client, db_session, test_users, tmp_path):
    from app.models.entities import Finding, ModalityType
    from tests.conftest import get_auth_headers
    from tests.test_heterogeneous_evidence import case_and_upload

    user = test_users["clinician_a"]
    case, upload, finding = case_and_upload(db_session, user, tmp_path)
    finding.raw_confidence = 0.91
    db_session.add(Finding(case_id=case.id, inference_run_id=finding.inference_run_id, modality=ModalityType.REPORT,
                           category="Report", label=finding.label, mapping_status="L1", is_demo=False))
    db_session.commit()
    body = client.get(f"/api/v1/cases/{case.id}/evidence-alignment", headers=get_auth_headers(user)).json()
    result = body["alignments"][finding.label]
    assert result["status"] == "SINGLE_LINEAGE" and result["independent_lineages"] == 1
    assert result["lineages"][0]["root_source_id"] == f"upload:{upload.id}"
    scored = [i for i in result["lineages"][0]["items"] if i["confidence"] is not None]
    assert scored == [{**scored[0], "confidence": 0.91, "confidence_semantics": "RAW_SCORE", "calibration_version": None,
                       "evaluation_status": "UNVALIDATED"}]
    assert result["combined_probability"] is None and result["learned_fusion"]["status"] == "DECLINED"


def test_case_alignment_api_is_read_only_and_never_fuses(client, test_users):
    from tests.conftest import get_auth_headers

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-META05"}).json()["id"]
    response = client.get(f"/api/v1/cases/{case_id}/evidence-alignment", headers=headers)
    assert response.status_code == 200
    assert response.json() == {"case_id": case_id, "method": "DETERMINISTIC_ALIGNMENT_NOT_LEARNED_FUSION",
                               "alignments": {}, "stored": False}
    other = get_auth_headers(test_users["clinician_b"])
    assert client.get(f"/api/v1/cases/{case_id}/evidence-alignment", headers=other).status_code in (403, 404)
