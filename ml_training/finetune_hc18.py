"""Resumable CPU decoder development with protected HC18 test membership.

Frozen source features are cached in bounded memory. Two fixed loss arms train
only the final two decoder stages. Validation selects an epoch with the original
baseline included. No test inference, registry writing or clinical activation.
"""
from __future__ import annotations

import argparse
import copy
import csv
import json
import math
from pathlib import Path
import shutil
import time

import numpy as np
from PIL import Image
from scipy import ndimage
import torch
from torch import nn
from torch.nn import functional as F
from torch.utils.data import DataLoader, Dataset

from ml_training import hc18_development as development
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, read_samples, sha256_file
from ml_training.finetune_classifier import atomic_checkpoint, record_event
from ml_training.volumetric_manifest import enforce_training_license

PREFIXES = ('model.1.submodule.2.', 'model.2.')
ARMS = {'dice_ce': 0.0, 'boundary_dice_ce': 4.0}
SEED = 20261118


def decoder_parts(network):
    outer = network.model
    if (not isinstance(outer, nn.Sequential) or len(outer) != 3 or not hasattr(outer[1], 'submodule')
            or outer[1].mode != 'cat' or outer[1].dim != 1):
        raise ValueError('SUPPORTED_OUTER_UNET_SKIP_REQUIRED')
    inner = outer[1].submodule
    if not isinstance(inner, nn.Sequential) or len(inner) != 3:
        raise ValueError('SUPPORTED_INNER_UNET_SKIP_REQUIRED')
    return outer, inner


def freeze_network(network):
    decoder_parts(network)
    for name, parameter in network.named_parameters(): parameter.requires_grad_(name.startswith(PREFIXES))
    network.eval()
    parameters = [parameter for parameter in network.parameters() if parameter.requires_grad]
    if not parameters: raise ValueError('DECODER_PARAMETERS_REQUIRED')
    return parameters


def frozen_features(network, images):
    outer, inner = decoder_parts(network)
    with torch.no_grad():
        skip = outer[0](images)
        deep = inner[1](inner[0](skip))
    return skip.detach(), deep.detach()


def decode(network, skip, deep):
    outer, inner = decoder_parts(network)
    return outer[2](torch.cat([skip, inner[2](deep)], dim=1))


def load_decoder(network, state):
    expected = {name for name in network.state_dict() if name.startswith(PREFIXES)}
    if set(state) != expected: raise ValueError('EXACT_DECODER_STATE_KEYS_REQUIRED')
    network.load_state_dict(state, strict=False)


def validate_arm_state(state, identity, arm, strength, epochs):
    if (state['identity'] != identity or state['arm'] != arm or state['boundary_strength'] != strength
            or not 0 <= state['last_epoch'] <= epochs
            or [row['epoch'] for row in state['epochs']] != list(range(1, state['last_epoch'] + 1))):
        raise ValueError('ARM_RESUME_IDENTITY_OR_HISTORY_MISMATCH')


def boundary_weights(target: np.ndarray, strength: float, sigma=2.0):
    if (target.ndim != 2 or target.dtype != bool or not math.isfinite(strength) or strength < 0
            or not math.isfinite(sigma) or sigma <= 0):
        raise ValueError('BINARY_TARGET_AND_FINITE_BOUNDARY_PARAMETERS_REQUIRED')
    if strength == 0 or not target.any(): return np.ones(target.shape, dtype=np.float32)
    edge = target & ~ndimage.binary_erosion(target)
    edge[0, :] = edge[-1, :] = edge[:, 0] = edge[:, -1] = False
    if not edge.any(): return np.ones(target.shape, dtype=np.float32)
    distance = ndimage.distance_transform_edt(~edge)
    return (1 + strength * np.exp(-distance ** 2 / (2 * sigma ** 2))).astype(np.float32)


def objective(logits, target, weights):
    if (logits.ndim != 4 or logits.shape[1] != 2 or target.shape != logits.shape[:1] + logits.shape[2:]
            or weights.shape != target.shape or not torch.isfinite(weights).all() or torch.any(weights <= 0)):
        raise ValueError('MATCHED_BINARY_LOGITS_TARGET_AND_POSITIVE_WEIGHTS_REQUIRED')
    probability = torch.softmax(logits, dim=1)[:, 1]
    truth = target.float()
    dice = (2 * (probability * truth).sum((1, 2)) + 1e-5) / (probability.sum((1, 2)) + truth.sum((1, 2)) + 1e-5)
    ce = F.cross_entropy(logits, target, reduction='none')
    weighted = (ce * weights).sum((1, 2)) / weights.sum((1, 2))
    return (1 - dice + weighted).mean()


