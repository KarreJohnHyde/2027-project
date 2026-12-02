"""Isolated, rights-gated MIT-BIH research with protected test patients."""
from __future__ import annotations

if __name__ == '__main__':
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
from scipy.special import softmax
import torch
from torch import nn

from backend.app.services.resource_rights import gate_file
from ml_training import ecg, mitbih
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, set_seed, sha256_file
from ml_training.development_run import DevelopmentRun
from ml_training.mitbih_data import assign_roles, audit_sources, development_arrays, save_rows, verified_archive, verified_beats
from ml_training.volumetric_manifest import enforce_training_license, LicenseAuthorizationError

MODEL = 'ecg_mitbih_beat_classifier'
DATASET = 'mitbih-arrhythmia-1.0.0'
TASK = 'mitbih-aami-beats'
VALIDATION_RECORDS = [108, 114, 119, 215]  # Preserve the original development validation records.


def rights_evidence(source_hash):
    requirements = [{'resource_id': DATASET + ':' + kind, 'sha256': source_hash} for kind in ('dataset', 'annotations')]
    resources = gate_file(ROOT / 'rights_registry/resources.json', requirements, 'training', ROOT, required_types=('dataset', 'annotations'))
    try:
        canonical = enforce_training_license({'dataset_id': DATASET})
    except LicenseAuthorizationError as exc:
        canonical = {'authorized': False, 'reason': str(exc)}
    return {'canonical_dataset': canonical, 'dataset_and_annotation_resources': resources,
        'source_weights_reused': False, 'authorized': canonical['authorized'] and resources['allowed']}


def protected_originals(archive):
    paths = [ROOT / name for name in ('model_registry/models.json', 'dataset_registry/tasks.json', 'rights_registry/resources.json', 'dataset_registry/release_context.json')]
    paths += [archive, archive.with_name(archive.name + '.receipt.json')]
    registry = json.loads(paths[0].read_text(encoding='utf-8'))
    model = next((m for m in registry['models'] if m['model_id'] == MODEL), None)
    if model:
        bundle = model['artifact_bundle']
        paths += [ROOT / bundle[key] for key in ('checkpoint_path', 'evaluation_report_path', 'model_card_path')]
        if sha256_file(ROOT / bundle['checkpoint_path']) != bundle['checkpoint_sha256']: raise ValueError('ORIGINAL_MITBIH_CHECKPOINT_HASH_MISMATCH')
    return {str(path.resolve()): sha256_file(path) for path in paths}


def assert_preserved(originals):
    for path, digest in originals.items():
        if sha256_file(Path(path)) != digest: raise ValueError('PROTECTED_MITBIH_SOURCE_CHANGED')


def metrics_for(truth, probability, records):
    if probability.shape != (len(truth), 4) or not np.isfinite(probability).all() or not np.allclose(probability.sum(1), 1., atol=1e-6):
        raise ValueError('FINITE_NORMALIZED_FOUR_CLASS_PROBABILITIES_REQUIRED')
    guess = probability.argmax(1); result = mitbih.class_metrics(truth, guess)
    ppv = []
    for index, name in enumerate(mitbih.CLASSES):
        y = truth == index; p = guess == index
        tn, fp = int((~y & ~p).sum()), int((~y & p).sum())
        result['per_class'][name].update(specificity=tn / (tn + fp) if tn + fp else None,
            auroc=ecg._auroc(y, probability[:, index]), auprc=ecg._average_precision(y, probability[:, index]),
            brier=float(np.mean((probability[:, index] - y)**2)), ece=ecg.ece(y, probability[:, index]),
            source_patient_count=len({str(record) for record in np.asarray(records)[y]}))
        ppv.append(result['per_class'][name]['positive_predictive_value'])
    result['macro_precision'] = float(np.mean(ppv)) if all(v is not None for v in ppv) else None
    result['macro_auroc'] = float(np.mean([r['auroc'] for r in result['per_class'].values()]))
    result['multiclass_brier'] = float(np.mean(np.sum((probability - np.eye(4)[truth])**2, axis=1)))
    result['log_loss'] = float(-np.log(np.clip(probability[np.arange(len(truth)), truth], 1e-12, 1.)).mean())
    result['confidence_intervals_95'] = {'status': 'WITHHELD_REUSED_VALIDATION_EPOCH_CALIBRATION_SELECTION'}
    result['clinical_validation'] = result['target_98_percent_qualified'] = False
    return result


def class_weights(y, scheme):
    counts = np.bincount(y, minlength=4)
    if np.any(counts == 0): raise ValueError('ALL_FOUR_TRAINING_CLASSES_REQUIRED')
    if scheme == 'none': return np.ones(4, dtype=np.float32)
    values = len(y) / (4 * counts)
    if scheme == 'sqrt_frequency': values = np.sqrt(values)
    elif scheme != 'inverse_frequency': raise ValueError('DECLARED_CLASS_WEIGHTING_REQUIRED')
    return np.minimum(values, 50.).astype(np.float32)


