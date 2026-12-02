"""Isolated PTB-XL development; baseline and controlled ECG/demographic arms."""
from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
from collections import Counter
import copy
import csv
import hashlib
import json
import math
from pathlib import Path

import numpy as np
from scipy.special import expit
import torch
from torch import nn
from torch.utils.data import DataLoader, Dataset

from ml_training import ecg, ecg_fusion, ptbxl
from ml_training.ecg_data import audit_sources, curated_records, save_manifest, select_development, source_metadata, strict_signal, verify_audit
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, seed_worker, set_seed, sha256_file
from ml_training.development_run import DevelopmentRun
from ml_training.volumetric_manifest import enforce_training_license


def exact_f1_threshold(y, probability):
    y, probability = np.asarray(y), np.asarray(probability)
    if y.ndim != 1 or y.shape != probability.shape or not len(y) or not np.isin(y, [0, 1]).all() or not np.isfinite(probability).all() or np.any((probability < 0) | (probability > 1)):
        raise ValueError('FINITE_MATCHED_BINARY_THRESHOLD_INPUTS_REQUIRED')
    order = np.argsort(-probability, kind='stable'); truth, scores = y[order], probability[order]
    tp = np.cumsum(truth); fp = np.cumsum(1 - truth); total = int(truth.sum())
    endpoints = np.r_[np.flatnonzero(scores[:-1] != scores[1:]), len(scores) - 1]
    best = max(endpoints, key=lambda i: (2 * tp[i] / (total + tp[i] + fp[i]) if total + tp[i] + fp[i] else 0., scores[i]))
    return float(scores[best])


def development_label_conflicts(records, audit):
    # Protected test labels cannot influence development conflict policy.
    by_id = {row['ecg_id']: row for row in records if row['split'] in {'train', 'val'}}
    conflicts = []
    for group in audit['physical_signal_duplicate_sets']:
        members = [by_id[row['ecg_id']] for row in group['records'] if row['ecg_id'] in by_id]
        if len({tuple(row['labels']) for row in members}) > 1:
            conflicts.append({'physical_sha256': group['sha256'], 'records': members, 'reviewer': None, 'decision': None, 'status': 'UNREVIEWED'})
    return conflicts


class SignalSet(Dataset):
    def __init__(self, cache, indices, mean, std, demographics, labels):
        self.cache = np.load(cache, mmap_mode='r', allow_pickle=False)
        self.indices, self.mean, self.std, self.demographics, self.labels = indices, mean[:, None], std[:, None], demographics, labels
    def __len__(self): return len(self.indices)
    def __getitem__(self, index):
        absolute = self.indices[index]
        x = (np.array(self.cache[absolute], copy=True) - self.mean) / self.std
        return torch.from_numpy(x), torch.from_numpy(self.demographics[absolute]), torch.from_numpy(self.labels[absolute])


def cache_development(run, root, records):
    cache = run.child('signals-development.npy')
    sums, squares, count = np.zeros(12), np.zeros(12), 0
    with cache.open('xb') as handle:
        np.lib.format.write_array_header_2_0(handle, {'descr': '<f4', 'fortran_order': False, 'shape': (len(records), 12, 1000)})
        for record in records:
            if record['split'] not in {'train', 'val'}: raise ValueError('TEST_SIGNAL_MUST_NOT_ENTER_DEVELOPMENT_CACHE')
            signal = strict_signal(root, record)
            handle.write(np.ascontiguousarray(signal, dtype='<f4').tobytes())
            if record['split'] == 'train':
                numeric = signal.astype(np.float64)
                sums += numeric.sum(axis=1); squares += (numeric**2).sum(axis=1); count += signal.shape[1]
    if count == 0: raise ValueError('TRAINING_SIGNALS_REQUIRED_FOR_NORMALISATION')
    mean = (sums / count).astype(np.float32)
    std = (np.sqrt(np.maximum(squares / count - (sums / count)**2, 0)) + 1e-6).astype(np.float32)
    labels = np.array([[int(name in row['labels']) for name in ptbxl.SUPERCLASSES] for row in records], dtype=np.float32)
    indices = {split: [index for index, row in enumerate(records) if row['split'] == split] for split in ('train', 'val')}
    if any(set(labels[indices[split], k]) != {0., 1.} for split in indices for k in range(5)):
        raise ValueError('BOTH_BINARY_OUTCOMES_REQUIRED_FOR_EVERY_TRAIN_AND_VALIDATION_SUPERCLASS')
    return cache, mean, std, labels, indices


