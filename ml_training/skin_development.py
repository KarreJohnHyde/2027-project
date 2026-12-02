"""Isolated CPU PAD image/clinical head development with train-only fitting.

Requires the canonical research binding and a fresh directory. Test images and
test clinical attributes never enter extraction, fitting or reporting. Original
weights, feature caches, reports and the model registry are preserved.
"""
from __future__ import annotations

import argparse
from collections import Counter
import copy
import csv
import json
from pathlib import Path
import sys
import time

import numpy as np
import torch
from torch import nn
from threadpoolctl import threadpool_limits

from ml_training import classify, skin_fusion
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, environment, sha256_file
from ml_training.refit_classification_head import describe_predictions
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / 'backend'))
from app.services import model_inference, skin_metadata
from app.services.model_registry import _resolve_artifact_path

DATASET_ID = 'pad-ufes-20'
TASK_ID = 'pad-ufes-20-clinical-classification'
ARMS = {'image_only': 'skin_padufes_image_classifier', 'image_tabular': 'skin_padufes_image_tabular_classifier'}


def permitted_features(row):
    return {field: row['features'].get(field) for field in skin_metadata.FIELDS}


def run(output: Path, *, threads: int = 2, rounds: int = 200, acknowledge_exploratory: bool = False) -> dict:
    if not acknowledge_exploratory:
        raise ValueError('EXPLICIT_EXPLORATORY_ACKNOWLEDGEMENT_REQUIRED')
    if not 1 <= threads <= 4 or not 100 <= rounds <= 1000:
        raise ValueError('BOUNDED_CPU_THREADS_AND_BOOTSTRAP_REQUIRED')
    rights = enforce_training_license({'dataset_id': DATASET_ID})
    require_training_authorization(dataset_id=DATASET_ID)
    if output.exists():
        raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    registry_path = ROOT / 'model_registry/models.json'
    registry_sha = sha256_file(registry_path)
    sources = {item['model_id']: item for item in model_inference._load_registry()['models']}
    payloads, source_hashes = {}, {}
    for arm, model_id in ARMS.items():
        source = sources[model_id]
        gate = model_inference.research_gate(source)
        if not gate['allowed']:
            raise PermissionError('SOURCE_RESEARCH_GATE_BLOCKED: ' + ', '.join(gate['blockers']))
        path = _resolve_artifact_path(source['artifact_bundle']['checkpoint_path'])
        actual = sha256_file(path)
        if actual != source['artifact_bundle']['checkpoint_sha256']:
            raise ValueError('SOURCE_CHECKPOINT_HASH_MISMATCH')
        payloads[arm] = torch.load(path, map_location='cpu', weights_only=True)
        source_hashes[arm] = {'path': str(path), 'sha256': actual}
    image_payload = payloads['image_only']
    classes = sorted(skin_fusion.CLASS_NAMES.values())
    source_sha = sha256_file(skin_fusion.SOURCE)
    tasks = json.loads((ROOT / 'dataset_registry/tasks.json').read_text())['datasets']
    dataset = next(item for item in tasks if item['id'] == DATASET_ID)
    task = next(item for item in dataset['tasks'] if item['task_id'] == TASK_ID)
    preparation = task['preparation']
    if not task['training_eligible'] or preparation['dataset_version'] != source_sha:
        raise PermissionError('CANONICAL_TASK_OR_SOURCE_VERSION_NOT_ELIGIBLE')
    grouping_path = Path(preparation['copy_group_map_path'])
    if sha256_file(grouping_path) != preparation['copy_group_map_sha256']:
        raise ValueError('COPY_LINKED_GROUP_MAP_CHANGED')
    copy_grouping = json.loads(grouping_path.read_text())
    for arm, payload in payloads.items():
        if payload['classes'] != classes or payload['dataset_version'] != source_sha or payload['arch'] != 'resnet18':
            raise ValueError('MATCHED_PAD_CHECKPOINT_AND_SOURCE_IDENTITY_REQUIRED')
        if (list(payload['normalization']['mean']) != list(classify.MEAN)
                or list(payload['normalization']['std']) != list(classify.STD)):
            raise ValueError('SUPPORTED_PAD_NORMALIZATION_REQUIRED')
        if any(not torch.equal(value, payload['state_dict'][name]) for name, value in image_payload['state_dict'].items() if not name.startswith('fc.')):
            raise ValueError('PAIRED_SOURCE_ENCODERS_DIFFER')
    all_rows = skin_fusion.load_rows()
    rows = [row for row in all_rows if row['split'] in {'train', 'val'}]
    if not rows or any(row['label'] not in skin_fusion.CLASS_NAMES for row in rows):
        raise ValueError('DEVELOPMENT_LABELS_REQUIRED')
    splits = {name: np.array([index for index, row in enumerate(rows) if row['split'] == name], dtype=int) for name in ('train', 'val')}
    if not len(splits['train']) or not len(splits['val']):
        raise ValueError('TRAIN_AND_VALIDATION_REQUIRED')
    if {row['label'] for row in rows if row['split'] == 'train'} != set(skin_fusion.CLASS_NAMES):
        raise ValueError('EVERY_CLASS_REQUIRES_TRAINING_SUPPORT')
    # After metadata integrity checks, reserved records are no longer available to feature code.
    del all_rows
    output.mkdir(parents=True, exist_ok=False)
    protocol = {'dataset_id': DATASET_ID, 'task_id': TASK_ID, 'source_manifest_sha256': source_sha,
        'source_checkpoints': source_hashes, 'registry_before_sha256': registry_sha, 'rights': rights,
        'partitions': {key: len(value) for key, value in splits.items()}, 'device': 'cpu', 'threads': threads,
        'regularization': [0.01, 0.1, 1.0], 'encoder': 'FROZEN_ORIGINAL_PAIRED_ENCODER',
        'task_quality_flags': task['flags'], 'source_unresolved_notes': dataset.get('notes', []),
        'clinical_features': sorted(skin_metadata.FIELDS), 'test_images_opened': 0, 'bootstrap_rounds': rounds,
        'code_sha256': sha256_file(Path(__file__)), 'environment': {**environment(), 'execution_device': 'cpu'},
        'registry_promotion': False, 'scope': 'EXPLORATORY_ONLY_REUSED_VALIDATION_FOR_SELECTION_AND_CALIBRATION'}
    (output / 'protocol.json').write_text(json.dumps(protocol, indent=2) + '\n', encoding='utf-8')
    torch.set_num_threads(threads)
    torch.manual_seed(20261118)
    started = time.monotonic()
    encoder = classify.build('resnet18', len(classes), pretrained=False).cpu().eval()
    encoder.load_state_dict(image_payload['state_dict'])
    encoder.fc = nn.Identity()
    for value in encoder.parameters(): value.requires_grad_(False)
    _, transform = classify.transforms_for(image_payload['image_size'])
    features = skin_fusion.extract_features(rows, encoder, torch.device('cpu'), transform,
                                            source_sha + ':development-only:' + source_hashes['image_only']['sha256'], cache_dir=output)
    labels = np.array([classes.index(skin_fusion.CLASS_NAMES[row['label']]) for row in rows], dtype=int)
    schema = skin_metadata.fit_encoder([permitted_features(rows[index]) for index in splits['train']])
    metadata = np.stack([skin_metadata.encode(permitted_features(row), schema) for row in rows])
    groups = np.array([copy_grouping[rows[index]['patient_id']] for index in splits['val']])
    truth = labels[splits['val']]
    summaries = {}
    for arm, model_id in ARMS.items():
        arm_dir = output / arm
        arm_dir.mkdir()
        matrix = features if arm == 'image_only' else np.concatenate([features, metadata], axis=1)
        with threadpool_limits(limits=threads):
            weights, bias, temperature, selection = skin_fusion.fit_head(matrix, labels, splits)
        logits = matrix[splits['val']] @ weights.T + bias
        payload = payloads[arm]
        baseline_logits = features[splits['val']] @ payload['state_dict']['fc.weight'].numpy().T + payload['state_dict']['fc.bias'].numpy()
        if arm == 'image_tabular':
            baseline_metadata = np.stack([skin_metadata.encode(permitted_features(rows[index]), payload['clinical_metadata_encoder']) for index in splits['val']])
            baseline_logits += baseline_metadata @ payload['clinical_metadata_weights'].numpy().T
        baseline, base_pred, _ = describe_predictions(truth, baseline_logits, classes, groups, payload['temperature'], rounds)
        candidate, prediction, probabilities = describe_predictions(truth, logits, classes, groups, temperature, rounds)
        state = copy.deepcopy(image_payload['state_dict'])
        state.update({'fc.weight': torch.from_numpy(weights[:, :512].copy()), 'fc.bias': torch.from_numpy(bias.copy())})
        candidate_payload = {**payload, 'state_dict': state, 'temperature': temperature, 'development_only': True,
                             'evaluation_device': 'cpu', 'source_checkpoint_sha256': source_hashes[arm]['sha256']}
        if arm == 'image_tabular':
            candidate_payload.update(clinical_metadata_encoder=schema, clinical_metadata_weights=torch.from_numpy(weights[:, 512:].copy()))
        path = arm_dir / 'candidate.pt'
        torch.save(candidate_payload, path)
        restored_payload = torch.load(path, map_location='cpu', weights_only=True)
        restored = classify.build('resnet18', len(classes), pretrained=False).cpu().eval()
        restored.load_state_dict(restored_payload['state_dict'])
        parity_indices = splits['val'][:16]
        actual = []
        for index in parity_indices:
            with skin_fusion.Image.open(rows[index]['image_path']) as image:
                with torch.inference_mode():
                    score = restored(transform(image.convert('RGB'))[None]).numpy()[0]
            if arm == 'image_tabular':
                score += skin_metadata.encode(permitted_features(rows[index]), restored_payload['clinical_metadata_encoder']) @ restored_payload['clinical_metadata_weights'].numpy().T
            actual.append(score)
        actual = np.asarray(actual)
        expected = logits[:len(actual)]
        difference = float(np.max(np.abs(actual - expected)))
        disagreements = int(np.sum(actual.argmax(1) != expected.argmax(1)))
        if difference > 0.0001 or disagreements:
            raise ValueError('PORTABLE_PAD_CANDIDATE_PARITY_FAILED')
        refusals = []
        if arm == 'image_tabular':
            for index in splits['val']:
                try: skin_metadata.check_serving_features(permitted_features(rows[index]), schema)
                except ValueError as exc: refusals.append({'entry': Path(rows[index]['image_path']).name, 'reason': str(exc)})
        result = {'source_model_id': model_id, 'dataset_id': DATASET_ID, 'source_checkpoint_sha256': source_hashes[arm]['sha256'],
            'candidate_checkpoint_sha256': sha256_file(path), 'baseline_validation': baseline, 'candidate_validation': candidate,
            'selection': selection, 'clinical_metadata_encoder': schema if arm == 'image_tabular' else None,
            'clinical_attribute_contract_refusals': refusals, 'validation_rows': len(truth),
            'full_cohort_forced_scores': True, 'serving_gates_not_used_to_remove_rows': True,
            'portable_parity': {'images': len(actual), 'max_logit_error': difference, 'argmax_disagreements': disagreements},
            'test_images_opened': 0, 'model_registry_mutation': False, 'clinical_validation': False,
            'limitations': ['Source has unresolved identical-image label/lesion-reference questions and rare melanoma support.',
                'Selection and temperature fitting reuse validation; these are not independent final estimates.',
                'Forced full-cohort scores are development diagnostics; image applicability gates are not evaluated here.',
                'Clinical metadata imputation for scoring does not waive documented serving-input requirements.',
                'Publisher patient keys and copy grouping do not independently verify patient identity.']}
        (arm_dir / 'development.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
        with (arm_dir / 'predictions_validation.csv').open('w', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle)
            writer.writerow(['entry', 'group_id', 'y_true', 'y_pred', 'baseline_y_pred'] + ['p_' + name for name in classes])
            writer.writerows([Path(rows[index]['image_path']).name, copy_grouping[rows[index]['patient_id']], classes[y], classes[p], classes[b], *prob.tolist()]
                for index, y, p, b, prob in zip(splits['val'], truth, prediction, base_pred, probabilities))
        summaries[arm] = {'accuracy': candidate['metrics']['accuracy'], 'macro_f1': candidate['metrics']['macro_f1'],
                          'baseline_accuracy': baseline['metrics']['accuracy'], 'baseline_macro_f1': baseline['metrics']['macro_f1']}
        print(json.dumps({'event': 'arm_complete', 'arm': arm, **summaries[arm]}), flush=True)
    if (sha256_file(skin_fusion.SOURCE) != source_sha or sha256_file(registry_path) != registry_sha
            or any(sha256_file(Path(item['path'])) != item['sha256'] for item in source_hashes.values())):
        raise ValueError('SOURCE_ARTIFACT_OR_REGISTRY_CHANGED')
    result = {'status': 'EXPLORATORY_DEVELOPMENT_COMPLETE', 'arms': summaries, 'seconds': time.monotonic() - started,
              'source_checkpoints_and_registry_preserved': True, 'test_images_opened': 0, 'model_promotion': False,
              'clinical_validation': False, 'independent_external_evaluation': False}
    (output / 'development.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--exploratory', action='store_true', required=True)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--bootstrap', type=int, default=200)
    args = parser.parse_args()
    run(args.output, threads=args.threads, rounds=args.bootstrap, acknowledge_exploratory=args.exploratory)


if __name__ == '__main__':
    main()
