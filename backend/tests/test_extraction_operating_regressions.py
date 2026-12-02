import pytest
from app.services.nlp_processor import extract_numeric_measurements


@pytest.mark.parametrize('newline',['\n','\r\n'])
def test_thousands_comparators_references_and_flags_retain_source_identity(newline):
    text=newline.join(['Platelet count 250,000 /uL (150000 - 450000)',
        'Vitamin D (25-OH): 18.4 ng/mL (30 - 100) L','Albumin 4.2 g/dL (3.5 - 5.2)',
        'eGFR >90 mL/min/1.73m2'])
    results=extract_numeric_measurements(text)
    values={r['name']:r for r in results}
    assert values['platelet_count']['value']==250000
    assert values['vitamin_d_25oh']['documented_flag']=='LOW'
    assert (values['albumin']['reference_low'],values['albumin']['reference_high'])==(3.5,5.2)
    assert values['egfr_documented']['result_operator']=='>'
    assert all(text[r['source_span_start']:r['source_span_end']]==r['source_span'] for r in results)