def model_logits(model, windows, intervals, batch_size):
    model.eval(); outputs = []
    with torch.no_grad():
        for start in range(0, len(windows), batch_size):
            outputs.append(model(torch.from_numpy(windows[start:start+batch_size]), torch.from_numpy(intervals[start:start+batch_size])).numpy())
    result = np.concatenate(outputs)
    if not np.isfinite(result).all(): raise ValueError('FINITE_VALIDATION_LOGITS_REQUIRED')
    return result


def fit_development(args, run, selected, identity):
    windows, intervals, labels = development_arrays(args.archive, selected, args.rr_context)
    train = np.array([i for i, r in enumerate(selected) if r['split'] == 'train'])
    validation = np.array([i for i, r in enumerate(selected) if r['split'] == 'val'])
    model = mitbih.BeatNet(4).cpu()
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    weights = torch.from_numpy(class_weights(labels[train], args.class_weighting))
    objective = nn.CrossEntropyLoss(weight=weights)
    history, best_score, best_state, best_epoch, first_epoch = [], -1., None, None, 0
    if args.resume_from:
        state = torch.load(args.resume_from, map_location='cpu', weights_only=False)
        if state['identity'] != identity: raise ValueError('MATCHED_MITBIH_RESUME_IDENTITY_REQUIRED')
        model.load_state_dict(state['model']); optimizer.load_state_dict(state['optimizer'])
        history, best_score, best_state, best_epoch, first_epoch = state['history'], state['best_score'], state['best_state'], state['best_epoch'], state['epoch']
        if not 0 < first_epoch < args.epochs: raise ValueError('INCOMPLETE_MATCHED_MITBIH_RESUME_REQUIRED')
    for epoch in range(first_epoch, args.epochs):
        set_seed(args.seed + epoch)
        order = train[np.random.default_rng(args.seed + epoch).permutation(len(train))]
        model.train(); visits = 0; weighted_loss = 0.
        for start in range(0, len(order), args.batch_size):
            indices = order[start:start + args.batch_size]
            optimizer.zero_grad(set_to_none=True)
            loss = objective(model(torch.from_numpy(windows[indices]), torch.from_numpy(intervals[indices])), torch.from_numpy(labels[indices]))
            if not torch.isfinite(loss): raise ValueError('FINITE_MITBIH_TRAINING_LOSS_REQUIRED')
            loss.backward()
            if any(p.grad is not None and not torch.isfinite(p.grad).all() for p in model.parameters()): raise ValueError('FINITE_MITBIH_GRADIENTS_REQUIRED')
            optimizer.step(); visits += len(indices); weighted_loss += float(loss.detach()) * len(indices)
        logits = model_logits(model, windows[validation], intervals[validation], args.batch_size)
        metrics = metrics_for(labels[validation], softmax(logits, axis=1), [selected[i]['patient_id'] for i in validation])
        entry = {'epoch': epoch + 1, 'train_records': visits, 'batches': math.ceil(visits / args.batch_size),
            'train_batch_size_weighted_loss': weighted_loss / visits, 'validation_macro_f1': metrics['macro_f1']}
        if metrics['macro_f1'] > best_score:
            best_score, best_state, best_epoch = metrics['macro_f1'], copy.deepcopy(model.state_dict()), epoch + 1
        history.append(entry); run.log(**entry)
        with run.child('epoch-' + str(epoch + 1) + '.pt').open('xb') as handle:
            torch.save({'identity': identity, 'epoch': epoch + 1, 'model': model.state_dict(), 'optimizer': optimizer.state_dict(),
                'best_state': best_state, 'best_epoch': best_epoch, 'best_score': best_score, 'history': history}, handle)
        if args.stop_after_epoch and epoch + 1 >= args.stop_after_epoch and epoch + 1 < args.epochs:
            run.write_json('interrupted.json', {'status': 'CONTROLLED_EPOCH_INTERRUPTION', 'epoch': epoch + 1, 'models_promoted': 0})
            return None
    model.load_state_dict(best_state)
    logits = model_logits(model, windows[validation], intervals[validation], args.batch_size)
    temperatures = [.5, .75, 1., 1.5, 2., 3.] if args.calibrate_temperature else [1.]
    scored = [(float(-np.log(np.clip(softmax(logits / t, axis=1)[np.arange(len(validation)), labels[validation]], 1e-12, 1.)).mean()), t) for t in temperatures]
    temperature = min(scored, key=lambda item: (item[0], abs(item[1] - 1.)))[1]
    probability = softmax(logits / temperature, axis=1)
    return model, metrics_for(labels[validation], probability, [selected[i]['patient_id'] for i in validation]), history, best_epoch, temperature, labels[validation], probability, validation


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--archive', type=Path, default=mitbih.ARCHIVE)
    mode = parser.add_mutually_exclusive_group(); mode.add_argument('--prepare-only', action='store_true'); mode.add_argument('--audit-only', action='store_true')
    parser.add_argument('--source-audit', type=Path)
    parser.add_argument('--validation-records', type=int, nargs='+', default=VALIDATION_RECORDS)
    parser.add_argument('--model-id', default=MODEL + '_development')
    parser.add_argument('--rr-context', choices=('reference_next', 'past_rr'), default='reference_next')
    parser.add_argument('--class-weighting', choices=('none', 'inverse_frequency', 'sqrt_frequency'), default='inverse_frequency')
    parser.add_argument('--calibrate-temperature', action='store_true')
    parser.add_argument('--epochs', type=int, default=30); parser.add_argument('--batch-size', type=int, default=256)
    parser.add_argument('--lr', type=float, default=.001); parser.add_argument('--weight-decay', type=float, default=.0001)
    parser.add_argument('--seed', type=int, default=mitbih.SEED); parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--device', choices=('cpu',), default='cpu')
    parser.add_argument('--resume-from', type=Path); parser.add_argument('--stop-after-epoch', type=int, default=0)
    args = parser.parse_args(argv)
    if (args.epochs < 1 or args.batch_size < 2 or not 1 <= args.threads <= 8 or not math.isfinite(args.lr) or args.lr <= 0
            or not math.isfinite(args.weight_decay) or args.weight_decay < 0 or not 0 <= args.stop_after_epoch <= args.epochs):
        raise ValueError('VALID_FINITE_MITBIH_TRAINING_CONFIGURATION_REQUIRED')
    require_training_authorization(args.model_id, TASK)
    if args.audit_only:
        # Read-only review does not authorize fitting and still uses a fresh private output.
        target = args.output.resolve()
        if not target.is_relative_to((ROOT / 'artifacts').resolve()) or target.is_relative_to((ROOT / 'artifacts/training').resolve()): raise ValueError('ISOLATED_ARTIFACT_OUTPUT_REQUIRED')
        audit = audit_sources(args.archive, target)
        print(json.dumps({'source_records_verified': audit['record_count'], 'source_files_verified': audit['source_files_verified'], 'training_performed': False}))
        return 0
    if not args.source_audit: raise ValueError('COMPLETE_MITBIH_SOURCE_AUDIT_REQUIRED')
    # Rights are checked before source signal decoding or model allocation.
    archive_identity, _ = verified_archive(args.archive)
    rights = rights_evidence(archive_identity['archive_sha256'])
    if not rights['authorized'] and not args.prepare_only: raise PermissionError('MITBIH_CANONICAL_DATASET_AND_ANNOTATION_TRAINING_RIGHTS_REQUIRED')
    audit_hash = sha256_file(args.source_audit)
    rows, audit = verified_beats(args.archive, args.source_audit)
    view, excluded, parts = assign_roles(rows, args.validation_records)
    selected = [row for row in view if row['split'] in {'train', 'val'}]
    originals = protected_originals(args.archive)
    originals[str(args.source_audit.resolve())] = audit_hash
    originals[str(Path(audit['source_beat_manifest']).resolve())] = audit['source_beat_manifest_sha256']
    assert_preserved(originals)
    run = DevelopmentRun(args.model_id, TASK, vars(args), args.output)
    manifest = run.child('split-manifest.csv'); save_rows(manifest, view)
    save_rows(run.child('selected-development-manifest.csv'), selected)
    if excluded: save_rows(run.child('excluded-shared-patient-beats.csv'), excluded)
    snapshot = {'originals': originals, 'rights': rights, 'source_archive': archive_identity,
        'source_audit_sha256': sha256_file(args.source_audit), 'source_code_sha256': sha256_file(Path(__file__)),
        'data_code_sha256': sha256_file(ROOT / 'ml_training/mitbih_data.py'), 'reader_sha256': sha256_file(ROOT / 'ml_training/mitbih.py'),
        'source_beat_manifest_sha256': audit['source_beat_manifest_sha256'], 'split_manifest_sha256': sha256_file(manifest),
        'records': parts, 'split_counts': dict(Counter(row['split'] for row in view)),
        'class_counts': {split: dict(Counter(row['label'] for row in view if row['split'] == split)) for split in parts},
        'excluded_shared_patient_record': 201, 'excluded_development_beats': len(excluded),
        'initialization': 'RANDOM_FROM_SCRATCH_PREVIOUSLY_EXPOSED_WEIGHTS_NOT_REUSED',
        'reference_context': args.rr_context, 'waveform_lookahead_samples': mitbih.AFTER,
        'independent_external_annotations': False, 'clinical_validation': False}
    run.write_json('source-snapshot.json', snapshot)
    if args.prepare_only:
        assert_preserved(originals)
        run.write_json('preparation.json', {'status': 'PREPARED_NOT_TRAINED', 'fit_blockers': [] if rights['authorized'] else ['MITBIH_CANONICAL_DATASET_AND_ANNOTATION_TRAINING_RIGHTS_REQUIRED'],
            'signals_decoded_for_fitting': 0, 'medical_models_constructed': 0, 'models_promoted': 0})
        return 0
    torch.set_num_threads(args.threads); set_seed(args.seed)
    identity = {'source_snapshot': snapshot, 'planned_epochs': args.epochs, 'seed': args.seed, 'batch_size': args.batch_size,
        'lr': args.lr, 'weight_decay': args.weight_decay, 'class_weighting': args.class_weighting, 'rr_context': args.rr_context,
        'calibrate_temperature': args.calibrate_temperature, 'device': 'cpu', 'threads': args.threads}
    trained = fit_development(args, run, selected, identity)
    assert_preserved(originals)
    if trained is None: return 0
    model, metrics, history, epoch, temperature, truth, probability, validation = trained
    checkpoint, checkpoint_hash = run.save_checkpoint({'kind': 'ecg_beat_classifier', 'arch': 'BeatNet', 'state_dict': model.state_dict(),
        'classes': mitbih.CLASSES, 'window': [mitbih.BEFORE, mitbih.AFTER], 'sampling_rate_hz': 360., 'lead': 'MLII',
        'rr_features': ['previous_rr_s', 'next_rr_s' if args.rr_context == 'reference_next' else 'prior_local_mean_rr_s', 'previous_rr_over_local_mean'],
        'rr_context': args.rr_context, 'temperature': temperature, 'source_archive_sha256': archive_identity['archive_sha256'],
        'split_manifest_sha256': sha256_file(manifest), 'dataset_license': mitbih.LICENCE, 'best_epoch': epoch})
    report = run.write_json('report.json', {**snapshot, 'model_id': args.model_id, 'checkpoint_sha256': checkpoint_hash,
        'validation': metrics, 'history': history, 'best_epoch': epoch, 'test_model_predictions': 0, 'models_promoted': 0})
    preprocessing = run.write_json('preprocessing.json', {'version': 'mitbih-native-256-median-spread-reference-rr-' + args.rr_context + '-v1',
        'lead': 'MLII', 'sampling_rate_hz': 360, 'before': 90, 'after': 166, 'per_window_normalization': 'median / (95th minus 5th percentile + 1e-6)',
        'rr_context': args.rr_context, 'reference_beat_positions_required': True, 'streaming_causal_system': False})
    labels = run.write_json('labels.json', {'classes': mitbih.CLASSES, 'source': 'MIT-BIH reference annotations; independently adjudicated external cohort absent'})
    thresholds = run.write_json('thresholds.json', {'rule': 'argmax', 'abstention': None})
    calibration = run.write_json('calibration.json', {'temperature': temperature, 'selected_on': 'reused validation' if args.calibrate_temperature else 'fixed identity', 'independent_assessment': False})
    card = run.write_text('model-card.md', f'# MIT-BIH development candidate\n\nValidation accuracy {metrics["accuracy"]:.6f}; macro F1 {metrics["macro_f1"]:.6f}.\n\n'
        'MIT-BIH Arrhythmia Database 1.0.0; Open Data Commons Attribution License v1.0. Moody GB, Mark RG. IEEE Eng Med Biol Mag 20(3), 45-50 (2001). https://physionet.org/content/mitdb/1.0.0/\n\n'
        'Reference R peaks are supplied; beat detector errors are outside this endpoint. Waveform windows require 166 samples after the reference peak. No streaming-causal or end-to-end arrhythmia claim.\n\n'
        'Record 201 is excluded to protect the shared 201/202 person; all original test beat membership is retained. Fresh weights only. Reused validation is not independent evidence. No clinical qualification or promotion.\n')
    with run.child('predictions-validation.csv').open('x', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle); writer.writerow(['record', 'patient_id', 'sample', 'y_true', 'y_pred', *['p_' + c for c in mitbih.CLASSES]])
        for index, y, p in zip(validation, truth, probability):
            row = selected[index]; writer.writerow([row['record'], row['patient_id'], row['sample'], mitbih.CLASSES[y], mitbih.CLASSES[p.argmax()], *p.tolist()])
    assert_preserved(originals)
    run.candidate({'weights': checkpoint, 'preprocessing': preprocessing, 'labels': labels, 'thresholds': thresholds,
        'calibration': calibration, 'evaluation': report, 'split_manifest': manifest, 'model_card': card})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
