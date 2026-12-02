import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/"backend"))
from scripts.document_extraction_stress import write_text_pdf
from scripts.production_report_adapter import predict_full_report


def test_production_pipeline_localizes_unique_embedded_quote_without_retaining_cache(tmp_path):
    from app import config
    before=config.UPLOAD_DIR
    source=tmp_path/"synthetic.pdf"
    write_text_pdf([[('SYNTHETIC SOFTWARE TEST CLINICAL LABORATORY REPORT',[]),('Glucose 90 mg/dL',[])]],source)
    result=predict_full_report(source,hashlib.sha256(source.read_bytes()).hexdigest(),{1:(595,842)})[1]
    assert result["production_entrypoint"]=="analyze_clinical_report"
    glucose=next(r for r in result["fields"] if r["name"]=="glucose")
    assert glucose["value"]==90 and glucose["source_bbox"] is not None
    x0,y0,x1,y1=glucose["source_bbox"]
    assert 0<=x0<x1<=595 and 0<=y0<y1<=842
    assert config.UPLOAD_DIR==before


def test_production_adapter_preserves_software_capture_quarantine(tmp_path):
    source=tmp_path/"synthetic-ui.pdf"
    write_text_pdf([[('MedTwin AI Generated Clinical Dashboard',[]),('Model confidence 95%',[]),('Glucose 90 mg/dL',[])]],source)
    from app.services import page_classifier
    # Exercise the production quarantine on a deterministic software-page classification.
    from unittest.mock import patch
    # Page classification normally happens later; the source text itself also carries UI cues.
    with patch.object(page_classifier,'classify_page',return_value={'document_type':'SOFTWARE_SCREEN_CAPTURE'}):
        result=predict_full_report(source,hashlib.sha256(source.read_bytes()).hexdigest(),{1:(595,842)})[1]
    assert result['fields']==[]