def verify_integrity(path: Path, rows, originals):
    if path.stat().st_size > 16 * 1024**2: raise ValueError('BOUNDED_INTEGRITY_RECORD_REQUIRED')
    audit = json.loads(path.read_text())
    records = {row['entry']: row for row in audit['records']}
    if (len(records) != len(rows) or {row['entry'] for row in rows} != set(records)
            or not audit['derived_references_exact'] or audit['cross_split_gray_pixel_copy_sets'] != 0):
        raise ValueError('COMPLETE_NONLEAKING_HC18_SOURCE_AUDIT_REQUIRED')
    with (development.DATA_BASE / 'training_set_pixel_size_and_HC.csv').open(newline='', encoding='utf-8-sig') as handle:
        references = {row['filename']: row for row in csv.DictReader(handle)}
    assignments = {}
    for row in rows:
        recorded = records[row['entry']]
        if (recorded['split'] != row['split'] or recorded['group_id'] != row['group_id']
                or Path(recorded['image_path']) != Path(row['path']) or Path(recorded['filled_mask_path']) != Path(row['mask_file'])):
            raise ValueError('MANIFEST_AUDIT_IDENTITY_MISMATCH')
        info = references[Path(row['path']).name]
        if (float(row['pixel_size_mm']) != float(info['pixel size(mm)'])
                or float(row['head_circumference_mm']) != float(info['head circumference (mm)'])):
            raise ValueError('PUBLISHER_PHYSICAL_REFERENCE_MISMATCH')
        if assignments.setdefault(row['group_id'], row['split']) != row['split']:
            raise ValueError('CROSS_SPLIT_GROUP_LEAKAGE')
        for key, field in [('image', 'image_path'), ('outline', 'outline_path'), ('filled_mask', 'filled_mask_path')]:
            if sha256_file(Path(recorded[field])) != recorded['sha256'][key]:
                raise ValueError('SOURCE_CONTENT_CHANGED_SINCE_INTEGRITY_AUDIT')
    for filename, receipt in audit['source_receipts'].items():
        source = development.DATA_BASE / filename
        if sha256_file(source) != receipt['sha256'] or sha256_file(source.with_name(source.name + '.receipt.json')) != receipt['receipt_sha256']:
            raise ValueError('SOURCE_ARCHIVE_OR_TABLE_RECEIPT_CHANGED')
    if any(sha256_file(Path(name)) != value for name, value in originals.items()): raise ValueError('ORIGINAL_SOURCE_IDENTITY_CHANGED')
    return audit


def _json(path, value):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    temporary.replace(path)


