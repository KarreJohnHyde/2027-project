import copy
import pytest
from app.services.document_field_evaluation import Artifact,evaluate
from test_document_field_evaluation import artifacts


def fixture():
    gold,pred=artifacts()
    for artifact in (gold,pred):
        artifact['schema_version']='medtwin.document-fields.v2';artifact['matching_policy']='analyte_source_geometry'
        field=artifact['documents'][0]['fields'][0]
        field.update(analyte_key='glucose',bbox=[.1,.1,.5,.2],reference_low='1',reference_high='5',documented_flag='HIGH')
        artifact['documents'][0]['fields']=[copy.deepcopy(field),{**field,'field_key':'second','value':'9','bbox':[.1,.6,.5,.7]}]
    return gold,pred


def test_missing_first_repeat_does_not_shift_source_matching():
    gold,pred=fixture();pred['documents'][0]['fields']=pred['documents'][0]['fields'][1:]
    pred['documents'][0]['fields'][0]['field_key']='occurrence-one-from-extractor'
    result=evaluate(Artifact.model_validate(gold),Artifact.model_validate(pred))
    assert result['matched_fields']==result['joint_correct']==1
    assert result['missed_reference_fields']==1
    assert result['matching_policy']=='analyte_source_geometry'


def test_geometry_matching_never_uses_agreement_to_choose_pair():
    gold,pred=fixture()
    pred['documents'][0]['fields'][0]['value']='9'
    pred['documents'][0]['fields'][1]['value']='3'
    result=evaluate(Artifact.model_validate(gold),Artifact.model_validate(pred))
    assert result['matched_field_accuracy']['numeric']==0
    assert result['joint_correct']==0


def test_flags_and_intervals_are_scored_and_boxes_required_for_repeats():
    gold,pred=fixture();pred['documents'][0]['fields'][0]['documented_flag']=None
    pred['documents'][0]['fields'][1]['reference_high']='8'
    result=evaluate(Artifact.model_validate(gold),Artifact.model_validate(pred))
    assert result['matched_field_accuracy']['documented_flag']==.5
    assert result['matched_field_accuracy']['reference_high']==.5
    pred['documents'][0]['fields'][1]['bbox']=None
    with pytest.raises(ValueError,match='SOURCE_BOXES_REQUIRED'):
        evaluate(Artifact.model_validate(gold),Artifact.model_validate(pred))