def selected_demographics(root, records):
    selected = {row['ecg_id']: index for index, row in enumerate(records)}
    result = np.zeros((len(records), 4), dtype=np.float32)
    found = set()
    with (root / 'ptbxl_database.csv').open(newline='', encoding='utf-8') as handle:
        for row in csv.DictReader(handle):
            ecg_id = int(row['ecg_id'])
            if ecg_id not in selected: continue
            if ecg_id in found: raise ValueError('UNIQUE_SELECTED_DEMOGRAPHIC_RECORD_REQUIRED')
            found.add(ecg_id)
            age = float(row['age']) if row.get('age', '').strip() else None
            if age is not None and not math.isfinite(age): raise ValueError('FINITE_OR_MISSING_SELECTED_AGE_REQUIRED')
            sex = {'0': 'M', '0.0': 'M', '1': 'F', '1.0': 'F'}.get(row.get('sex', ''))
            result[selected[ecg_id]] = ecg_fusion.demographic_vector(age, sex)
    if found != set(selected): raise ValueError('COMPLETE_SELECTED_DEMOGRAPHIC_BINDING_REQUIRED')
    return result


@torch.no_grad()
def logits_for(model, loader, dev, fusion):
    model.eval(); predictions, labels = [], []
    for x, demographics, y in loader:
        output = model(x.to(dev), demographics.to(dev)) if fusion else model(x.to(dev))
        predictions.append(output.float().cpu().numpy()); labels.append(y.numpy())
    logits, truth = np.concatenate(predictions), np.concatenate(labels)
    if not np.isfinite(logits).all(): raise ValueError('FINITE_ECG_VALIDATION_LOGITS_REQUIRED')
    return logits, truth


def train_arm(model, dataset, val_loader, args, dev, run, fusion):
    model.to(dev)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    steps = args.epochs * math.ceil(len(dataset) / args.batch_size)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=steps) if steps > 10 else None
    best, score, best_epoch, history = None, -1., -1, []
    criterion = nn.BCEWithLogitsLoss()
    for epoch in range(1, args.epochs + 1):
        set_seed(args.seed + epoch)
        generator = torch.Generator(device=dev).manual_seed(args.seed + epoch)
        loader = DataLoader(dataset, batch_size=args.batch_size, shuffle=True, drop_last=False, num_workers=0,
            worker_init_fn=seed_worker, generator=torch.Generator().manual_seed(args.seed + epoch))
        model.train(); total, seen = 0., 0
        for x, demographics, y in loader:
            x, demographics, y = x.to(dev), demographics.to(dev), y.to(dev)
            scale = torch.empty((len(x), 1, 1), device=dev).uniform_(.9, 1.1, generator=generator)
            augmented = x * scale + .01 * torch.randn(x.shape, device=dev, generator=generator)
            optimizer.zero_grad(set_to_none=True)
            output = model(augmented, demographics) if fusion else model(augmented)
            loss = criterion(output.float(), y)
            if not torch.isfinite(loss): raise ValueError('NONFINITE_ECG_TRAINING_LOSS')
            loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), 5, error_if_nonfinite=True); optimizer.step()
            if scheduler: scheduler.step()
            total += float(loss.detach()) * len(x); seen += len(x)
        logits, truth = logits_for(model, val_loader, dev, fusion)
        auroc = ecg.macro_auroc(truth, expit(logits))
        if auroc is None or not math.isfinite(auroc): raise ValueError('COMPLETE_VALIDATION_AUROC_SUPPORT_REQUIRED')
        if auroc > score: best, score, best_epoch = copy.deepcopy({key: value.cpu() for key, value in model.state_dict().items()}), auroc, epoch
        item = {'epoch': epoch, 'training_records': seen, 'training_loss': total / seen, 'validation_macro_auroc': auroc}
        history.append(item); run.log(**item)
    model.load_state_dict(best)
    return best, best_epoch, history