def prepare_cache(network, payload, rows, train_n, directory, identity):
    cache = directory / 'cache'
    cache.mkdir(exist_ok=True)
    progress_path, complete_path = cache / 'progress.json', cache / 'complete.json'
    if complete_path.exists():
        receipt = json.loads(complete_path.read_text())
        if receipt['identity'] != identity: raise ValueError('CACHE_IDENTITY_MISMATCH')
        for name, expected in receipt['files'].items():
            if sha256_file(cache / name) != expected: raise ValueError('IMMUTABLE_CACHE_HASH_MISMATCH')
        return receipt
    progress = json.loads(progress_path.read_text()) if progress_path.exists() else None
    if progress and progress['identity'] != identity: raise ValueError('PARTIAL_CACHE_IDENTITY_MISMATCH')
    completed = progress['completed_rows'] if progress else 0
    if not 0 <= completed <= len(rows): raise ValueError('PARTIAL_CACHE_ROW_COUNT_INVALID')
    files = {}
    for index in range(completed, len(rows)):
        row = rows[index]
        with Image.open(row['path']) as image:
            tensor = development.model_inference.segmenter_tensor(payload, image)
        skip, deep = frozen_features(network, tensor)
        if progress is None:
            shapes = {'skip.npy': (len(rows), *skip.shape[1:]), 'deep.npy': (len(rows), *deep.shape[1:]),
                      'target.npy': (len(rows), payload['input_size'], payload['input_size'])}
            estimated_bytes = sum(int(np.prod(shape)) * (1 if name == 'target.npy' else 4) for name, shape in shapes.items())
            if shutil.disk_usage(cache).free < estimated_bytes + 5 * 1024**3:
                raise ValueError('CACHE_DISK_SPACE_AND_FIVE_GIB_RESERVE_REQUIRED')
            progress = {'identity': identity, 'completed_rows': 0, 'shapes': {name: list(shape) for name, shape in shapes.items()},
                        'estimated_bytes': estimated_bytes, 'training_rows': train_n, 'validation_rows': len(rows) - train_n}
            for name, shape in shapes.items():
                files[name] = np.lib.format.open_memmap(cache / name, mode='w+', dtype=np.uint8 if name == 'target.npy' else np.float32, shape=shape)
            record_event(directory, event='cache_started', rows=len(rows), estimated_bytes=estimated_bytes)
        elif not files:
            files = {name: np.load(cache / name, mmap_mode='r+', allow_pickle=False) for name in progress['shapes']}
            if any(list(value.shape) != progress['shapes'][name] for name, value in files.items()): raise ValueError('PARTIAL_CACHE_SHAPE_MISMATCH')
        with Image.open(row['mask_file']) as image:
            target = np.asarray(image.convert('L').resize((payload['input_size'],) * 2, Image.Resampling.NEAREST)) > 127
        files['skip.npy'][index] = skip[0].numpy()
        files['deep.npy'][index] = deep[0].numpy()
        files['target.npy'][index] = target.astype(np.uint8)
        if index == 0:
            with torch.inference_mode():
                error = float((network(tensor) - decode(network, skip, deep)).abs().max())
            if error > 1e-5: raise ValueError('CACHED_FEATURE_SOURCE_LOGIT_PARITY_FAILED')
            progress['source_logit_parity_first_image_max_error'] = error
        if (index + 1) % 25 == 0 or index + 1 == len(rows):
            for value in files.values(): value.flush()
            progress['completed_rows'] = index + 1
            _json(progress_path, progress)
            record_event(directory, event='cache_progress', completed_rows=index + 1, total=len(rows))
    files.clear()
    receipt = {**progress, 'files': {name: sha256_file(cache / name) for name in progress['shapes']},
               'entries': [row['entry'] for row in rows], 'splits': [row['split'] for row in rows],
               'precision': 'FLOAT32_FROZEN_FEATURES_NO_QUANTIZATION', 'test_images_encoded': 0}
    _json(complete_path, receipt)
    return receipt


class Cached(Dataset):
    def __init__(self, cache, indices, strength):
        self.skip = np.load(cache / 'skip.npy', mmap_mode='r', allow_pickle=False)
        self.deep = np.load(cache / 'deep.npy', mmap_mode='r', allow_pickle=False)
        self.target = np.load(cache / 'target.npy', mmap_mode='r', allow_pickle=False)
        self.indices, self.strength = list(indices), strength
    def __len__(self): return len(self.indices)
    def __getitem__(self, position):
        index = self.indices[position]
        target = np.array(self.target[index], dtype=bool)
        return (torch.from_numpy(np.array(self.skip[index])), torch.from_numpy(np.array(self.deep[index])),
                torch.from_numpy(target.astype(np.int64)), torch.from_numpy(boundary_weights(target, self.strength)))


def validation_logits(network, cached):
    outputs = []
    with torch.inference_mode():
        for skip, deep, _, _ in DataLoader(cached, batch_size=1, shuffle=False, num_workers=0):
            outputs.append(decode(network, skip, deep).float().numpy()[0])
    return outputs


def native_cases(logits, rows, *, distances=False):
    result = []
    for scores, row in zip(logits, rows):
        reference = development.image_array(row['mask_file']) > 127
        mask, status = development.apply_candidate(scores, (reference.shape[1], reference.shape[0]), .5, 'raw')
        case = {'entry': row['entry'], 'group_id': row['group_id'], **development.overlap(reference, mask), 'processing_status': status}
        if distances:
            spacing = float(row['pixel_size_mm'])
            distance = development._surface_distances(reference, mask, (spacing, spacing))
            case['hd95_mm'] = distance['hausdorff_95'] if distance else None
            case['measurement'] = development.measurement(mask, spacing, float(row['head_circumference_mm']))
        result.append(case)
    return result


