"""Repair only the two legacy ECG split-manifest descriptors, preserving model state."""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import csv
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import torch
from ml_training import ptbxl
from ml_training.ecg_data import source_metadata
from ml_training.common import sha256_file

MODEL_ARCHS = {'ptbxl_ecg_baseline': 'resnet1d_compact', 'ptbxl_ecg_demographic_fusion': 'resnet1d_compact_demographic_fusion'}


def repair(root: Path, source_root: Path, manifest: Path, output: Path):
    root, source_root, manifest, output = (path.resolve() for path in (root, source_root, manifest, output))
    if not manifest.is_relative_to(root) or not output.is_relative_to(root / 'artifacts') or output.is_relative_to(root / 'artifacts/training'):
        raise ValueError('CONTAINED_ECG_MANIFEST_AND_PRIVATE_EVIDENCE_OUTPUT_REQUIRED')
    registry_path = root / 'model_registry/models.json'
    before_bytes = registry_path.read_bytes(); before_sha = sha256_file(registry_path)
    before = json.loads(before_bytes); after = copy.deepcopy(before)
    records, sums, metadata = source_metadata(source_root)
    with manifest.open(newline='', encoding='utf-8') as handle:
        reader = csv.DictReader(handle); columns = reader.fieldnames; actual = list(reader)
    expected_columns = ['ecg_id','patient_id','file','fold','split',*ptbxl.SUPERCLASSES]
    expected = [{**{key: str(row[key]) for key in expected_columns[:5]},
                 **{name: str(int(name in row['labels'])) for name in ptbxl.SUPERCLASSES}} for row in records]
    if columns != expected_columns or actual != expected: raise ValueError('EXACT_ORIGINAL_SOURCE_SPLIT_MANIFEST_REQUIRED_NO_CURATED_OR_CAPPED_VIEW')
    models = {row['model_id']: row for row in after['models']}
    if not set(MODEL_ARCHS) <= set(models): raise ValueError('BOTH_LEGACY_ECG_MODELS_REQUIRED')
    originals = {}; changes = []
    for model_id, architecture in MODEL_ARCHS.items():
        model = models[model_id]; bundle = model['artifact_bundle']
        if model.get('validated') is True or model.get('status') == 'VALIDATED': raise ValueError('UNVALIDATED_LEGACY_METADATA_REPAIR_ONLY')
        checkpoint_path = (root / bundle['checkpoint_path']).resolve()
        if sha256_file(checkpoint_path) != bundle['checkpoint_sha256']: raise ValueError('ORIGINAL_ECG_CHECKPOINT_HASH_MISMATCH')
        checkpoint = torch.load(checkpoint_path, map_location='cpu', weights_only=True)
        if (checkpoint.get('kind') != 'ecg_classifier' or checkpoint.get('arch') != architecture
                or checkpoint.get('dataset_version') != metadata['dataset_version'] or bundle['dataset_version'] != metadata['dataset_version']
                or checkpoint.get('classes') != ptbxl.SUPERCLASSES or checkpoint.get('leads') != ptbxl.LEADS
                or checkpoint.get('sampling_rate_hz') != 100 or checkpoint.get('samples') != 1000):
            raise ValueError('CHECKPOINT_SOURCE_TASK_OR_SIGNAL_CONTRACT_MISMATCH')
        for key in ('checkpoint_path', 'evaluation_report_path', 'model_card_path'):
            path = (root / bundle[key]).resolve(); originals[str(path)] = sha256_file(path)
        report = json.loads((root / bundle['evaluation_report_path']).read_text(encoding='utf-8'))
        if report['dataset_version'] != metadata['dataset_version'] or report['split_counts'] != dict(Counter(row['split'] for row in records)):
            raise ValueError('ORIGINAL_REPORT_SOURCE_VERSION_OR_SPLIT_MISMATCH')
        path = manifest.relative_to(root).as_posix(); digest = sha256_file(manifest)
        if bundle['split_manifest_path'] != path or bundle.get('split_manifest_sha256') != digest:
            changes.append({'model_id': model_id, 'before_split_manifest_path': bundle['split_manifest_path'],
                            'before_split_manifest_sha256': bundle.get('split_manifest_sha256'), 'after_split_manifest_path': path, 'after_split_manifest_sha256': digest})
            bundle['split_manifest_path'] = path; bundle['split_manifest_sha256'] = digest
    output.mkdir(parents=True, exist_ok=False)
    if changes:
        with (output / 'models-before.json').open('xb') as handle: handle.write(before_bytes)
        temporary = registry_path.with_name('models.json.ecg-manifest-repair.tmp')
        with temporary.open('x', encoding='utf-8', newline='\n') as handle: json.dump(after, handle, indent=2, allow_nan=False); handle.write('\n')
        if sha256_file(registry_path) != before_sha or any(sha256_file(Path(path)) != digest for path, digest in originals.items()):
            raise ValueError('MODEL_SOURCES_CHANGED_BEFORE_METADATA_REPAIR')
        os.replace(temporary, registry_path)
    current = json.loads(registry_path.read_text(encoding='utf-8'))
    for original, revised in zip(before['models'], current['models']):
        expected = copy.deepcopy(original)
        if expected['model_id'] in MODEL_ARCHS:
            expected['artifact_bundle']['split_manifest_path'] = manifest.relative_to(root).as_posix()
            expected['artifact_bundle']['split_manifest_sha256'] = sha256_file(manifest)
        if revised != expected: raise ValueError('UNEXPECTED_MODEL_REGISTRY_MUTATION')
    if any(sha256_file(Path(path)) != digest for path, digest in originals.items()): raise ValueError('ORIGINAL_ECG_ARTIFACT_CHANGED')
    report = {'state': 'SOURCE_MANIFEST_METADATA_REPAIRED' if changes else 'ALREADY_CORRECT_NO_MUTATION',
        'script_sha256': sha256_file(Path(__file__)), 'registry_before_sha256': before_sha, 'registry_after_sha256': sha256_file(registry_path),
        'registry_path': str(registry_path), 'changes': changes, 'source_manifest': str(manifest), 'source_manifest_sha256': sha256_file(manifest),
        'source_dataset_version': metadata['dataset_version'], 'original_artifact_hashes': originals, 'model_weights_reports_and_cards_changed': False,
        'validation_status_or_permissions_changed': False, 'models_promoted': 0, 'clinical_activation': False}
    with (output / 'repair.json').open('x', encoding='utf-8') as handle: json.dump(report, handle, indent=2); handle.write('\n')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--source-root', type=Path, default=ptbxl.DATASET_DIR)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args(argv)
    print(json.dumps(repair(args.root, args.source_root, args.manifest, args.output)))
    return 0


if __name__ == '__main__': raise SystemExit(main())
