"""Extraction gaps found on the owner's photographed packets, reproduced with synthetic text only."""
import pytest

from app.services.nlp_processor import extract_clinical_statements, extract_numeric_measurements, extract_qualitative_results
from app.services.terminology import convert


def values(text: str) -> dict:
    return {item["name"]: (item["value"], item["unit"]) for item in extract_numeric_measurements(text)}


def test_printed_ecg_values_including_the_qt_qtc_pair():
    found = values("12 LEAD ECG\nVent. rate 72 BPM\nPR interval 160 ms\nQRS duration 92 ms\nQT/QTc 380/412 ms\n")
    assert found == {"ventricular_rate": (72.0, "bpm"), "pr_interval": (160.0, "ms"), "qrs_duration": (92.0, "ms"),
                     "qt_interval": (380.0, "ms"), "qtc_interval": (412.0, "ms")}


def test_qrs_axis_is_not_a_duration():
    assert "qrs_duration" not in values("QRS axis 45 degrees\n")


def test_echo_m_mode_dimensions_and_their_unit_conversion():
    found = values("M-MODE\nIVSd 1.1 cm\nLVIDd 4.9 cm\nLVPWd 1.0 cm\nLVIDs 3.2 cm\nFS 35 %\nLA 3.6 cm\nAO 2.9 cm\nEF 62 %\n")
    assert found["ivs_diastole"] == (1.1, "cm") and found["lvid_diastole"] == (4.9, "cm") and found["lvid_systole"] == (3.2, "cm")
    assert found["lvpw_diastole"] == (1.0, "cm") and found["fractional_shortening"] == (35.0, "%")
    assert found["left_atrium_diameter"] == (3.6, "cm") and found["aortic_root_diameter"] == (2.9, "cm") and found["ejection_fraction"] == (62.0, "%")
    assert convert("lvid_diastole", 4.9, "cm", "mm") == pytest.approx(49.0)


@pytest.mark.parametrize("text,name,value", [
    ("COMPLETE BLOOD COUNT\nRDW (SD)    42.5   fL   39.0 - 46.0\n", "rdw_sd", 42.5),
    ("ESR\nONE HOUR READING     15     mm/hr     0 - 20\n", "esr", 15.0),
    ("FIRST HOUR READING 22 mm/hr\n", "esr", 22.0),
])
def test_cbc_and_esr_label_variants(text, name, value):
    assert values(text)[name][0] == value


URINE = ("URINE ROUTINE EXAMINATION\nPHYSICAL EXAMINATION\nColour      Pale yellow\nAppearance   Clear\n"
         "CHEMICAL EXAMINATION\nProtein      Nil\nGlucose      Trace\nKetone bodies   Absent\n"
         "MICROSCOPIC EXAMINATION\nPus cells    2-3  /hpf\nRBCs     Nil  /hpf\nEpithelial cells   Few\n"
         "LIVER FUNCTION TEST\nTotal protein   7.1 g/dL\n")


def test_urinalysis_rows_are_statements_with_the_printed_result():
    rows = {item["entity"]: item for item in extract_qualitative_results(URINE)}
    assert rows["Urine protein"]["negation"] == "NEGATED" and rows["Urine ketones"]["negation"] == "NEGATED"
    assert rows["Urine glucose"]["negation"] == "AFFIRMED" and rows["Urine glucose"]["cues"][0]["text"] == "Trace"
    assert rows["Urine pus cells"]["cues"][0]["text"] == "2-3  /hpf" and rows["Urine red cells"]["negation"] == "NEGATED"
    assert rows["Urine colour"]["cues"][0]["text"] == "Pale yellow" and rows["Urine epithelial cells"]["cues"][0]["text"] == "Few"
    for item in rows.values():
        assert URINE[item["source_span_start"]:item["source_span_end"]] == item["source_span"]
        cue = item["cues"][0]
        assert URINE[cue["start"]:cue["end"]] == cue["text"]
    # The liver panel's numeric total protein is a measurement, not a urine row.
    assert len([item for item in rows.values() if item["entity"] == "Urine protein"]) == 1
    assert values(URINE)["total_protein"] == (7.1, "g/dL")


def test_no_urine_statement_without_a_urine_section():
    assert extract_qualitative_results("LIVER FUNCTION TEST\nProtein      Nil\n") == []


def test_symptoms_are_extracted_with_their_assertion():
    found = {item["entity"]: item["negation"] for item in extract_clinical_statements(
        "HISTORY:\nComplaints of memory impairment, neck pain and numbness of the left hand. Headache for two weeks. "
        "Denies chest pain or palpitations.\n")}
    assert found["Memory impairment"] == found["Neck pain"] == found["Numbness or tingling"] == found["Headache"] == "AFFIRMED"
    assert found["Chest pain"] == found["Palpitations"] == "NEGATED"