def run(output: Path, integrity_audit: Path, *, epochs=4, batch_size=2, threads=2, learning_rate=2e-5, rounds=200, resume=False):
    if not 1 <= epochs <= 8 or not 1 <= batch_size <= 4 or not 1 <= threads <= 4 or not 100 <= rounds <= 1000:
        raise ValueError('BOUNDED_EPOCHS_BATCH_THREADS_AND_BOOTSTRAP_REQUIRED')
    if not math.isfinite(learning_rate) or not 0 < learning_rate <= 1e-4: raise ValueError('BOUNDED_FINITE_LEARNING_RATE_REQUIRED')
    if not resume and output.exists(): raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    if resume and (output / 'development.json').exists(): raise ValueError('RUN_ALREADY_COMPLETED')
    registry_path, task_path = ROOT / 'model_registry/models.json', ROOT / 'dataset_registry/tasks.json'
    source = next(row for row in json.loads(registry_path.read_text())['models'] if row['model_id'] == development.MODEL_ID)
    if not development.model_inference.research_gate(source)['allowed']: raise PermissionError('SOURCE_RESEARCH_GATE_BLOCKED')
    rights = enforce_training_license({'dataset_id': 'hc18-fetal-head'})
    require_training_authorization(development.MODEL_ID, 'hc18-fetal-head')
    bundle = source['artifact_bundle']
    checkpoint, manifest = [ROOT / bundle[key] for key in ['checkpoint_path', 'split_manifest_path']]
    if sha256_file(checkpoint) != bundle['checkpoint_sha256']: raise ValueError('SOURCE_CHECKPOINT_HASH_MISMATCH')
    originals = {str(path): sha256_file(path) for path in [checkpoint, manifest, registry_path, task_path, ROOT / bundle['evaluation_report_path']]}
    rows = read_samples(manifest)
    audit = verify_integrity(integrity_audit, rows, originals)
    partitions = {split: [row for row in rows if row['split'] == split] for split in ['train', 'val', 'test']}
    if not partitions['train'] or not partitions['val']: raise ValueError('TRAIN_AND_VALIDATION_REQUIRED')
    identity = {'source_model_id': development.MODEL_ID, 'originals': originals, 'integrity_audit_sha256': sha256_file(integrity_audit),
        'code_sha256': sha256_file(Path(__file__)), 'shared_code_sha256': {name: sha256_file(ROOT / name) for name in
            ['ml_training/hc18_development.py', 'ml_training/hc18_measure.py', 'backend/app/services/model_inference.py', 'ml_training/finetune_classifier.py']},
        'epochs_per_arm': epochs, 'batch_size': batch_size, 'threads': threads, 'learning_rate': learning_rate,
        'bootstrap_rounds': rounds, 'seed': SEED, 'arms': ARMS, 'trainable_prefixes': PREFIXES,
        'boundary_sigma_model_pixels': 2.0, 'weight_decay': 1e-4, 'batchnorm_statistics': 'FROZEN', 'augmentation': 'NONE',
        'selection': 'HIGHEST_NATIVE_VALIDATION_MEAN_DICE_WITH_ORIGINAL_BASELINE_INCLUDED', 'device': 'cpu',
        'test_images_fitted_or_predicted': 0, 'clinical_activation': False}
    # JSON normalization keeps tuples stable across epoch-boundary resume.
    identity = json.loads(json.dumps(identity))
    if resume:
        if json.loads((output / 'protocol.json').read_text())['identity'] != identity: raise ValueError('RESUME_IDENTITY_OR_SETTINGS_MISMATCH')
    else:
        output.mkdir(parents=True, exist_ok=False)
        _json(output / 'protocol.json', {'identity': identity, 'rights': rights, 'partitions': {key: len(value) for key, value in partitions.items()},
              'training_cache_scope': 'TRAIN_AND_VALIDATION_FROZEN_FEATURES_ROLE_SEPARATED_TEST_NOT_ENCODED',
              'source_integrity_files': audit['source_files_checked'], 'validation_scope': 'REUSED_DEVELOPMENT_NOT_INDEPENDENT_FINAL_COHORT'})
    torch.set_num_threads(threads); torch.manual_seed(SEED)
    payload = torch.load(checkpoint, map_location='cpu', weights_only=True)
    if (payload['kind'] != 'semantic_segmenter' or payload['classes'] != ['fetal_head']
            or payload['dataset_version'] != bundle['dataset_version']): raise ValueError('EXACT_SOURCE_CONTRACT_REQUIRED')
    network = development.build_network(payload).cpu()
    network.load_state_dict(payload['state_dict'])
    parameters = freeze_network(network)
    trainable_names = {name for name, parameter in network.named_parameters() if parameter.requires_grad}
    frozen = {name: tensor.clone() for name, tensor in network.state_dict().items() if name not in trainable_names}
    source_decoder = {name: tensor.clone() for name, tensor in network.state_dict().items() if name.startswith(PREFIXES)}
    ordered = partitions['train'] + partitions['val']; train_n = len(partitions['train'])
    started = time.monotonic()
    receipt = prepare_cache(network, payload, ordered, train_n, output, identity)
    validation = Cached(output / 'cache', range(train_n, len(ordered)), 0)
    baseline_logits = validation_logits(network, validation)
    baseline = native_cases(baseline_logits, partitions['val'])
    best_dice = float(np.mean([row['dice'] for row in baseline])); best_epoch, best_arm, best_decoder = 0, 'original', copy.deepcopy(source_decoder)
    arm_results = []
    for arm, strength in ARMS.items():
        arm_path = output / arm; arm_path.mkdir(exist_ok=True)
        state_path = arm_path / 'resume.pt'
        load_decoder(network, source_decoder); network.eval()
        optimizer = torch.optim.AdamW(parameters, lr=learning_rate, weight_decay=1e-4)
        state = torch.load(state_path, map_location='cpu', weights_only=True) if state_path.exists() else {
            'identity': identity, 'arm': arm, 'boundary_strength': strength,
            'last_epoch': 0, 'decoder': copy.deepcopy(source_decoder), 'optimizer': optimizer.state_dict(),
            'epochs': [], 'best_dice': best_dice if best_arm == 'original' else float(np.mean([row['dice'] for row in baseline])),
            'best_epoch': 0, 'best_decoder': copy.deepcopy(source_decoder)}
        validate_arm_state(state, identity, arm, strength, epochs)
        load_decoder(network, state['decoder']); optimizer.load_state_dict(state['optimizer'])
        dataset = Cached(output / 'cache', range(train_n), strength)
        for epoch in range(state['last_epoch'] + 1, epochs + 1):
            torch.manual_seed(SEED + epoch)
            training = DataLoader(dataset, batch_size=batch_size, shuffle=True, num_workers=0,
                                  generator=torch.Generator().manual_seed(SEED + epoch))
            seen, total = 0, 0.0
            for step, (skip, deep, target, weights) in enumerate(training, 1):
                optimizer.zero_grad(set_to_none=True)
                loss = objective(decode(network, skip, deep), target, weights)
                if not torch.isfinite(loss): raise ValueError('NONFINITE_TRAINING_LOSS')
                loss.backward(); nn.utils.clip_grad_norm_(parameters, 5, error_if_nonfinite=True); optimizer.step()
                total += float(loss.detach()) * len(target); seen += len(target)
                if step % 100 == 0: record_event(output, event='training', arm=arm, epoch=epoch, images_seen=seen, train_loss=total / seen)
            logits = validation_logits(network, validation)
            cases = native_cases(logits, partitions['val'])
            dice = float(np.mean([row['dice'] for row in cases]))
            if any(not torch.equal(value, network.state_dict()[name]) for name, value in frozen.items()):
                raise ValueError('FROZEN_WEIGHTS_OR_BATCHNORM_STATISTIC_CHANGED')
            decoder = {name: tensor.clone() for name, tensor in network.state_dict().items() if name.startswith(PREFIXES)}
            if dice > state['best_dice']: state.update(best_dice=dice, best_epoch=epoch, best_decoder=copy.deepcopy(decoder))
            epoch_result = {'arm': arm, 'epoch': epoch, 'training_images': seen, 'train_loss': total / seen, 'validation_native_dice': dice}
            state['epochs'].append(epoch_result)
            state.update(last_epoch=epoch, decoder=decoder, optimizer=optimizer.state_dict())
            atomic_checkpoint(state_path, state)
            record_event(output, event='epoch_complete', **epoch_result)
        if state['best_dice'] > best_dice:
            best_dice, best_epoch, best_arm, best_decoder = state['best_dice'], state['best_epoch'], arm, copy.deepcopy(state['best_decoder'])
        arm_results.append({'arm': arm, 'epochs': state['epochs'], 'best_dice': state['best_dice'], 'best_epoch': state['best_epoch']})
    load_decoder(network, best_decoder)
    candidate_payload = {**payload, 'state_dict': copy.deepcopy(network.state_dict()), 'development_only': True,
                         'source_checkpoint_sha256': bundle['checkpoint_sha256'], 'decoder_development': identity}
    atomic_checkpoint(output / 'candidate.pt', candidate_payload)
    # Actual full-network predictions of every validation image verify cache replay.
    cached_logits = validation_logits(network, validation)
    reopened = torch.load(output / 'candidate.pt', map_location='cpu', weights_only=True)
    if reopened['decoder_development'] != identity: raise ValueError('PORTABLE_CANDIDATE_IDENTITY_MISMATCH')
    restored = development.build_network(reopened).cpu().eval(); restored.load_state_dict(reopened['state_dict'])
    actual_logits, errors, disagreements = [], [], 0
    with torch.inference_mode():
        for row, expected in zip(partitions['val'], cached_logits):
            with Image.open(row['path']) as image:
                actual = restored(development.model_inference.segmenter_tensor(payload, image)).float().numpy()[0]
            errors.append(float(np.abs(actual - expected).max()))
            disagreements += int(np.sum(actual.argmax(0) != expected.argmax(0)))
            actual_logits.append(actual)
    if max(errors) > 1e-4 or disagreements: raise ValueError('FULL_NETWORK_VALIDATION_CACHE_PARITY_FAILED')
    baseline_cases = native_cases(baseline_logits, partitions['val'], distances=True)
    candidate_cases = native_cases(actual_logits, partitions['val'], distances=True)
    if any(sha256_file(Path(path)) != expected for path, expected in originals.items()): raise ValueError('ORIGINAL_SOURCE_CHANGED')
    if any(sha256_file(output / 'cache' / name) != expected for name, expected in receipt['files'].items()): raise ValueError('IMMUTABLE_CACHE_CHANGED')
    result = {'status': 'EXPLORATORY_DECODER_DEVELOPMENT_COMPLETE', 'source_model_id': development.MODEL_ID,
        'selected_arm': best_arm, 'selected_epoch': best_epoch, 'arms': arm_results,
        'baseline_validation': development.describe(baseline_cases, rounds), 'candidate_validation': development.describe(candidate_cases, rounds),
        'cases': {'baseline': baseline_cases, 'candidate': candidate_cases}, 'candidate_checkpoint_sha256': sha256_file(output / 'candidate.pt'),
        'trained_parameters': sum(value.numel() for value in parameters), 'frozen_tensors_preserved': len(frozen),
        'portable_full_network_parity': {'images': len(actual_logits), 'max_logit_error': max(errors), 'pixel_argmax_disagreements': disagreements},
        'source_artifacts_preserved': True, 'test_images_fitted_or_predicted': 0, 'models_promoted': 0, 'clinical_validation': False,
        'seconds_this_execution': time.monotonic() - started,
        'limitations': ['Validation selects loss/epoch after prior development and is not an independent final cohort.',
            'Filename groups and publisher ellipse references do not establish new physical-patient or clinical annotation independence.',
            'Frozen source encoder retains prior development history; no clinical promotion follows from improved development scores.']}
    _json(output / 'development.json', result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only', required=True, action='store_true')
    parser.add_argument('--output', type=Path, required=True); parser.add_argument('--integrity-audit', type=Path, required=True)
    parser.add_argument('--epochs', type=int, default=4); parser.add_argument('--batch-size', type=int, default=2)
    parser.add_argument('--threads', type=int, default=2); parser.add_argument('--learning-rate', type=float, default=2e-5)
    parser.add_argument('--bootstrap', type=int, default=200); parser.add_argument('--resume', action='store_true')
    args = parser.parse_args()
    result = run(args.output, args.integrity_audit, epochs=args.epochs, batch_size=args.batch_size,
                 threads=args.threads, learning_rate=args.learning_rate, rounds=args.bootstrap, resume=args.resume)
    print(json.dumps({'status': result['status'], 'selected_arm': result['selected_arm'], 'selected_epoch': result['selected_epoch']}))


if __name__ == '__main__': main()