def validation_metrics(logits, truth, platt, thresholds):
    raw = expit(logits)
    probability = expit(np.stack([a * logits[:, k] + b for k, (a, b) in enumerate(platt)], axis=1))
    predicted = probability >= np.array(thresholds)
    per_class = []
    for k, name in enumerate(ptbxl.SUPERCLASSES):
        per_class.append({'class': name, **ecg.binary_stats(truth[:, k], predicted[:, k]),
            'auroc': ecg._auroc(truth[:, k], probability[:, k]), 'auprc': ecg._average_precision(truth[:, k], probability[:, k]),
            'brier': float(np.mean((probability[:, k] - truth[:, k])**2)), 'ece_raw': ecg.ece(truth[:, k], raw[:, k]), 'ece_platt': ecg.ece(truth[:, k], probability[:, k])})
    metrics = {'exact_match_accuracy_all_five_labels': float(np.mean(np.all(predicted == truth, axis=1))),
        'labelwise_accuracy': float(np.mean(predicted == truth)), 'macro_auroc': ecg.macro_auroc(truth, probability),
        'macro_f1': float(np.mean([row['f1'] for row in per_class])),
        'macro_ppv': float(np.mean([row['ppv'] for row in per_class])) if all(row['ppv'] is not None for row in per_class) else None,
        'per_class': per_class, 'confidence_intervals_95': {'status': 'WITHHELD_REUSED_EPOCH_SELECTION_CALIBRATION_AND_THRESHOLD_VALIDATION'},
        'clinical_validation': False, 'target_98_percent_qualified': False}
    return metrics, probability


