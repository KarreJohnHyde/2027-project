"""Resumable CPU final-block development from an existing registered ResNet.

Training and validation images only; no publication, registry writes or test
evaluation. Existing research rights and source identity gates run on every start.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
import os
from pathlib import Path
import time

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from ml_training import classify
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, environment, read_samples, sha256_file
from ml_training.refit_classification_head import (
    development_partitions, describe_predictions, model_inference,
    _resolve_artifact_path, verify_content_audit,
)
from ml_training.volumetric_manifest import enforce_training_license


def final_block_parameters(model: nn.Module) -> list[nn.Parameter]:
    """Freeze early features and every BN running statistic, including layer4 BN."""
    parameters = []
    for name, value in model.named_parameters():
        value.requires_grad_(name.startswith(('layer4.', 'fc.')))
        if value.requires_grad:
            parameters.append(value)
    if not parameters or not any(name.startswith('layer4.') for name, _ in model.named_parameters()):
        raise ValueError('RESNET_FINAL_BLOCK_AND_HEAD_REQUIRED')
    model.eval()
    return parameters


def atomic_checkpoint(path: Path, state: dict) -> None:
    temporary = path.with_suffix('.tmp')
    torch.save(state, temporary)
    os.replace(temporary, path)


def record_event(output: Path, **event) -> None:
    event['wall_time'] = time.time()
    with (output / 'events.jsonl').open('a', encoding='utf-8') as handle:
        handle.write(json.dumps(event, allow_nan=False) + '\n')
    print(json.dumps(event, allow_nan=False), flush=True)


def frozen_state(model: nn.Module) -> dict:
    trainable = {name for name, value in model.named_parameters() if value.requires_grad}
    return {name: value.detach().clone() for name, value in model.state_dict().items() if name not in trainable}


def run(model_id: str, output: Path, *, content_audit: Path, epochs: int = 3,
        batch_size: int = 16, threads: int = 2, learning_rate: float = 0.0001,
        rounds: int = 200, seed: int = 20261118, resume: bool = False) -> dict:
    if not 1 <= epochs <= 20 or not 1 <= batch_size <= 32 or not 1 <= threads <= 4 or not 100 <= rounds <= 1000:
        raise ValueError('BOUNDED_EPOCHS_BATCH_THREADS_AND_BOOTSTRAP_REQUIRED')
    if not math.isfinite(learning_rate) or not 0 < learning_rate <= 0.001:
        raise ValueError('FINITE_LEARNING_RATE_IN_RANGE_REQUIRED')
    source = next((item for item in model_inference._load_registry()['models'] if item['model_id'] == model_id), None)
    if not source or source['task'] != 'image_classification' or source.get('requires_clinical_features'):
        raise ValueError('REGISTERED_IMAGE_ONLY_CLASSIFIER_REQUIRED')
    gate = model_inference.research_gate(source)
    if not gate['allowed']:
        raise PermissionError('SOURCE_RESEARCH_GATE_BLOCKED: ' + ', '.join(gate['blockers']))
    dataset_id = model_inference._report(source)['dataset_id']
    rights = enforce_training_license({'dataset_id': dataset_id})
    require_training_authorization(model_id, dataset_id)
    bundle = source['artifact_bundle']
    if bundle.get('preprocessing_version') != 'rgb-resize114-centercrop-imagenetnorm-v1':
        raise ValueError('SUPPORTED_PREPROCESSING_REQUIRED')
    checkpoint = _resolve_artifact_path(bundle['checkpoint_path'])
    manifest = _resolve_artifact_path(bundle['split_manifest_path'])
    checkpoint_sha, manifest_sha = sha256_file(checkpoint), sha256_file(manifest)
    if checkpoint_sha != bundle['checkpoint_sha256']:
        raise ValueError('SOURCE_CHECKPOINT_HASH_MISMATCH')
    audit = verify_content_audit(content_audit, manifest, manifest_sha)
    payload = torch.load(checkpoint, map_location='cpu', weights_only=True)
    classes = payload['classes']
    if payload['arch'] != 'resnet18' or classes != source['supported_classes'] or payload['dataset_version'] != bundle['dataset_version']:
        raise ValueError('MATCHED_RESNET18_ONTOLOGY_AND_DATASET_REQUIRED')
    if payload.get('normalization') != {'mean': classify.MEAN, 'std': classify.STD}:
        raise ValueError('SOURCE_NORMALIZATION_MISMATCH')
    partitions = development_partitions(read_samples(manifest), classes)
    registry_sha = sha256_file(ROOT / 'model_registry/models.json')
    identity = {
        'model_id': model_id, 'source_checkpoint_sha256': checkpoint_sha, 'manifest_sha256': manifest_sha,
        'code_sha256': sha256_file(Path(__file__)),
        'shared_code_sha256': {name: sha256_file(ROOT / name) for name in
            ('ml_training/classify.py', 'ml_training/refit_classification_head.py', 'backend/app/services/evaluation_metrics.py')},
        'source_registry_sha256': registry_sha, 'content_audit_sha256': audit['sha256'],
        'epochs': epochs, 'batch_size': batch_size, 'threads': threads, 'learning_rate': learning_rate,
        'bootstrap_rounds': rounds, 'seed': seed, 'weight_decay': 0.0001,
        'trainable': ['layer4', 'fc'], 'batchnorm_running_statistics': 'FROZEN',
        'selection': 'VALIDATION_MACRO_F1_THEN_ACCURACY_WITH_ORIGINAL_BASELINE_INCLUDED',
        'device': 'cpu', 'test_images_opened': 0, 'registry_promotion': False,
    }
    resume_path = output / 'resume.pt'
    if resume:
        saved = json.loads((output / 'protocol.json').read_text(encoding='utf-8'))
        if saved['identity'] != identity:
            raise ValueError('RESUME_IDENTITY_OR_SETTINGS_MISMATCH')
        if (output / 'development.json').exists():
            raise ValueError('RUN_ALREADY_COMPLETED')
        state = torch.load(resume_path, map_location='cpu', weights_only=True)
        if state['identity'] != identity:
            raise ValueError('RESUME_CHECKPOINT_IDENTITY_MISMATCH')
    else:
        if output.exists():
            raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
        output.mkdir(parents=True, exist_ok=False)
        state = None
        (output / 'protocol.json').write_text(json.dumps({
            'identity': identity, 'rights': rights, 'source_content_audit': audit,
            'partitions': {key: len(rows) for key, rows in partitions.items()},
            'environment': {**environment(), 'execution_device': 'cpu'},
            'limitation': 'Existing development cohort reused for selection and calibration; independent final evaluation required.',
        }, indent=2) + '\n', encoding='utf-8')
    torch.set_num_threads(threads)
    torch.manual_seed(seed)
    model = classify.build('resnet18', len(classes), pretrained=False).cpu()
    model.load_state_dict(payload['state_dict'])
    parameters = final_block_parameters(model)
    frozen = frozen_state(model)
    optimizer = torch.optim.AdamW(parameters, lr=learning_rate, weight_decay=0.0001)
    train_tf, val_tf = classify.transforms_for(payload['image_size'])
    validation = DataLoader(classify.ImageSet(partitions['val'], classes, val_tf), batch_size=batch_size, num_workers=0)
    imbalance = classify.class_imbalance_plan(partitions['train'], classes, 'inverse_frequency')
    criterion = nn.CrossEntropyLoss(weight=classify.class_weight_tensor(imbalance, classes, torch.device('cpu')))
    started = time.monotonic()
    if state is None:
        baseline_logits, truth = classify.logits_for(model, validation, torch.device('cpu'))
        initial = baseline_logits.argmax(1)
        best_rank = (classify.macro_f1(truth, initial, len(classes)), float(np.mean(initial == truth)))
        state = {'identity': identity, 'last_epoch': 0, 'model': copy.deepcopy(model.state_dict()),
                 'optimizer': optimizer.state_dict(), 'best_model': copy.deepcopy(model.state_dict()),
                 'best_rank': best_rank, 'best_epoch': 0, 'baseline_logits': torch.from_numpy(baseline_logits),
                 'elapsed_seconds': 0.0, 'epochs': []}
        atomic_checkpoint(resume_path, state)
        record_event(output, event='baseline', macro_f1=best_rank[0], accuracy=best_rank[1])
    model.load_state_dict(state['model'])
    optimizer.load_state_dict(state['optimizer'])
    previous_seconds = state['elapsed_seconds']
    for epoch in range(state['last_epoch'] + 1, epochs + 1):
        # Per-epoch seeds make epoch-boundary recovery identical to an uninterrupted run.
        torch.manual_seed(seed + epoch)
        generator = torch.Generator().manual_seed(seed + epoch)
        training = DataLoader(classify.ImageSet(partitions['train'], classes, train_tf),
                              batch_size=batch_size, shuffle=True, num_workers=0, generator=generator)
        model.eval()  # BN statistics remain those of the original checkpoint.
        running, seen = 0.0, 0
        for step, (images, targets) in enumerate(training, 1):
            optimizer.zero_grad(set_to_none=True)
            loss = criterion(model(images), targets)
            if not torch.isfinite(loss):
                raise ValueError('NONFINITE_TRAINING_LOSS')
            loss.backward()
            nn.utils.clip_grad_norm_(parameters, max_norm=5.0, error_if_nonfinite=True)
            optimizer.step()
            running += float(loss.detach()) * len(targets)
            seen += len(targets)
            if step % 25 == 0 or step == len(training):
                record_event(output, event='training', epoch=epoch, step=step, steps=len(training),
                             images_seen=seen, train_loss=running / seen)
        logits, truth = classify.logits_for(model, validation, torch.device('cpu'))
        prediction = logits.argmax(1)
        rank = (classify.macro_f1(truth, prediction, len(classes)), float(np.mean(prediction == truth)))
        if rank > tuple(state['best_rank']):
            state.update(best_rank=rank, best_epoch=epoch, best_model=copy.deepcopy(model.state_dict()))
        epoch_result = {'epoch': epoch, 'train_images': seen, 'train_loss': running / seen,
                        'validation_macro_f1': rank[0], 'validation_accuracy': rank[1]}
        state['epochs'].append(epoch_result)
        state.update(last_epoch=epoch, model=copy.deepcopy(model.state_dict()), optimizer=optimizer.state_dict(),
                     elapsed_seconds=previous_seconds + time.monotonic() - started)
        if any(not torch.equal(value, model.state_dict()[name]) for name, value in frozen.items()):
            raise ValueError('FROZEN_ENCODER_OR_BATCHNORM_STATISTIC_CHANGED')
        atomic_checkpoint(resume_path, state)
        record_event(output, event='epoch_complete', **epoch_result)
    model.load_state_dict(state['best_model'])
    logits, truth = classify.logits_for(model, validation, torch.device('cpu'))
    temperature = classify.fit_temperature(logits, truth)
    groups = np.array([row['group_id'] for row in partitions['val']])
    baseline, baseline_pred, _ = describe_predictions(truth, state['baseline_logits'].numpy(), classes, groups, payload.get('temperature', 1.0), rounds)
    candidate, predicted, probabilities = describe_predictions(truth, logits, classes, groups, temperature, rounds)
    candidate_path = output / 'candidate.pt'
    atomic_checkpoint(candidate_path, {**payload, 'state_dict': state['best_model'], 'temperature': float(temperature),
        'class_imbalance': imbalance, 'development_only': True, 'evaluation_device': 'cpu',
        'source_checkpoint_sha256': checkpoint_sha, 'fine_tuning': identity})
    restored = classify.build('resnet18', len(classes), pretrained=False).cpu().eval()
    restored.load_state_dict(torch.load(candidate_path, map_location='cpu', weights_only=True)['state_dict'])
    parity_loader = DataLoader(classify.ImageSet(partitions['val'][:batch_size], classes, val_tf), batch_size=batch_size)
    actual, _ = classify.logits_for(restored, parity_loader, torch.device('cpu'))
    parity = {'images': len(actual), 'max_logit_error': float(np.max(np.abs(actual - logits[:len(actual)]))),
              'argmax_disagreements': int(np.sum(actual.argmax(1) != logits[:len(actual)].argmax(1)))}
    if parity['max_logit_error'] > 0.0001 or parity['argmax_disagreements']:
        raise ValueError('PORTABLE_CANDIDATE_PARITY_FAILED')
    if sha256_file(checkpoint) != checkpoint_sha or sha256_file(manifest) != manifest_sha or sha256_file(ROOT / 'model_registry/models.json') != registry_sha:
        raise ValueError('SOURCE_ARTIFACT_OR_REGISTRY_CHANGED')
    with (output / 'predictions_validation.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle)
        writer.writerow(['entry', 'group_id', 'y_true', 'y_pred', 'baseline_y_pred'] + [f'p_{name}' for name in classes])
        writer.writerows([row['entry'], row['group_id'], classes[y], classes[p], classes[b], *prob.tolist()]
            for row, y, p, b, prob in zip(partitions['val'], truth, predicted, baseline_pred, probabilities))
    report = {'source_model_id': model_id, 'status': 'DEVELOPMENT_COMPLETED_REQUIRES_INDEPENDENT_FINAL_EVALUATION',
              'baseline_validation': baseline, 'candidate_validation': candidate, 'epochs': state['epochs'],
              'selected_epoch': state['best_epoch'], 'original_baseline_in_selection': True,
              'candidate_checkpoint_sha256': sha256_file(candidate_path), 'portable_parity': parity,
              'class_support': {key: {label: sum(row['label'] == label for row in rows) for label in classes} for key, rows in partitions.items()},
              'elapsed_seconds': previous_seconds + time.monotonic() - started, 'test_images_opened': 0,
              'source_artifacts_unchanged': True, 'registry_unchanged': True, 'frozen_parameters_and_buffers_unchanged': True,
              'model_registry_mutation': False, 'clinical_validation': False,
              'limitations': ['Selection and calibration reuse existing validation data.',
                  'Manifest near-duplicate groups do not establish patient independence.',
                  'Independent annotations, appropriate rights review and final external evaluation remain required.']}
    (output / 'development.json').write_text(json.dumps(report, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    record_event(output, event='complete', selected_epoch=state['best_epoch'],
                 validation_accuracy=candidate['metrics']['accuracy'], validation_macro_f1=candidate['metrics']['macro_f1'])
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-id', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--content-audit', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=3)
    parser.add_argument('--batch-size', type=int, default=16)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--learning-rate', type=float, default=0.0001)
    parser.add_argument('--bootstrap', type=int, default=200)
    parser.add_argument('--seed', type=int, default=20261118)
    parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    run(args.model_id, args.output, content_audit=args.content_audit, epochs=args.epochs,
        batch_size=args.batch_size, threads=args.threads, learning_rate=args.learning_rate,
        rounds=args.bootstrap, seed=args.seed, resume=args.resume)


if __name__ == '__main__':
    main()
