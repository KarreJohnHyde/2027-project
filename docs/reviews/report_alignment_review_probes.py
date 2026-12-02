"""Independent review probes for backend/app/services/report_alignment.py (Claude Code, 26 November 2026).

Not collected by the normal test runs (no test_ prefix; docs/ is outside the test paths). Run explicitly from backend/:

    ..\\.venv\\Scripts\\python.exe -m pytest ..\\docs\\reviews\\report_alignment_review_probes.py -p no:cacheprovider -o addopts=

Synthetic evidence nodes only. One baseline pair must align; every other probe changes one condition that V11 says must
never count as corroboration (another examination, the same source file, a side or site, history, family, uncertainty,
inactive or under-correction evidence) and checks that it does not.
"""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from app.services.cxr_research import MODEL_ID as CHEST  # noqa: E402
from app.services.report_alignment import align, native_claims  # noqa: E402


def chest_claims(above=True):
    output = {"type": "chest_radiograph_findings",
              "findings": [{"finding": "Effusion", "above_operating_point": above, "score": 0.91, "weak": False}]}
    return native_claims(CHEST, output)


def statement(**change):
    node = {"id": "statement:7", "kind": "statement", "label": "pleural effusion", "assertion": "AFFIRMED", "examination_id": 1,
            "source_span": "small left pleural effusion" if change.get("laterality") else "pleural effusion", "source_file_id": 11,
            "source_page": 1,
            "details": {"active_evidence": True, "source_modality": "REPORT", "experiencer": "PATIENT", "temporality": "CURRENT",
                        "certainty": "CERTAIN", "category": "FINDING", "laterality": None, "correction_state": None,
                        "anatomical_site": None, "anatomy_system": chest_claims()[0]["systems"][0], "source_file_sha256": "a" * 64}}
    for key, value in change.items():
        (node["details"] if key in node["details"] else node)[key] = value
    return node


def finding(claims=None, **change):
    node = {"kind": "finding", "finding_id": 3, "examination_id": 1, "source_file_id": 12,
            "details": {"active_evidence": True, "comparable_model_outputs": chest_claims() if claims is None else claims,
                        "source_file_sha256": "b" * 64, "run_id": 5, "category": "FINDING", "model_provenance": {"model_id": CHEST}}}
    for key, value in change.items():
        (node["details"] if key in node["details"] else node)[key] = value
    return node


def pairs(report, model):
    return align({"statement": report, "finding": model}, maximum=50)[0]


def test_baseline_same_examination_pair_is_concordant_and_cites_both_sources():
    [item] = pairs(statement(), finding())
    assert item["review_flag"] == "CONCORDANT" and item["report_upload_id"] == 11 and item["model_upload_id"] == 12
    assert item["report_quote"] == "pleural effusion" and item["neither_source_overwritten"] is True


@pytest.mark.parametrize("report, model", [
    (statement(examination_id=2), finding()),                       # another examination (another date/study)
    (statement(examination_id=None), finding()),                    # statement not tied to an examination
    (statement(), finding(examination_id=None)),                    # finding not tied to an examination
    (statement(source_file_sha256="b" * 64), finding()),            # the same source file on both sides
    (statement(laterality="LEFT"), finding()),                      # a side the whole-image label cannot confirm
    (statement(anatomical_site="left lower lobe"), finding()),      # a narrower site
    (statement(temporality="HISTORICAL"), finding()),               # past, not current
    (statement(experiencer="FAMILY"), finding()),                   # family history
    (statement(certainty="POSSIBLE"), finding()),                   # uncertain
    (statement(active_evidence=False), finding()),                  # withdrawn statement
    (statement(), finding(active_evidence=False)),                  # withdrawn finding
    (statement(correction_state="CORRECTION_PROPOSED"), finding()),  # statement under correction
    (statement(source_modality="MODEL"), finding()),                # not a report statement
    (statement(category="MEDICATION"), finding()),                  # not a finding or condition
    (statement(label="pneumothorax"), finding()),                   # a different entity
])
def test_non_corroborating_combinations_are_never_paired(report, model):
    assert pairs(report, model) == []


def test_opposing_assertions_are_discordant_and_label_case_does_not_matter():
    [negated] = pairs(statement(assertion="NEGATED"), finding())
    assert negated["is_discordant"] is True and negated["review_flag"] == "REVIEW_DISCORDANCE"
    [below] = pairs(statement(assertion="NEGATED"), finding(claims=chest_claims(above=False)))
    assert below["review_flag"] == "CONCORDANT"
    [cased] = pairs(statement(label="Pleural Effusion"), finding())
    assert cased["review_flag"] == "CONCORDANT"


def test_the_comparison_limit_is_reported():
    nodes = {f"s{i}": statement(id=f"statement:{i}") for i in range(3)}
    nodes["f"] = finding()
    items, truncated = align(copy.deepcopy(nodes), maximum=2)
    assert len(items) == 2 and truncated is True


# Extension (Claude Code, 26 November 2026, after the owner's "extend the alignment tests"). Same synthetic nodes only.

GI, FRACTURE = "gi_kvasir_v2_classifier", "bone_fracture_detector"


def gi_claims(top_class="polyps", probability=0.8):
    return native_claims(GI, {"type": "classification", "top_class": top_class, "top_probability": probability})


def fracture_claims(boxes):
    return native_claims(FRACTURE, {"type": "detection", "class": "fracture", "boxes": boxes})