def main(argv=None, *, paired_fusion=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model-id', default='ptbxl_ecg_demographic_fusion' if paired_fusion else 'ptbxl_ecg_baseline')
    parser.add_argument('--development-only', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--dataset-root', type=Path, default=ptbxl.DATASET_DIR)
    mode = parser.add_mutually_exclusive_group(); mode.add_argument('--prepare-only', action='store_true'); mode.add_argument('--audit-only', action='store_true')
    parser.add_argument('--source-audit', type=Path)
    parser.add_argument('--curate-development-copies', action='store_true')
    parser.add_argument('--exploratory', action='store_true', help='Explicitly retain unresolved development label-conflict limitations')
    parser.add_argument('--epochs', type=int, default=40)
    parser.add_argument('--batch-size', type=int, default=64)
    parser.add_argument('--lr', type=float, default=.001)
    parser.add_argument('--weight-decay', type=float, default=.01)
    parser.add_argument('--seed', type=int, default=20261024)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--max-train-patients', type=int, default=0)
    parser.add_argument('--max-val-patients', type=int, default=0)
    args = parser.parse_args(argv)
    if (min(args.epochs, args.batch_size, args.threads) < 1 or min(args.max_train_patients, args.max_val_patients) < 0
            or not math.isfinite(args.lr) or args.lr <= 0 or not math.isfinite(args.weight_decay) or args.weight_decay < 0): parser.error('Valid positive ECG settings and nonnegative patient caps required')
    require_training_authorization(args.model_id, 'ptb-xl-1.0.1')
    tasks_path, registry_path = ROOT / 'dataset_registry/tasks.json', ROOT / 'model_registry/models.json'
    tasks = json.loads(tasks_path.read_text(encoding='utf-8'))
    matches = [(d, t) for d in tasks['datasets'] for t in d['tasks'] if d['id'] == 'ptb-xl-1.0.1' and t['task_id'] == 'ptbxl-diagnostic-superclass']
    if len(matches) != 1: raise ValueError('CANONICAL_PTBXL_DATASET_TASK_REQUIRED')
    dataset, task = matches[0]
    if task.get('type') != 'ECG_MULTILABEL' or task.get('training_eligible') is not True: raise PermissionError('PTBXL_TASK_NOT_TRAINING_ELIGIBLE')
    rights = enforce_training_license({'dataset_id': dataset['id']}, tasks_path)
    root = args.dataset_root.resolve()
    records, sums, metadata = source_metadata(root)
    if metadata['dataset_version'] != task['preparation']['dataset_version']: raise ValueError('CANONICAL_PTBXL_SOURCE_VERSION_MISMATCH')
    originals = {str(path): sha256_file(path) for path in (tasks_path, registry_path, root / 'ptbxl_database.csv', root / 'scp_statements.csv', root / 'SHA256SUMS.txt')}
    for name in ('dataset_registry/release_context.json', 'rights_registry/resources.json'):
        path = ROOT / name
        if path.is_file(): originals[str(path)] = sha256_file(path)
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    source_models = {'ptbxl_ecg_baseline', 'ptbxl_ecg_demographic_fusion'} if paired_fusion else {args.model_id}
    for model in registry['models']:
        if model['model_id'] not in source_models: continue
        for key in ('checkpoint_path', 'evaluation_report_path', 'model_card_path'):
            name = model.get('artifact_bundle', {}).get(key)
            if name and (ROOT / name).is_file(): originals[str((ROOT / name).resolve())] = sha256_file(ROOT / name)
    blockers = []; audit = None; view = records; excluded = []
    if args.source_audit:
        audit = verify_audit(args.source_audit, root, records, sums, current_bytes=not args.prepare_only and not args.audit_only, allow_crossing=True)
        crossings = any(group['crosses_splits'] for group in audit['physical_signal_duplicate_sets'] + audit['raw_signal_duplicate_sets'])
        if crossings:
            if args.curate_development_copies: view, excluded = curated_records(records, audit)
            else: blockers.append('CROSS_SPLIT_PTBXL_SIGNAL_COPIES_REQUIRE_CURATION')
    else: blockers.append('FULL_PTBXL_SOURCE_AUDIT_REQUIRED')
    conflicts = development_label_conflicts(view, audit) if audit else []
    if conflicts and not args.exploratory: blockers.append('DEVELOPMENT_WAVEFORM_LABEL_CONFLICT_REVIEW_OR_EXPLORATORY_SCOPE_REQUIRED')
    selected = select_development(view, args.seed, args.max_train_patients, args.max_val_patients)
    if not all(any(row['split'] == split for row in selected) for split in ('train', 'val')): raise ValueError('NONEMPTY_ECG_DEVELOPMENT_PARTITIONS_REQUIRED')
    if blockers and not args.prepare_only and not args.audit_only: raise PermissionError(';'.join(blockers))
    run = DevelopmentRun(args.model_id, task['task_id'], vars(args), args.output)
    save_manifest(run.child('original-source-split-manifest.csv'), records)
    save_manifest(run.child('view-split-manifest.csv'), view)
    candidate_records = selected + [row for row in records if row['split'] == 'test']
    save_manifest(run.child('split-manifest.csv'), candidate_records)
    save_manifest(run.child('selected-development-manifest.csv'), selected)
    view_version = hashlib.sha256((metadata['dataset_version'] + ':' + sha256_file(run.child('split-manifest.csv'))).encode()).hexdigest()
    snapshot = {'originals': originals, 'rights': rights, 'metadata': metadata, 'source_dataset_version': metadata['dataset_version'], 'development_view_version': view_version,
        'source_audit': {'path': str(args.source_audit), 'sha256': sha256_file(args.source_audit)} if args.source_audit else None,
        'source_code_sha256': sha256_file(Path(__file__)), 'data_code_sha256': sha256_file(Path(__import__('ml_training.ecg_data', fromlist=['x']).__file__)),
        'paired_fusion': paired_fusion, 'initialization': 'RANDOM_FROM_SCRATCH_NO_PRETRAINED_WEIGHTS', 'fit_blockers': blockers,
        'source_split_counts': dict(Counter(row['split'] for row in records)), 'view_split_counts': dict(Counter(row['split'] for row in view)),
        'selected_split_counts': dict(Counter(row['split'] for row in selected)), 'protected_test_rows': sum(row['split'] == 'test' for row in records),
        'excluded_source_records': excluded, 'unresolved_development_label_conflicts': conflicts, 'independent_reference_adjudication': False}
    run.write_json('source-snapshot.json', snapshot)
    if args.prepare_only:
        run.write_json('preparation.json', {'status': 'PREPARED_NOT_TRAINED', 'fit_blockers': blockers, 'signals_decoded': 0, 'model_constructed': False, 'models_promoted': 0})
        return 0
    if args.audit_only:
        audit_sources(root, records, sums, run.child('source-audit'))
        return 0
    torch.set_num_threads(args.threads); set_seed(args.seed)
    if args.device == 'cuda' and (not torch.cuda.is_available() or not torch.cuda.device_count()): raise RuntimeError('EXPLICIT_ECG_CUDA_UNAVAILABLE')
    dev = torch.device(args.device)
    cache, mean, std, labels, indices = cache_development(run, root, selected)
    demographics = selected_demographics(root, selected) if paired_fusion else np.zeros((len(selected), 4), dtype=np.float32)
    datasets = {split: SignalSet(cache, values, mean, std, demographics, labels) for split, values in indices.items()}
    val_loader = DataLoader(datasets['val'], batch_size=args.batch_size, shuffle=False)
    results = {}; initial_shared = {}; pending_candidates = []
    for arm in (('ecg_only', 'fusion') if paired_fusion else ('ecg_only',)):
        set_seed(args.seed)
        model = ecg_fusion.FusionNet(5) if arm == 'fusion' else ecg.ResNet1d(5)
        shared = {key: value for key, value in model.state_dict().items() if key.startswith(('stem.', 'layers.'))}
        identity = hashlib.sha256(b''.join(key.encode() + value.detach().cpu().numpy().tobytes() for key, value in sorted(shared.items()))).hexdigest()
        initial_shared[arm] = identity
        if paired_fusion and arm == 'fusion' and identity != initial_shared['ecg_only']: raise ValueError('PAIRED_ECG_SHARED_INITIALISATION_MISMATCH')
        arm_run = DevelopmentRun(args.model_id + '.' + arm, task['task_id'], vars(args), run.child(arm)) if paired_fusion else run
        state, epoch, history = train_arm(model, datasets['train'], val_loader, args, dev, arm_run, arm == 'fusion')
        logits, truth = logits_for(model, val_loader, dev, arm == 'fusion')
        platt = ecg.fit_platt(logits, truth)
        if not np.isfinite(np.array(platt)).all(): raise ValueError('FINITE_ECG_CALIBRATION_PARAMETERS_REQUIRED')
        calibrated = expit(np.stack([a * logits[:, k] + b for k, (a, b) in enumerate(platt)], axis=1))
        thresholds = [exact_f1_threshold(truth[:, k], calibrated[:, k]) for k in range(5)]
        metrics, probability = validation_metrics(logits, truth, platt, thresholds)
        checkpoint, checkpoint_sha = arm_run.save_checkpoint({'kind': 'ecg_classifier', 'arch': 'resnet1d_compact_demographic_fusion' if arm == 'fusion' else 'resnet1d_compact',
            'state_dict': state, 'classes': ptbxl.SUPERCLASSES, 'leads': ptbxl.LEADS, 'sampling_rate_hz': 100, 'samples': 1000,
            'lead_mean_mv': mean.tolist(), 'lead_std_mv': std.tolist(), 'platt': [list(value) for value in platt], 'thresholds': thresholds,
            'dataset_version': view_version, 'source_dataset_version': metadata['dataset_version'], 'development_only': True, 'evaluation_device': dev.type,
            'task_id': task['task_id'], 'source_dataset_license': ptbxl.LICENSE,
            'demographic_encoding': 'app.services.ecg_inference.demographic_vector v1' if arm == 'fusion' else None})
        report = arm_run.write_json('report.json', {'model_id': arm_run.model_id, 'arm': arm, **snapshot, 'validation': metrics,
            'history': history, 'best_epoch': epoch, 'checkpoint_sha256': checkpoint_sha, 'selected_validation_records': len(truth),
            'held_out_test': {'status': 'NOT_EVALUATED'}, 'clinical_validation': False, 'model_registry_mutation': False,
            'notice': 'Existing public-label development data only; reused validation selection/calibration/threshold fitting, not independent model evidence.'})
        preprocessing = arm_run.write_json('preprocessing.json', {'sampling_rate_hz': 100, 'samples': 1000, 'leads': ptbxl.LEADS,
            'units': 'mV', 'training_only_lead_mean_mv': mean.tolist(), 'training_only_lead_std_mv': std.tolist(),
            'demographic_encoding': 'app.services.ecg_inference.demographic_vector v1' if arm == 'fusion' else None})
        label_file = arm_run.write_json('labels.json', {'classes': ptbxl.SUPERCLASSES, 'source': 'diagnostic SCP superclass metadata; not independent clinical diagnoses'})
        threshold_file = arm_run.write_json('thresholds.json', {'rule': 'per-class maximum F1 over complete observed score ties', 'values': thresholds, 'fitted_on': 'reused development validation'})
        calibration = arm_run.write_json('calibration.json', {'method': 'per-class Platt scaling', 'values': [list(value) for value in platt], 'fitted_on': 'reused development validation', 'independent_assessment': False})
        card = arm_run.write_text('model-card.md', f'# Development candidate {arm_run.model_id}\n\n'
            f'Arm `{arm}`; selected epoch {epoch}. Validation macro AUROC {metrics["macro_auroc"]:.6f}; exact five-label match {metrics["exact_match_accuracy_all_five_labels"]:.6f}.\n\n'
            f'Source: PTB-XL 1.0.1; {ptbxl.LICENSE["name"]}. {ptbxl.LICENSE["citation"]}\n\n'
            'Inputs are ten-second, 100 Hz, 12-lead signals in physical mV. Superclasses aggregate publisher SCP statements and are not independently adjudicated clinical diagnoses.\n\n'
            'No test signal was fitted or predicted. Existing public annotation conflicts remain explicit. No independent clinical qualification, publication approval or model promotion.\n')
        manifest_path = arm_run.copy_file('split-manifest.csv', run.child('split-manifest.csv')) if paired_fusion else run.child('split-manifest.csv')
        with arm_run.child('predictions-validation.csv').open('x', newline='', encoding='utf-8') as handle:
            writer = csv.writer(handle); writer.writerow(['ecg_id', 'patient_id', *['y_' + c for c in ptbxl.SUPERCLASSES], *['p_' + c for c in ptbxl.SUPERCLASSES]])
            for index, target, probabilities in zip(indices['val'], truth, probability): writer.writerow([selected[index]['ecg_id'], selected[index]['patient_id'], *target.tolist(), *probabilities.tolist()])
        pending_candidates.append((arm_run, {'weights': checkpoint, 'preprocessing': preprocessing, 'labels': label_file, 'thresholds': threshold_file,
            'calibration': calibration, 'evaluation': report, 'split_manifest': manifest_path, 'model_card': card}))
        results[arm] = metrics
    verify_audit(args.source_audit, root, records, sums, current_bytes=True, allow_crossing=True)
    if any(sha256_file(Path(path)) != value for path, value in originals.items()): raise ValueError('ORIGINAL_ECG_SOURCE_OR_REGISTRY_CHANGED')
    for candidate_run, sources in pending_candidates: candidate_run.candidate(sources)
    run.write_json('comparison.json', {'arms': results, 'initial_shared_encoder_sha256': initial_shared,
        'same_epoch_data_order_and_augmentation_generator_seeds': True, 'paired_validation_macro_auroc_difference': results['fusion']['macro_auroc'] - results['ecg_only']['macro_auroc'] if paired_fusion else None,
        'independent_superiority_established': False, 'test_predictions': 0, 'clinical_validation': False, 'models_promoted': 0})
    return 0


if __name__ == '__main__': raise SystemExit(main())