def test_a_glued_copy_with_ocr_letter_drops_still_yields_the_findings():
    found = {item["entity"]: item for item in extract_clinical_statements("FINDINGS:\nRighthighparietallobeHemorrhagiccontusonwithmildperilesonaldema\n")}
    assert found["Cerebral contusion"]["laterality"] == "right" and found["Cerebral oedema"]["negation"] == "AFFIRMED"


def test_prefixed_urine_rows_count_and_other_specimens_and_pages_end_the_section():
    rows = extract_qualitative_results("URINE ROUTINE\nUrine protein: Nil\nCSF ANALYSIS\nProtein   Negative\n")
    assert [item["entity"] for item in rows] == ["Urine protein"] and rows[0]["negation"] == "NEGATED"
    text = "URINE ROUTINE\nProtein   Nil\nPAGE TWO\nProtein   Trace\n"
    assert len(extract_qualitative_results(text, page_starts=[0, text.index("PAGE TWO")])) == 1


def test_a_urine_report_continued_on_the_next_page_is_read_on_both_pages():
    text = "URINE ROUTINE\nProtein   Nil\nPAGE TWO\nUrine Deposits\nRBC 1.2 cells/hpf 0-2\nPus cells 0.0 cells/hpf 0-5\nCasts Occasional ABSENT\n"
    rows = {item["entity"]: item for item in extract_qualitative_results(text, page_starts=[0, text.index("PAGE TWO")])}
    assert set(rows) == {"Urine protein", "Urine red cells", "Urine pus cells", "Urine casts"}
    assert rows["Urine red cells"]["negation"] == "AFFIRMED"
    # A count of zero is an absent finding; a range that starts at zero is not.
    assert rows["Urine pus cells"]["negation"] == "NEGATED"
    assert extract_qualitative_results("URINE ROUTINE\nPus cells 0-1 /hpf\n")[0]["negation"] == "AFFIRMED"


def test_urine_rows_with_a_urine_prefix_and_ph_and_specific_gravity_are_read():
    rows = {item["entity"]: item for item in extract_qualitative_results(
        "URINE ROUTINE\nReaction(pH) 6.0 4.6-8.0\nSpecific Gravity 1.015 1.003-1.030\nUrine Ketone Absent ABSENT\nUrine Bile Salts Absent ABSENT\n"
        "Method:protein error of pH indicator\n")}
    assert set(rows) == {"Urine pH", "Urine specific gravity", "Urine ketones", "Urine bile pigment / bilirubin"}
    assert rows["Urine pH"]["cues"][0]["text"] == "6.0 4.6-8.0" and rows["Urine ketones"]["negation"] == "NEGATED"


@pytest.mark.parametrize("result,negation", [
    ("0 /hpf", "NEGATED"), ("0.0 cells/hpf 0-5", "NEGATED"), ("0,5 cells/hpf", "AFFIRMED"), ("0.5 cells/hpf", "AFFIRMED"),
    ("0\u20141 /hpf", "AFFIRMED"), ("0 - 1 /hpf", "AFFIRMED"), ("0 to 1 /hpf", "AFFIRMED"), ("0 1 /hpf", "AFFIRMED"),
])
def test_only_a_complete_zero_count_is_an_absent_urine_finding(result, negation):
    [row] = extract_qualitative_results(f"URINE ROUTINE\nPus cells {result}\n")
    assert row["negation"] == negation


@pytest.mark.parametrize("line", ["Ph: [REDACTED_PHONE]", "Ph: 5550100199", "Ph: 6-5550100", "Ph: 6 5550100", "Ph: 6 - 5550100", "Reaction(pH)\n6.0", "Specific Gravity\n1.015"])
def test_a_urine_ph_or_gravity_row_needs_its_own_number(line):
    assert extract_qualitative_results(f"URINE ROUTINE\n{line}\n") == []


def test_a_ph_that_is_not_labelled_as_urine_is_not_a_urine_result():
    rows = extract_qualitative_results("URINE ROUTINE\nProtein Nil\nUrine pH 6.0\nBLOOD GAS ANALYSIS\nSample: Arterial blood\npH 7.28 7.35-7.45\n")
    assert [(row["entity"], row["cues"][0]["text"]) for row in rows] == [("Urine protein", "Nil"), ("Urine pH", "6.0")]


def test_a_posterior_wall_outside_the_heart_is_not_an_lv_measurement():
    assert "lvpw_diastole" not in values("Gallbladder posterior wall 3 mm thick.\n")
    assert values("LV posterior wall 1.0 cm\n")["lvpw_diastole"] == (1.0, "cm")