@pytest.mark.parametrize("entry", [
    {"finding": "Effusion", "above_operating_point": True, "score": 0.91, "weak": True},      # weak label
    {"finding": "Effusion", "above_operating_point": True, "score": 0.91},                    # weak flag missing
    {"finding": "Effusion", "above_operating_point": "true", "score": 0.91, "weak": False},   # not a boolean
    {"finding": "Effusion", "above_operating_point": True, "score": float("nan"), "weak": False},
    {"finding": "Effusion", "above_operating_point": True, "score": 1.5, "weak": False},      # not a probability
    {"finding": "Effusion", "above_operating_point": True, "score": True, "weak": False},     # a boolean is not a score
    {"finding": "Unmapped label", "above_operating_point": True, "score": 0.9, "weak": False},
    "Effusion",                                                                                # not a record
])
def test_unusable_chest_outputs_give_no_comparable_claim(entry):
    assert native_claims(CHEST, {"type": "chest_radiograph_findings", "findings": [entry]}) == []


def test_claims_need_the_mapped_model_output_type_and_a_finite_score():
    output = {"type": "chest_radiograph_findings", "findings": [{"finding": "Effusion", "above_operating_point": True, "score": 0.9, "weak": False}]}
    assert native_claims("another_model", output) == [] and native_claims(CHEST, {**output, "type": "classification"}) == []
    assert native_claims(CHEST, {**output, "findings": "Effusion"}) == []
    assert gi_claims(probability=float("inf")) == [] and gi_claims(top_class="normal-cecum") == []
    assert native_claims(FRACTURE, {"type": "detection", "class": "dislocation",
                                    "boxes": [{"score": 0.9, "above_display_threshold": True}]}) == []


def test_every_mapped_comparison_term_is_already_casefolded():
    # Statement keys are casefolded and claim terms are looked up as they are, so an uppercase term would never pair.
    from app.services.cxr_research import REPORT_ENTITIES
    terms = [term for entity_terms, _systems in REPORT_ENTITIES.values() for term in entity_terms]
    terms += [claim_term for claims in (gi_claims("polyps"), gi_claims("esophagitis"),
                                        fracture_claims([{"score": 0.9, "above_display_threshold": True}]))
              for claim in claims for claim_term in claim["terms"]]
    assert terms and [term for term in terms if term != term.casefold()] == []


def test_gi_and_fracture_compare_positive_outputs_only():
    """Executable form of the review observation: a negative GI or fracture output gives no claim, so it is never
    shown as agreeing with a negated report. The user interface must not present 'no discordance' as concordance."""
    polyp = {"label": "polyp", "anatomy_system": "intestines", "source_span": "no polyp seen"}
    gi_finding = {"model_provenance": {"model_id": GI}}
    [item] = pairs(statement(assertion="NEGATED", **polyp), finding(claims=gi_claims(), **gi_finding))
    assert item["review_flag"] == "REVIEW_DISCORDANCE" and item["model_reading"] == "Highest-scoring image class"
    assert pairs(statement(assertion="NEGATED", **polyp), finding(claims=gi_claims("normal-cecum"), **gi_finding)) == []
    fracture = {"label": "fracture", "anatomy_system": "skeletal", "source_span": "no fracture"}
    below_only = fracture_claims([{"score": 0.4, "above_display_threshold": False}])
    assert below_only == [] and pairs(statement(assertion="NEGATED", **fracture),
                                      finding(claims=below_only, model_provenance={"model_id": FRACTURE})) == []
    [claim] = fracture_claims([{"score": 0.4, "above_display_threshold": False}, {"score": 0.7, "above_display_threshold": True},
                               {"score": 0.9, "above_display_threshold": True}, "not a box", {"score": 2.0, "above_display_threshold": True}])
    assert claim["positive"] is True and claim["score"] == 0.9  # the largest valid above-threshold score


@pytest.mark.parametrize("report", [
    statement(assertion="UNCERTAIN"),        # neither affirmed nor negated
    statement(source_span=""),               # nothing to quote
    statement(anatomy_system="cardiac"),     # another system than the model's
    statement(anatomy_system=None),          # system dropped because the site or entity was corrected
    statement(category="PROCEDURE"),         # not a finding or condition
])
def test_more_statements_that_must_never_pair(report):
    assert pairs(report, finding()) == []


def test_definite_conditions_pair_and_each_statement_pairs_separately():
    [item] = pairs(statement(certainty="DEFINITE", category="CONDITION"), finding())
    assert item["review_flag"] == "CONCORDANT"
    nodes = {"s1": statement(id="statement:1"), "s2": statement(id="statement:2", assertion="NEGATED"), "f": finding()}
    items, truncated = align(nodes, maximum=50)
    assert truncated is False and sorted((i["report_statement_id"], i["review_flag"]) for i in items) == [
        (1, "CONCORDANT"), (2, "REVIEW_DISCORDANCE")]


def test_a_zero_limit_reports_truncation_only_when_a_pair_exists():
    assert align({"s": statement(), "f": finding()}, maximum=0) == ([], True)
    assert align({"s": statement(label="pneumothorax"), "f": finding()}, maximum=0) == ([], False)


def test_current_views_withhold_embedded_snapshots_without_changing_the_stored_output():
    from app.services.report_alignment import current_comparison_provenance
    stored = {"model_id": CHEST, "output": {"type": "chest_radiograph_findings", "report_comparison": [{"statement": 1}]}}
    original = copy.deepcopy(stored)
    view = current_comparison_provenance(stored)
    assert view["output"]["report_comparison"] == [] and view["output"]["report_comparison_source"] == "LIVE_CASE_CONCORDANCE"
    assert stored == original  # the recorded inference output is untouched
    other = {"output": {"type": "classification"}}
    assert current_comparison_provenance(other) is other and current_comparison_provenance(None) is None
