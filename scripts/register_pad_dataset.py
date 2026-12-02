"""Bind existing PAD sources to the task registry without changing model scores.

The source licence and existing owner research instruction are evidence, not new
clinical, privacy, commercial or derived-weight approvals. Original inputs and
historical reports remain untouched. --apply writes only the new canonical task.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sys
import zipfile

import google_crc32c

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from ml_training.common import sha256_file

DATASET_ID = 'pad-ufes-20'
TASK_ID = 'pad-ufes-20-clinical-classification'
SOURCE = ROOT / '_derived/datasets/multimodal/pad-ufes-20/samples.jsonl'
IMAGE_MANIFEST = ROOT / '_derived/datasets/pad-clinical-image/samples.csv'
VERIFICATION = ROOT / 'docs/validation/datasets/PAD_UFES20_SOURCE_VERIFICATION_2026-11-18.json'
CLASS_NAMES = {'ACK': 'actinic_keratosis', 'BCC': 'basal_cell_carcinoma', 'MEL': 'melanoma',
               'NEV': 'nevus', 'SCC': 'squamous_cell_carcinoma', 'SEK': 'seborrheic_keratosis'}


def validate_join(metadata: list[dict], prepared: list[dict], images: list[dict], *, check_image_hashes=True) -> dict:
    original = {row['img_id']: row for row in metadata}
    image_rows = {row['entry']: row for row in images}
    names = [Path(row['image_path']).name for row in prepared]
    if len(original) != len(metadata) or len(image_rows) != len(images) or len(set(names)) != len(names):
        raise ValueError('UNIQUE_SOURCE_AND_IMAGE_JOIN_KEYS_REQUIRED')
    if set(original) != set(names) or set(image_rows) != set(names):
        raise ValueError('SOURCE_PREPARED_AND_IMAGE_KEYS_MISMATCH')
    patient_splits, content_splits = defaultdict(set), defaultdict(set)
    patients, lesions, lesion_patients = set(), set(), defaultdict(set)
    for row in prepared:
        name = Path(row['image_path']).name
        raw, image = original[name], image_rows[name]
        if row['label'] not in CLASS_NAMES or row['split'] not in {'train', 'val', 'test'}:
            raise ValueError('DECLARED_LABEL_AND_SPLIT_REQUIRED')
        if (row['patient_id'] != raw['patient_id'] or str(row['lesion_id']) != str(raw['lesion_id'])
                or row['label'] != raw['diagnostic'] or not row['patient_id']):
            raise ValueError('SOURCE_PATIENT_LESION_OR_LABEL_JOIN_MISMATCH')
        if any(raw.get(field) != value for field, value in row['features'].items()):
            raise ValueError('CLINICAL_FEATURE_SOURCE_MISMATCH')
        if ({'diagnostic', 'biopsed', 'biopsied', 'patient_id', 'lesion_id', 'img_id'} & set(row['features'])):
            raise ValueError('OUTCOME_OR_IDENTIFIER_FEATURE_LEAKAGE')
        if (Path(image['path']).resolve() != Path(row['image_path']).resolve()
                or image['label'] != CLASS_NAMES[row['label']] or image['split'] != row['split']
                or image['group_id'] != row['patient_id']):
            raise ValueError('IMAGE_MANIFEST_JOIN_MISMATCH')
        if check_image_hashes and sha256_file(Path(row['image_path'])) != row['image_sha256']:
            raise ValueError('SOURCE_IMAGE_HASH_CHANGED')
        patient_splits[row['patient_id']].add(row['split'])
        content_splits[row['image_sha256']].add(row['split'])
        patients.add(row['patient_id']); lesions.add((row['patient_id'], str(row['lesion_id'])))
        lesion_patients[str(row['lesion_id'])].add(row['patient_id'])
    if any(len(parts) > 1 for parts in (*patient_splits.values(), *content_splits.values())):
        raise ValueError('SOURCE_PATIENT_OR_CONTENT_CROSSES_SPLITS')
    return {'rows': len(prepared), 'publisher_patient_keys': len(patients), 'publisher_patient_lesion_keys': len(lesions),
            'publisher_lesion_id_values': len(lesion_patients),
            'lesion_ids_with_multiple_patient_keys': sum(len(values) > 1 for values in lesion_patients.values()),
            'per_split': dict(Counter(row['split'] for row in prepared)),
            'per_split_per_label': {split: dict(Counter(CLASS_NAMES[row['label']] for row in prepared if row['split'] == split))
                                    for split in ('train', 'val', 'test')},
            'marked_biopsed_rows': sum(row.get('biopsed') == 'TRUE' for row in metadata),
            'patient_identity_independently_verified': False, 'clinical_annotations_newly_adjudicated': 0}


def append_record(registry: dict, record: dict) -> dict:
    if any(row['id'] == record['id'] for row in registry['datasets']):
        raise ValueError('CANONICAL_DATASET_ALREADY_REGISTERED_REVIEW_REVISION_EXPLICITLY')
    return {**registry, 'datasets': [*registry['datasets'], record]}


def copy_groups(rows: list[dict], pixel_records: list[dict]) -> dict:
    parent = {row['patient_id']: row['patient_id'] for row in rows}
    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key
    image_patients = {Path(row['image_path']).name: row['patient_id'] for row in rows}
    first = {}
    for row in pixel_records:
        patient = image_patients[row['entry']]
        sha = row['training_rgb_sha256']
        if sha in first:
            a, b = find(patient), find(first[sha])
            parent[max(a, b)] = min(a, b)
        first[sha] = patient
    return {patient: find(patient) for patient in sorted(parent)}


def run(output: Path, *, apply=False) -> dict:
    if output.exists():
        raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    source_info = json.loads(VERIFICATION.read_text(encoding='utf-8'))
    context_path = ROOT / 'dataset_registry/release_context.json'
    context = json.loads(context_path.read_text(encoding='utf-8'))
    if (source_info['dataset_id'] != DATASET_ID or source_info['license'] != 'CC BY 4.0'
            or context.get('training_purpose') != 'research' or context.get('owner_instruction_date') != '2026-11-14'):
        raise PermissionError('MATCHED_PUBLISHER_EVIDENCE_AND_EXISTING_RESEARCH_PURPOSE_REQUIRED')
    resources_path = ROOT / 'dataset_registry/multimodal_resources.json'
    resources = json.loads(resources_path.read_text(encoding='utf-8'))
    artifact = next(item for item in resources['artifacts'] if item['resource'] == DATASET_ID)
    archive = Path(resources['roots'][artifact['root']]) / artifact['relative_path']
    status_path = ROOT / 'artifacts/downloads/multimodal_status.json'
    status = json.loads(status_path.read_text(encoding='utf-8'))['items'][artifact['root'] + ':' + artifact['relative_path']]
    sha, crc = hashlib.sha256(), google_crc32c.Checksum()
    with archive.open('rb') as handle:
        for chunk in iter(lambda: handle.read(8 * 1024**2), b''):
            sha.update(chunk); crc.update(chunk)
    if (archive.stat().st_size != artifact['bytes'] or crc.hexdigest().decode() != artifact['hash']
            or status['status'] != 'DOWNLOADED_VERIFIED' or sha.hexdigest() != status['sha256']):
        raise ValueError('RECORDED_ARCHIVE_INTEGRITY_MISMATCH')
    preparation_path = SOURCE.parent / 'preparation.json'
    preparation = json.loads(preparation_path.read_text())
    metadata_path = Path(preparation['source_metadata'])
    metadata_bytes = metadata_path.read_bytes()
    with zipfile.ZipFile(archive) as zipped:
        if zipped.read('metadata.csv') != metadata_bytes:
            raise ValueError('ARCHIVE_AND_EXTRACTED_METADATA_DIFFER')
    if sha256_file(metadata_path) != preparation['metadata_sha256']:
        raise ValueError('SOURCE_METADATA_HASH_CHANGED')
    with metadata_path.open(newline='', encoding='utf-8-sig') as handle:
        metadata = list(csv.DictReader(handle))
    rows = [json.loads(line) for line in SOURCE.read_text(encoding='utf-8').splitlines() if line.strip()]
    with IMAGE_MANIFEST.open(newline='', encoding='utf-8') as handle:
        images = list(csv.DictReader(handle))
    summary = validate_join(metadata, rows, images)
    if (summary['rows'], summary['publisher_patient_keys'], summary['publisher_lesion_id_values']) != (2298, 1373, 1641):
        raise ValueError('PUBLISHER_IDENTITY_COUNTS_MISMATCH')
    pixel_path = ROOT / 'artifacts/development-2026-11-18/pixel-review-v1/report.json'
    pixel = json.loads(pixel_path.read_text())
    pixel_entry = next(item for item in pixel['manifests'] if Path(item['manifest']).resolve() == IMAGE_MANIFEST.resolve())
    if (pixel_entry['manifest_sha256'] != sha256_file(IMAGE_MANIFEST) or pixel_entry['statuses'] != {'DECODED': 2298}
            or pixel_entry['cross_split_pixel_duplicate_sets'] != 0):
        raise ValueError('MATCHED_COMPLETE_PAD_PIXEL_EVIDENCE_REQUIRED')
    records_path = Path(pixel_entry['records_path'])
    if sha256_file(records_path) != pixel_entry['records_sha256']:
        raise ValueError('PIXEL_RECORDS_HASH_CHANGED')
    with records_path.open(encoding='utf-8') as handle:
        pixel_records = [json.loads(line) for line in handle]
    grouping = copy_groups(rows, pixel_records)
    grouping_path = output.resolve() / 'publisher-copy-groups.json'
    grouping_bytes = (json.dumps(grouping, indent=2) + '\n').encode()
    evidence = {'publisher': {'path': str(VERIFICATION.relative_to(ROOT)), 'sha256': sha256_file(VERIFICATION)},
                'existing_owner_research_instruction': {'path': str(context_path.relative_to(ROOT)), 'sha256': sha256_file(context_path)},
                'acquisition_manifest': {'path': str(resources_path.relative_to(ROOT)), 'sha256': sha256_file(resources_path)},
                'download_receipt': {'path': str(status_path.relative_to(ROOT)), 'sha256': sha256_file(status_path)},
                'pixel_report': {'path': str(pixel_path.relative_to(ROOT)), 'sha256': sha256_file(pixel_path)}}
    record = {'id': DATASET_ID, 'archive': 'PAD_UFES20/pad-ufes20-v1.zip', 'title': 'PAD-UFES-20, original clinical-image release v1',
        'modality': 'DERMATOLOGY', 'system': 'skin', 'identity': '2298 image/metadata joins, 1373 publisher patient keys, 1641 distinct lesion-ID values; these do not establish independent clinical identities',
        'labels': 'PUBLISHER_DIAGNOSTIC_COLUMN_WITH_VARIABLE_CONFIRMATION', 'official_splits': False,
        'patient_ids': 'PUBLISHER_PSEUDONYMOUS_PATIENT_AND_LESION_KEYS_PRESENT_NOT_INDEPENDENTLY_IDENTIFIED',
        'source_archive': str(archive.resolve()), 'source_sha256': sha.hexdigest(), 'files': 2298,
        'location': str(metadata_path.parent.resolve()), 'exact_duplicate_overlap': {},
        'privacy': 'PUBLISHER_REPORTS_CONSENT_AND_PSEUDONYMIZATION; INDEPENDENT_LOCAL_REVIEW_NOT_ESTABLISHED',
        'license': {'status': 'VERIFIED', 'name': 'CC BY 4.0', 'source': source_info['publisher_url'],
            'verified_on': source_info['verified_on'], 'citation': source_info['citation'],
            'authorization_status': 'VERIFIED', 'authorization_scope': 'NON_COMMERCIAL_LOCAL_RESEARCH_UNDER_RECORDED_TERMS',
            'authorized_by': 'Existing project-owner instruction in dataset_registry/release_context.json',
            'authorized_on': context['owner_instruction_date'], 'recorded_on': '2026-11-18',
            'authorization_reason': 'Existing owner instruction covers research on known-licence datasets; the publisher confirms CC BY 4.0. This records no new owner, clinical, privacy or commercial approval.',
            'evidence': evidence, 'commercial_development_review': None},
        'notes': ['Original Kaggle mirror integrity verified; no publisher-signed archive SHA-256 equivalence claimed.',
                  'Thirteen identical-RGB sets have differing recorded labels; independent task/lesion-reference review remains open.',
                  'Image-only and image-plus-clinical inputs require separate ambiguity checks.',
                  f"Source has {summary['publisher_patient_lesion_keys']} patient/lesion pairs and {summary['lesion_ids_with_multiple_patient_keys']} lesion-ID values under multiple patient keys; clinical identity/provenance requires review. No patient keys are silently merged from lesion-ID reuse.",
                  'Only five melanoma test examples; internal source grouping does not establish external clinical validity.'],
        'tasks': [{'task_id': TASK_ID, 'type': 'CLASSIFICATION', 'target': 'Six publisher lesion categories; research development only',
            'supported_arms': ['image_only', 'image_tabular_age_gender_region'],
            'training_eligible': True, 'validation_ready': False, 'readiness': 'EXPLORATORY_TRAINING_ONLY',
            'flags': ['TASK_SUPPORTED_BY_LABELS', 'INSUFFICIENT_SAMPLES', 'ANNOTATION_CONFLICT_REVIEW_REQUIRED'],
            'minimum_samples_per_class': 100, 'training_purpose': 'research', 'clinical_validated': False,
            'preparation': {'samples': summary['rows'], 'patient_count': summary['publisher_patient_keys'],
                'patients_per_split': {split: len({row['patient_id'] for row in rows if row['split'] == split}) for split in ('train', 'val', 'test')},
                'leakage_exclusions': {'excluded_development_patients': []},
                'copy_group_map_path': str(grouping_path), 'copy_group_map_sha256': hashlib.sha256(grouping_bytes).hexdigest(),
                'copy_linked_groups': len(set(grouping.values())),
                'labels': sorted(CLASS_NAMES.values()), 'per_split': summary['per_split'],
                'per_split_per_label': summary['per_split_per_label'], 'sample_manifest': str(IMAGE_MANIFEST),
                'source_manifest': str(SOURCE), 'dataset_version': sha256_file(SOURCE),
                'split_method': preparation['split'], 'classes_below_minimum': ['melanoma'],
                'minimum_samples_per_class': 100, 'group_unit': 'copy-linked publisher patient keys; not independent identity adjudication'},
            'trainer': 'python -m ml_training.skin_fusion --development-only --exploratory --output <fresh directory>'}]}
    registry_path = ROOT / 'dataset_registry/tasks.json'
    registry_before = registry_path.read_bytes()
    registry = json.loads(registry_before)
    already_registered = any(item['id'] == DATASET_ID for item in registry['datasets'])
    updated = append_record(registry, record) if apply else None
    output.mkdir(parents=True, exist_ok=False)
    grouping_path.write_bytes(grouping_bytes)
    (output / 'tasks-before.json').write_bytes(registry_before)
    (output / 'candidate-dataset-record.json').write_text(json.dumps(record, indent=2) + '\n', encoding='utf-8')
    result = {'generated_at': datetime.now(timezone.utc).isoformat(), 'dataset_id': DATASET_ID, 'summary': summary,
        'source_archive_sha256': sha.hexdigest(), 'source_archive_crc32c': crc.hexdigest().decode(),
        'metadata_sha256': sha256_file(metadata_path), 'source_manifest_sha256': sha256_file(SOURCE),
        'image_manifest_sha256': sha256_file(IMAGE_MANIFEST), 'evidence': evidence,
        'task_registry_before_sha256': hashlib.sha256(registry_before).hexdigest(),
        'registered': apply, 'canonical_record_already_exists': already_registered,
        'original_models_or_reports_changed': False, 'clinical_or_commercial_approval': False}
    if apply:
        temporary = registry_path.with_suffix('.pad-registration.tmp')
        temporary.write_text(json.dumps(updated, indent=2) + '\n', encoding='utf-8')
        from ml_training.volumetric_manifest import enforce_training_license
        try:
            result['live_training_gate'] = enforce_training_license({'dataset_id': DATASET_ID}, temporary)
            if registry_path.read_bytes() != registry_before:
                raise ValueError('TASK_REGISTRY_CHANGED_DURING_VERIFICATION')
            os.replace(temporary, registry_path)
            result['precommit_training_gate'] = result.pop('live_training_gate')
            result['live_training_gate'] = enforce_training_license({'dataset_id': DATASET_ID}, registry_path)
        finally:
            if temporary.exists():
                temporary.unlink()
    result['task_registry_after_sha256'] = sha256_file(registry_path)
    (output / 'receipt.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    result = run(args.output, apply=args.apply)
    print(json.dumps({'dataset': result['dataset_id'], 'registered': result['registered'], **result['summary']}))


if __name__ == '__main__':
    main()
