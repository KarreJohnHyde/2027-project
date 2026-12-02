"""Source joins cannot silently change labels, clinical features or grouping."""
import copy

import pytest

from scripts import register_pad_dataset as registration


def cohort(tmp_path):
    metadata, prepared, images = [], [], []
    for index, label, split in ((0, 'NEV', 'train'), (1, 'ACK', 'val')):
        path = tmp_path / f'{index}.png'
        path.write_bytes(b'source image bytes ' + bytes([index]))
        patient = f'patient-{index}'
        metadata.append({'img_id': path.name, 'patient_id': patient, 'lesion_id': str(index),
                         'diagnostic': label, 'age': '40', 'region': 'ARM', 'biopsed': 'FALSE'})
        prepared.append({'image_path': str(path), 'patient_id': patient, 'lesion_id': str(index),
                         'label': label, 'features': {'age': '40', 'region': 'ARM'}, 'split': split,
                         'image_sha256': registration.sha256_file(path)})
        images.append({'entry': path.name, 'path': str(path), 'label': registration.CLASS_NAMES[label],
                       'group_id': patient, 'split': split})
    return metadata, prepared, images


def test_source_clinical_and_image_views_join_exactly(tmp_path):
    raw, prepared, images = cohort(tmp_path)
    result = registration.validate_join(raw, prepared, images)
    assert result['rows'] == result['publisher_patient_keys'] == 2
    assert result['per_split'] == {'train': 1, 'val': 1}
    assert result['clinical_annotations_newly_adjudicated'] == 0


@pytest.mark.parametrize('change,reason', [
    ('label', 'SOURCE_PATIENT_LESION_OR_LABEL'),
    ('feature', 'CLINICAL_FEATURE_SOURCE'),
    ('identifier', 'OUTCOME_OR_IDENTIFIER_FEATURE'),
    ('image', 'IMAGE_MANIFEST_JOIN'),
    ('bytes', 'SOURCE_IMAGE_HASH_CHANGED'),
    ('group', 'SOURCE_PATIENT_OR_CONTENT_CROSSES_SPLITS'),
])
def test_corrupt_or_leaking_joins_fail_closed(tmp_path, change, reason):
    raw, prepared, images = cohort(tmp_path)
    if change == 'label': prepared[0]['label'] = 'BCC'
    if change == 'feature': prepared[0]['features']['age'] = '41'
    if change == 'identifier':
        raw[0]['patient_id'] = prepared[0]['patient_id']
        prepared[0]['features']['patient_id'] = raw[0]['patient_id']
    if change == 'image': images[0]['label'] = 'melanoma'
    if change == 'bytes': prepared[0]['image_sha256'] = '0' * 64
    if change == 'group':
        prepared[1]['patient_id'] = raw[1]['patient_id'] = images[1]['group_id'] = prepared[0]['patient_id']
    with pytest.raises(ValueError, match=reason):
        registration.validate_join(raw, prepared, images)


def test_append_preserves_existing_registry_and_refuses_duplicate_identity():
    original = {'generated_at': 'dated source', 'datasets': [{'id': 'existing', 'operator_hold': True}]}
    before = copy.deepcopy(original)
    result = registration.append_record(original, {'id': registration.DATASET_ID})
    assert original == before and result['datasets'][0] == before['datasets'][0]
    with pytest.raises(ValueError, match='ALREADY_REGISTERED'):
        registration.append_record(result, {'id': registration.DATASET_ID, 'training_eligible': True})
