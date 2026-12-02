"""Protected-history tabular development. No registry writes or test rescoring.

Patient keys and identical predictors define conservative technical components.
Every identifiable saved historical test row and its whole component are held
out from new fitting. Model selection, calibration and thresholds use grouped
training-only out-of-fold predictions. Existing validation is scored after the
candidate is frozen; it remains reused development evidence, not an external test.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys
import time

import joblib
import numpy as np
import pandas as pd
from sklearn.base import clone
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import balanced_accuracy_score, f1_score, roc_auc_score
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.svm import SVC
from threadpoolctl import threadpool_limits

from ml_training import tabular
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, bootstrap_ci, sha256_file
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / 'backend'))
from app.services.evaluation_metrics import evaluate_classification
from app.services.tabular_inference import score_frame

SEED = 20261118


def predictor_components(features: pd.DataFrame, source_groups: pd.Series) -> tuple[np.ndarray, list[str]]:
    """Group people and identical predictor vectors without consulting labels."""
    if len(features) != len(source_groups) or source_groups.isna().any():
        raise ValueError('MATCHED_NONMISSING_SOURCE_GROUPS_REQUIRED')
    parent = {}
    def find(key):
        parent.setdefault(key, key)
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key
    header = json.dumps(list(features.columns), separators=(',', ':'))
    keys = []
    # Typed values and a stable missing marker distinguish source strings from numbers.
    for values, group in zip(features.itertuples(index=False, name=None), source_groups.astype(str)):
        normalized = [None if pd.isna(value) else ['text', value] if isinstance(value, str) else ['number', float(value)] for value in values]
        key = hashlib.sha256((header + json.dumps(normalized, separators=(',', ':'), allow_nan=False)).encode()).hexdigest()
        keys.append(key)
        a, b = find('source:' + group), find('predictors:' + key)
        if a != b:
            parent[max(a, b)] = min(a, b)
    components = np.array([hashlib.sha256(find('source:' + str(group)).encode()).hexdigest() for group in source_groups])
    return components, keys


def development_partition(original: np.ndarray, components: np.ndarray, historical_test_rows: set[int]) -> np.ndarray:
    if len(original) != len(components) or not set(original).issubset({'train', 'val', 'test'}):
        raise ValueError('COMPLETE_MATCHED_ORIGINAL_PARTITIONS_REQUIRED')
    protected = {components[index] for index in historical_test_rows | set(np.flatnonzero(original == 'test'))}
    val_components = set(components[original == 'val']) - protected
    result = np.full(len(original), 'excluded_development', dtype=object)
    for index, (part, group) in enumerate(zip(original, components)):
        if group in protected:
            result[index] = 'protected_historical_test'
        elif part == 'val':
            result[index] = 'val'
        elif part == 'train' and group not in val_components:
            result[index] = 'train'
    assert all(result[index] == 'protected_historical_test' for index in historical_test_rows)
    assert not (set(components[result == 'train']) & set(components[result == 'val']))
    return result


def recorded_partitions(features, labels, groups, spec, model, root: Path) -> tuple[np.ndarray, set[int], list[dict]]:
    variants = []
    for name, source_groups in [('original_patient_keys', groups),
                                 ('legacy_feature_and_label_groups', tabular.merge_duplicate_records(features, labels, groups))]:
        parts = tabular.split(labels, source_groups)
        indices = np.flatnonzero(parts == 'test')
        variants.append((name, source_groups, parts, indices))
    registered = (root / model['artifact_bundle']['held_out_predictions_path']).resolve()
    candidates = sorted((root / 'artifacts/training').glob(spec['model_id'] + '-*/predictions_test.csv'))
    if registered not in {path.resolve() for path in candidates}:
        raise ValueError('REGISTERED_TEST_ARTIFACT_NOT_IN_DISCOVERED_HISTORY')
    protected, history, current_parts = set(), [], None
    for path in candidates:
        config_path = path.parent / 'config.json'
        config = json.loads(config_path.read_text())
        if config['model_id'] != spec['model_id'] or config['config']['seed'] != tabular.SEED:
            raise ValueError('HISTORICAL_SOURCE_CONFIG_MISMATCH')
        with path.open(newline='', encoding='utf-8') as handle:
            recorded = list(csv.DictReader(handle))
        matches = [(name, parts, indices) for name, source_groups, parts, indices in variants
                   if list(source_groups.iloc[indices].astype(str)) == [row['group'] for row in recorded]
                   and labels.iloc[indices].tolist() == [int(row['label']) for row in recorded]]
        if not matches or any(not np.array_equal(matches[0][1], item[1]) for item in matches[1:]):
            raise ValueError('HISTORICAL_TEST_MEMBERSHIP_UNRESOLVED: ' + str(path))
        protected.update(matches[0][2].tolist())
        history.append({'predictions_path': str(path), 'sha256': sha256_file(path), 'config_sha256': sha256_file(config_path),
                        'matched_protocols': [item[0] for item in matches], 'recorded_test_rows': len(recorded)})
        if path.resolve() == registered:
            current_parts = matches[0][1]
    if current_parts is None:
        raise ValueError('CURRENT_FROZEN_PARTITION_UNRESOLVED')
    return current_parts, protected, history


def candidate_models(training: pd.DataFrame) -> dict:
    models = {f'logistic_C{c}': LogisticRegression(C=c, max_iter=3000, random_state=SEED) for c in (0.1, 1.0, 10.0)}
    models.update({f'histogram_leaves{leaves}': HistGradientBoostingClassifier(max_leaf_nodes=leaves,
        learning_rate=0.05, max_iter=150, l2_regularization=0.1, early_stopping=False, random_state=SEED) for leaves in (7, 15)})
    models.update({f'extra_trees_{weight or "unweighted"}': ExtraTreesClassifier(n_estimators=128,
        min_samples_leaf=2, max_features='sqrt', class_weight=weight, n_jobs=1, random_state=SEED) for weight in (None, 'balanced')})
    if len(training) <= 5000:
        models.update({f'rbf_svm_C{c}': SVC(C=c, kernel='rbf', gamma='scale', cache_size=128) for c in (0.1, 1.0, 10.0)})
    return {name: Pipeline([('prepare', tabular.preprocessor(training)), ('model', estimator)]) for name, estimator in models.items()}


def raw_score(pipeline, frame) -> tuple[np.ndarray, str]:
    if hasattr(pipeline, 'predict_proba'):
        return tabular._logit(pipeline.predict_proba(frame)[:, 1]), 'probability_logit'
    scores = np.asarray(pipeline.decision_function(frame), dtype=float)
    if scores.ndim != 1 or not np.isfinite(scores).all():
        raise ValueError('FINITE_BINARY_DECISION_SCORE_REQUIRED')
    return scores, 'decision_function'


def select_training_only(features, labels, groups, *, event=lambda **_: None):
    if set(labels) != {0, 1} or len(np.unique(groups)) < 6:
        raise ValueError('BOTH_CLASSES_AND_SIX_TRAINING_COMPONENTS_REQUIRED')
    folds = list(StratifiedGroupKFold(n_splits=3, shuffle=True, random_state=SEED).split(features, labels, groups))
    if any(len(set(labels.iloc[part])) != 2 for fold in folds for part in fold):
        raise ValueError('GROUPED_TRAINING_CV_CLASS_COVERAGE_UNAVAILABLE')
    comparisons, best = [], None
    for name, template in candidate_models(features).items():
        oof = np.full(len(labels), np.nan)
        method = None
        for fold_id, (training, held_out) in enumerate(folds):
            assert not set(groups[training]) & set(groups[held_out])
            pipeline = clone(template).fit(features.iloc[training], labels.iloc[training])
            scores, method = raw_score(pipeline, features.iloc[held_out])
            oof[held_out] = scores
            event(event='cv_fold_complete', candidate=name, fold=fold_id, training_rows=len(training), held_out_rows=len(held_out))
        if not np.isfinite(oof).all():
            raise ValueError('EVERY_TRAINING_ROW_REQUIRES_OUT_OF_FOLD_SCORE')
        predicted = (oof >= 0).astype(int)
        rank = (float(f1_score(labels, predicted, average='macro', zero_division=0)),
                float(balanced_accuracy_score(labels, predicted)), float(roc_auc_score(labels, oof)))
        result = {'candidate': name, 'oof_macro_f1': rank[0], 'oof_balanced_accuracy': rank[1], 'oof_auroc': rank[2]}
        comparisons.append(result)
        event(event='cv_candidate_complete', **result)
        if best is None or rank > best[0]:
            best = (rank, name, template, oof.copy(), method)
    _, name, template, oof, method = best
    calibrator = LogisticRegression(C=1.0, max_iter=2000, random_state=SEED).fit(oof.reshape(-1, 1), labels)
    probabilities = calibrator.predict_proba(oof.reshape(-1, 1))[:, 1]
    thresholds = []
    for threshold in np.linspace(0.05, 0.95, 19):
        pred = (probabilities >= threshold).astype(int)
        rank = (float(f1_score(labels, pred, average='macro', zero_division=0)),
                float(balanced_accuracy_score(labels, pred)), -abs(float(threshold) - 0.5))
        thresholds.append((rank, float(threshold)))
    threshold = max(thresholds)[1]
    pipeline = clone(template).fit(features, labels)
    fold_ids = np.empty(len(features), dtype=int)
    for index, (_, held_out) in enumerate(folds): fold_ids[held_out] = index
    return {'pipeline': pipeline, 'platt': calibrator, 'threshold': threshold, 'raw_score_method': method,
            'features': list(features.columns), 'selected': name}, {
        'candidate_comparisons': comparisons, 'selected': name, 'calibration_fitted_on': 'GROUPED_TRAINING_OOF_SCORES',
        'operating_threshold_fitted_on': 'SAME_TRAINING_OOF_SCORES', 'threshold_grid': np.linspace(0.05, 0.95, 19).tolist(),
        'fold_ids': fold_ids.tolist(), 'validation_or_test_used_for_selection': False,
        'selection_uncertainty': 'Training OOF selection/calibration scores are not unbiased final performance estimates.'}


def diagnostics(labels, scores, groups, threshold, *, rounds=200):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(['y_true', 'y_score', 'group_id'])
    writer.writerows(zip(labels, scores, groups))
    result = evaluate_classification(stream.getvalue().encode(), threshold=threshold, rounds=rounds, seed=SEED)
    predicted = (scores >= threshold).astype(int)
    result['metrics']['macro_f1'] = float(f1_score(labels, predicted, labels=[0, 1], average='macro', zero_division=0))
    if len(np.unique(groups)) < 20:
        result['confidence_intervals_95'] = {'status': 'NOT_COMPUTED_TOO_FEW_COMPONENTS', 'minimum_components': 20}
    if len(np.unique(groups)) >= 20 and 'status' not in result['confidence_intervals_95']:
        result['confidence_intervals_95']['macro_f1'] = bootstrap_ci(
            lambda index: float(f1_score(labels[index], predicted[index], labels=[0, 1], average='macro', zero_division=0)),
            len(labels), groups, rounds=rounds, seed=SEED, unit='source-person/predictor-copy component')
    for name, interval in list(result['confidence_intervals_95'].items()):
        if isinstance(interval, dict) and interval.get('status') == 'COMPUTED' and interval.get('low') == interval.get('high'):
            result['confidence_intervals_95'][name] = {'status': 'NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL'}
    result['scope'] = 'REUSED_DEVELOPMENT_VALIDATION_NOT_INDEPENDENT_EXTERNAL_EVIDENCE'
    return result


def run(name: str, output: Path, *, threads=2, rounds=200, prepare_only=False):
    if output.exists(): raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    if not 1 <= threads <= 4 or not 100 <= rounds <= 1000: raise ValueError('BOUNDED_THREADS_AND_BOOTSTRAP_REQUIRED')
    spec = tabular.COHORTS[name]
    rights = enforce_training_license({'dataset_id': spec['dataset_id']})
    require_training_authorization(spec['model_id'], spec['dataset_id'])
    registry_path = ROOT / 'model_registry/models.json'
    registry_sha = sha256_file(registry_path)
    task_registry_sha = sha256_file(ROOT / 'dataset_registry/tasks.json')
    model = next(item for item in json.loads(registry_path.read_text())['models'] if item['model_id'] == spec['model_id'])
    bundle = model['artifact_bundle']
    checkpoint_path = ROOT / bundle['checkpoint_path']
    if sha256_file(checkpoint_path) != bundle['checkpoint_sha256']: raise ValueError('SOURCE_CHECKPOINT_HASH_MISMATCH')
    archive = next(tabular.UCI.glob(f'uci-{spec["uci"]}-*.zip'))
    download_receipt_path = archive.with_name(archive.name + '.receipt.json')
    download_receipt = json.loads(download_receipt_path.read_text())
    if sha256_file(archive) != download_receipt['sha256']: raise ValueError('SOURCE_ARCHIVE_HASH_MISMATCH')
    features, labels, source_groups, target = spec['load']()
    source_groups = source_groups.astype(str)
    version = hashlib.sha256(pd.util.hash_pandas_object(pd.concat([features, labels], axis=1), index=False).values.tobytes()).hexdigest()
    if version != bundle['dataset_version']: raise ValueError('REGISTERED_SOURCE_DATASET_VERSION_MISMATCH')
    original, exposed, history = recorded_partitions(features, labels, source_groups, spec, model, ROOT)
    components, predictor_keys = predictor_components(features, source_groups)
    parts = development_partition(original, components, exposed)
    counts = dict(Counter(parts))
    output.mkdir(parents=True, exist_ok=False)
    started = time.monotonic()
    def event(**values):
        values = {'cohort': name, 'seconds': round(time.monotonic() - started, 2), **values}
        print(json.dumps(values), flush=True)
        with (output / 'events.jsonl').open('a', encoding='utf-8') as handle: handle.write(json.dumps(values) + '\n')
    by_predictor = defaultdict(list)
    for index, key in enumerate(predictor_keys): by_predictor[key].append(index)
    conflicts = [{'predictor_sha256': key, 'row_indices': indices} for key, indices in by_predictor.items() if len(set(labels.iloc[indices])) > 1]
    with (output / 'partition-manifest.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle); writer.writerow(['source_row_index', 'source_group_id', 'component_sha256', 'original_partition', 'development_partition'])
        writer.writerows(zip(range(len(features)), source_groups, components, original, parts))
    protocol = {'cohort': name, 'source_model_id': spec['model_id'], 'dataset_id': spec['dataset_id'], 'dataset_version': version,
        'archive_path': str(archive), 'archive_sha256': download_receipt['sha256'], 'download_receipt_sha256': sha256_file(download_receipt_path),
        'original_checkpoint_sha256': bundle['checkpoint_sha256'], 'source_registry_sha256': registry_sha,
        'source_task_registry_sha256': task_registry_sha, 'rights': rights, 'source_rows': len(features),
        'partition_counts': counts, 'historical_test_records': history, 'historical_test_rows_union': len(exposed),
        'partition_manifest_sha256': sha256_file(output / 'partition-manifest.csv'),
        'identical_predictor_label_conflicts': conflicts, 'patient_identity_independently_established': False,
        'selection': 'GROUPED_TRAINING_OOF_MACRO_F1_THEN_BALANCED_ACCURACY_THEN_AUROC',
        'device': 'cpu', 'threads': threads, 'bootstrap_rounds': rounds,
        'rbf_svm_row_limit': 5000, 'memory_limit_estimated_preprocessing_mib': 512,
        'code_sha256': sha256_file(Path(__file__)), 'test_predictions_computed': 0, 'registry_promotion': False}
    (output / 'protocol.json').write_text(json.dumps(protocol, indent=2) + '\n', encoding='utf-8')
    event(event='partition_prepared', **counts)
    if prepare_only:
        return {'status': 'PREPARED_NOT_TRAINED', 'cohort': name, 'partition_counts': counts}
    training = np.flatnonzero(parts == 'train'); validation = np.flatnonzero(parts == 'val')
    if len(validation) == 0 or set(labels.iloc[training]) != {0, 1} or set(labels.iloc[validation]) != {0, 1}:
        result = {'status': 'BLOCKED_DEVELOPMENT_CLASS_COVERAGE', 'partition_counts': counts, 'test_evaluated': False}
        (output / 'development.json').write_text(json.dumps(result, indent=2) + '\n'); return result
    # Conservative upper bound for dense preprocessing, including missing indicators and temporary arrays.
    numeric = [column for column in features if pd.api.types.is_numeric_dtype(features[column])]
    upper_columns = 2 * len(numeric) + sum(features.iloc[training][column].nunique(dropna=True) + 2 for column in features if column not in numeric)
    memory_mib = len(training) * upper_columns * 8 * 3 / 1024**2
    if memory_mib > 512:
        result = {'status': 'PREPARED_NOT_EXECUTED_MEMORY_PROTOCOL', 'estimated_preprocessing_mib': memory_mib, 'test_evaluated': False}
        (output / 'development.json').write_text(json.dumps(result, indent=2) + '\n'); return result
    with threadpool_limits(limits=threads):
        try:
            checkpoint, selection = select_training_only(features.iloc[training], labels.iloc[training], components[training], event=event)
        except ValueError as exc:
            if str(exc) not in {'GROUPED_TRAINING_CV_CLASS_COVERAGE_UNAVAILABLE', 'BOTH_CLASSES_AND_SIX_TRAINING_COMPONENTS_REQUIRED'}:
                raise
            result = {'status': 'BLOCKED_GROUPED_TRAINING_CV_COVERAGE', 'reason': str(exc), 'cohort': name,
                      'partition_counts': counts, 'test_evaluated': False}
            (output / 'development.json').write_text(json.dumps(result, indent=2) + '\n'); return result
        checkpoint.update(kind='tabular_binary_classifier', target=target, development_only=True, dataset_version=version,
                          development_partition_sha256=protocol['partition_manifest_sha256'])
        path = output / 'candidate.joblib'; joblib.dump(checkpoint, path)
        restored = joblib.load(path)
        scores = score_frame(checkpoint, features.iloc[validation])
        reopened = score_frame(restored, features.iloc[validation])
        if not np.array_equal(scores, reopened): raise ValueError('PORTABLE_TABULAR_RELOAD_PARITY_FAILED')
        original_checkpoint = joblib.load(checkpoint_path)
        baseline_scores = score_frame(original_checkpoint, features.iloc[validation])
    truth = labels.iloc[validation].to_numpy(); groups = components[validation]
    candidate_report = diagnostics(truth, scores, groups, checkpoint['threshold'], rounds=rounds)
    baseline_report = diagnostics(truth, baseline_scores, groups, original_checkpoint['threshold'], rounds=rounds)
    (output / 'selection.json').write_text(json.dumps(selection, indent=2) + '\n', encoding='utf-8')
    with (output / 'predictions_validation.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.writer(handle); writer.writerow(['source_row_index', 'group_id', 'y_true', 'y_score', 'baseline_y_score'])
        writer.writerows(zip(validation, groups, truth, scores, baseline_scores))
    if (sha256_file(registry_path) != registry_sha or sha256_file(ROOT / 'dataset_registry/tasks.json') != task_registry_sha
            or sha256_file(checkpoint_path) != bundle['checkpoint_sha256']): raise ValueError('ORIGINAL_REGISTRY_OR_CHECKPOINT_CHANGED')
    result = {'status': 'EXPLORATORY_DEVELOPMENT_COMPLETE', 'cohort': name, 'source_model_id': spec['model_id'],
        'selected': checkpoint['selected'], 'candidate_checkpoint_sha256': sha256_file(path),
        'candidate_validation': candidate_report, 'baseline_validation_same_rows': baseline_report,
        'threshold': checkpoint['threshold'], 'calibration_fitted_on': selection['calibration_fitted_on'],
        'original_artifacts_preserved': True, 'test_predictions_computed': 0, 'source_rows': len(features),
        'partition_counts': counts, 'reload_probability_parity_exact': True, 'seconds': time.monotonic() - started,
        'clinical_validation': False, 'promotion': False,
        'limitations': ['Validation is a reduced development view after conservative historical-test/component protection, not a new independent final cohort.',
            'Previously recorded original-model test measurements and their leakage limitations are preserved.',
            'Identical predictor vectors are conservative technical copy groups, not proof of patient identity.',
            'Selection, calibration and operating threshold use training OOF data only; validation outcomes do not select them.',
            'Input applicability envelopes are not applied to discard difficult validation rows; these are full-view development scores.',
            'Independent annotations, population validity and applicable rights still gate model promotion.']}
    (output / 'development.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n', encoding='utf-8')
    event(event='development_complete', selected=checkpoint['selected'], validation_accuracy=candidate_report['metrics']['accuracy'])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only', required=True, action='store_true')
    parser.add_argument('--exploratory', required=True, action='store_true')
    choose = parser.add_mutually_exclusive_group(required=True)
    choose.add_argument('--cohort', choices=sorted(tabular.COHORTS)); choose.add_argument('--all', action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--threads', type=int, default=2); parser.add_argument('--bootstrap', type=int, default=200)
    parser.add_argument('--prepare-only', action='store_true')
    args = parser.parse_args()
    if args.output.exists(): parser.error('Use a fresh output directory')
    if args.all:
        args.output.mkdir(parents=True)
        results = []
        for name in sorted(tabular.COHORTS):
            results.append(run(name, args.output / name, threads=args.threads, rounds=args.bootstrap, prepare_only=args.prepare_only))
        (args.output / 'summary.json').write_text(json.dumps(results, indent=2) + '\n')
    else:
        run(args.cohort, args.output, threads=args.threads, rounds=args.bootstrap, prepare_only=args.prepare_only)


if __name__ == '__main__':
    main()
