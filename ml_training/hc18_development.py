"""Isolated HC18 validation development; no model publication or test inference.

Reference outlines, filled masks, archive receipts and source identity are
verified before inference. Native-shape masks retain all validation cases.
Threshold/projection selection reuses development validation and is not final
independent evidence. Registered weights and previously measured tests stay fixed.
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
import zipfile

import numpy as np
from PIL import Image
import torch

from ml_training import hc18_measure
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, bootstrap_ci, read_samples, sha256_file
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / 'backend'))
from app.services import model_inference
from app.services.evaluation_metrics import _surface_distances

MODEL_ID = 'ultrasound_fetal_head_segmenter'
DATA_BASE = Path('C:/MedTwin_Datasets/HC18')
THRESHOLDS = (0.3, 0.4, 0.5, 0.6, 0.7)
METHODS = ('raw', 'ellipse')


def image_array(path):
    with Image.open(path) as image:
        return np.array(image.convert('L'))


def audit_sources(rows: list[dict], base: Path, output: Path) -> dict:
    """Read every source for integrity only; no predictor or test metric enters this audit."""
    archive, table = base / 'training_set.zip', base / 'training_set_pixel_size_and_HC.csv'
    receipts = {}
    for path in [archive, table]:
        receipt_path = path.with_name(path.name + '.receipt.json')
        receipt = json.loads(receipt_path.read_text())
        if sha256_file(path) != receipt['sha256']:
            raise ValueError('PUBLISHER_SOURCE_RECEIPT_MISMATCH')
        receipts[path.name] = {'sha256': receipt['sha256'], 'receipt_sha256': sha256_file(receipt_path)}
    with table.open(newline='', encoding='utf-8-sig') as handle:
        reference_rows = list(csv.DictReader(handle))
    reference = {row['filename']: row for row in reference_rows}
    if (len(reference) != len(reference_rows) or len(reference) != len(rows)
            or {Path(row['path']).name for row in rows} != set(reference)
            or len({row['entry'] for row in rows}) != len(rows)):
        raise ValueError('ONE_TO_ONE_REFERENCE_TABLE_REQUIRED')
    groups, pixels, records = defaultdict(set), defaultdict(list), []
    with zipfile.ZipFile(archive) as handle:
        for row in rows:
            image_path, mask_path = Path(row['path']), Path(row['mask_file'])
            outline_path = image_path.with_name(image_path.stem + '_Annotation.png')
            if not image_path.resolve().is_relative_to(base.resolve()) or not mask_path.resolve().is_relative_to(base.resolve()):
                raise ValueError('HC18_SOURCE_ROOT_REQUIRED')
            filename = image_path.name
            info = reference[filename]
            if (float(row['pixel_size_mm']) != float(info['pixel size(mm)'])
                    or float(row['head_circumference_mm']) != float(info['head circumference (mm)'])):
                raise ValueError('MANIFEST_REFERENCE_TABLE_MISMATCH')
            if not all(math.isfinite(float(row[key])) and float(row[key]) > 0 for key in ['pixel_size_mm', 'head_circumference_mm']):
                raise ValueError('POSITIVE_FINITE_PHYSICAL_MEASUREMENT_REFERENCE_REQUIRED')
            if not row['group_id'] or row['split'] not in {'train', 'val', 'test'}:
                raise ValueError('COMPLETE_SOURCE_GROUP_AND_SPLIT_REQUIRED')
            groups[row['group_id']].add(row['split'])
            image, outline, filled = map(image_array, [image_path, outline_path, mask_path])
            if image.shape != outline.shape or image.shape != filled.shape or image.ndim != 2:
                raise ValueError('MATCHED_NATIVE_IMAGE_AND_REFERENCE_GEOMETRY_REQUIRED')
            if not np.isin(np.unique(filled), [0, 255]).all() or not (filled > 0).any():
                raise ValueError('NONEMPTY_BINARY_FILLED_REFERENCE_REQUIRED')
            hashes = {key: sha256_file(path) for key, path in [('image', image_path), ('outline', outline_path), ('filled_mask', mask_path)]}
            for key, path in [('image', image_path), ('outline', outline_path)]:
                archived = handle.read('training_set/' + path.name)
                if hashlib.sha256(archived).hexdigest() != hashes[key]:
                    raise ValueError('EXTRACTED_SOURCE_DIFFERS_FROM_PUBLISHER_ARCHIVE')
            ys, xs = np.nonzero(outline > 127)
            valid = (xs > 0) & (ys > 0) & (xs < image.shape[1] - 1) & (ys < image.shape[0] - 1)
            ellipse = hc18_measure.fit_ellipse(np.stack([xs[valid], ys[valid]], axis=1))
            reconstructed = hc18_measure.filled_mask(image.shape, ellipse)
            if not np.array_equal(reconstructed, filled > 0):
                raise ValueError('DERIVED_FILLED_ELLIPSE_REFERENCE_MISMATCH')
            key = hashlib.sha256(str(image.shape).encode() + image.tobytes()).hexdigest()
            pixels[key].append({'entry': row['entry'], 'split': row['split'], 'group_id': row['group_id']})
            records.append({'entry': row['entry'], 'split': row['split'], 'group_id': row['group_id'],
                'image_path': str(image_path), 'outline_path': str(outline_path), 'filled_mask_path': str(mask_path),
                'sha256': hashes, 'native_shape': list(image.shape), 'derived_reference_exact': True})
    if any(len(parts) != 1 for parts in groups.values()):
        raise ValueError('CROSS_SPLIT_RECORDED_GROUP_LEAKAGE')
    cross_split = [members for members in pixels.values() if len({row['split'] for row in members}) > 1]
    if cross_split:
        raise ValueError('CROSS_SPLIT_NATIVE_GRAY_PIXEL_COPIES_REQUIRE_REVIEW')
    result = {'scope': 'FULL_SOURCE_INTEGRITY_NOT_TEST_INFERENCE_OR_CLINICAL_ANNOTATION_REVIEW',
              'source_receipts': receipts, 'images': len(rows), 'source_files_checked': 3 * len(rows),
              'split_counts': dict(Counter(row['split'] for row in rows)), 'recorded_groups': len(groups),
              'gray_pixel_copy_sets': sum(len(members) > 1 for members in pixels.values()),
              'cross_split_gray_pixel_copy_sets': 0, 'derived_references_exact': True,
              'patient_identity_independently_established': False, 'records': records}
    output.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return result


def ellipse_projection(mask: np.ndarray) -> tuple[np.ndarray, str]:
    points = hc18_measure.boundary_points(mask)
    if len(points) < 12:
        return mask.copy(), 'FALLBACK_TOO_FEW_NONBORDER_BOUNDARY_POINTS'
    try:
        ellipse = hc18_measure.fit_ellipse(points)
        if not np.isfinite(ellipse['centre']).all() or not np.isfinite(ellipse['semi_axes_px']).all():
            raise ValueError('NONFINITE_ELLIPSE')
        projected = hc18_measure.filled_mask(mask.shape, ellipse)
        if not projected.any() or projected.all():
            raise ValueError('DEGENERATE_PROJECTED_AREA')
        return projected, 'PROJECTED'
    except (ValueError, np.linalg.LinAlgError, FloatingPointError):
        return mask.copy(), 'FALLBACK_ELLIPSE_FIT_FAILED'


def apply_candidate(logits: np.ndarray, source_size: tuple[int, int], threshold: float, method: str):
    if (logits.ndim != 3 or logits.shape[0] != 2 or not np.isfinite(logits).all()
            or method not in METHODS or not math.isfinite(threshold) or not 0.05 <= threshold <= 0.95
            or len(source_size) != 2 or min(source_size) < 2):
        raise ValueError('FINITE_BINARY_SEGMENTATION_LOGITS_AND_BOUNDED_CONFIGURATION_REQUIRED')
    # Margin comparison preserves class-0 argmax ties at the original 0.5 boundary.
    margin = math.log(threshold / (1 - threshold))
    model_mask = logits[1].astype(np.float64) - logits[0].astype(np.float64) > margin
    native = model_inference.mask_to_source(model_mask.astype(np.uint8), source_size).astype(bool)
    if method == 'raw': return native, 'RAW_MASK'
    return ellipse_projection(native)


def overlap(reference: np.ndarray, prediction: np.ndarray) -> dict:
    if (reference.shape != prediction.shape or reference.ndim != 2
            or reference.dtype != bool or prediction.dtype != bool):
        raise ValueError('MATCHED_NATIVE_MASK_GEOMETRY_REQUIRED')
    tp, fp, fn, tn = [int(value) for value in [(reference & prediction).sum(), (~reference & prediction).sum(),
                                              (reference & ~prediction).sum(), (~reference & ~prediction).sum()]]
    ratio = lambda numerator, denominator: numerator / denominator if denominator else None
    return {'dice': 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else 1.0,
            'iou': tp / (tp + fp + fn) if tp + fp + fn else 1.0,
            'precision': ratio(tp, tp + fp), 'recall_sensitivity': ratio(tp, tp + fn),
            'specificity': ratio(tn, tn + fp), 'pixel_accuracy': (tp + tn) / reference.size,
            'tp': tp, 'fp': fp, 'fn': fn, 'tn': tn, 'empty_prediction': not prediction.any()}


def probability_diagnostics(logits: np.ndarray, reference: np.ndarray) -> dict:
    probability = torch.softmax(torch.from_numpy(logits).float(), dim=0).numpy()[1]
    target = np.asarray(Image.fromarray(reference.astype(np.uint8)).resize(
        (logits.shape[2], logits.shape[1]), Image.Resampling.NEAREST), dtype=bool)
    ece = 0.0
    for index in range(15):
        chosen = (probability >= index / 15) & ((probability < (index + 1) / 15) if index < 14 else (probability <= 1))
        if chosen.any(): ece += chosen.mean() * abs(float(probability[chosen].mean()) - float(target[chosen].mean()))
    clipped = np.clip(probability.astype(np.float64), 1e-10, 1 - 1e-10)
    return {'brier_score': float(np.mean((probability - target) ** 2)), 'ece_15_equal_width_bins': float(ece),
            'binary_cross_entropy': float(-np.mean(target * np.log(clipped) + (~target) * np.log(1 - clipped)))}


def measurement(mask: np.ndarray, pixel_size_mm: float, reference_mm: float) -> dict:
    if not all(math.isfinite(value) and value > 0 for value in [pixel_size_mm, reference_mm]):
        raise ValueError('POSITIVE_FINITE_PHYSICAL_MEASUREMENT_REFERENCE_REQUIRED')
    points = hc18_measure.boundary_points(mask)
    try:
        if len(points) < 12: raise ValueError('TOO_FEW_NONBORDER_POINTS')
        ellipse = hc18_measure.fit_ellipse(points)
        measured = float(hc18_measure.circumference_mm(ellipse, pixel_size_mm))
        if not math.isfinite(measured) or measured <= 0: raise ValueError('INVALID_MEASUREMENT')
        return {'status': 'MEASURED', 'measured_mm': measured, 'reference_mm': reference_mm, 'error_mm': measured - reference_mm}
    except (ValueError, np.linalg.LinAlgError, FloatingPointError):
        return {'status': 'FIT_FAILED', 'measured_mm': None, 'reference_mm': reference_mm, 'error_mm': None}


def describe(cases: list[dict], rounds: int) -> dict:
    if not cases: raise ValueError('NONEMPTY_FULL_COHORT_REQUIRED')
    groups = np.array([row['group_id'] for row in cases])
    metrics, intervals = {}, {}
    for key in ['dice', 'iou', 'precision', 'recall_sensitivity', 'specificity', 'pixel_accuracy', 'hd95_mm']:
        values = np.array([np.nan if row.get(key) is None else row[key] for row in cases])
        valid = np.isfinite(values)
        metrics[key] = {'mean_per_image': float(values[valid].mean()) if valid.any() else None,
                        'defined_images': int(valid.sum()), 'undefined_images': int((~valid).sum())}
        if not valid.all():
            intervals[key] = {'status': 'NOT_COMPUTED_UNDEFINED_CASE_VALUES'}
        elif len(set(groups)) < 20:
            intervals[key] = {'status': 'NOT_COMPUTED_TOO_FEW_RECORDED_GROUPS', 'minimum_groups': 20}
        else:
            interval = bootstrap_ci(lambda index: float(values[index].mean()), len(values), groups, rounds=rounds, seed=20261118,
                                    unit='recorded filename group')
            if interval.get('status') == 'COMPUTED' and interval['low'] == interval['high']:
                interval = {'status': 'NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL'}
            intervals[key] = interval
    errors = [row['measurement']['error_mm'] for row in cases if row['measurement']['error_mm'] is not None]
    aggregate = {key: sum(row[key] for row in cases) for key in ['tp', 'fp', 'fn', 'tn']}
    tp, fp, fn = [aggregate[key] for key in ['tp', 'fp', 'fn']]
    point_values = {key: metrics[key]['mean_per_image'] for key in ['dice', 'precision', 'recall_sensitivity']}
    return {'images': len(cases), 'recorded_groups': len(set(groups)), 'per_image_metrics': metrics,
            'foreground_point_objective': {'target': 0.98, 'comparison': '>', 'metrics': point_values,
                'status': 'BELOW_POINT_TARGET' if any(value is not None and value <= 0.98 for value in point_values.values())
                    else 'INSUFFICIENT_COVERAGE' if any(metrics[key]['undefined_images'] for key in point_values)
                    else 'POINT_EXCEEDS_REQUIRES_INDEPENDENT_EVALUATION',
                'independently_verified_above_target': False},
            'pooled_pixel_counts': aggregate, 'pooled_foreground_precision': tp / (tp + fp) if tp + fp else None,
            'pooled_foreground_recall': tp / (tp + fn) if tp + fn else None,
            'confidence_intervals_95': intervals,
            'measurement': {'measured': len(errors), 'fit_failures': len(cases) - len(errors),
                'mean_absolute_error_mm_on_measured': float(np.abs(errors).mean()) if errors else None,
                'bias_mm_on_measured': float(np.mean(errors)) if errors else None,
                'within_2mm_all_images': sum(abs(value) <= 2 for value in errors) / len(cases),
                'within_3mm_all_images': sum(abs(value) <= 3 for value in errors) / len(cases)},
            'processing_statuses': dict(Counter(row['processing_status'] for row in cases)),
            'interval_scope': 'CONDITIONAL_POST_SELECTION_REUSED_VALIDATION_NOT_INDEPENDENT_CLINICAL_EVIDENCE',
            'pixel_accuracy_notice': 'Background contributes to pixel accuracy; it is not a foreground performance certificate.',
            'clinical_validation': False}


def build_network(payload):
    from monai.networks.nets import UNet
    params = payload['arch_params']
    return UNet(spatial_dims=params['spatial_dims'], in_channels=params['in_channels'], out_channels=params['out_channels'],
                channels=tuple(params['channels']), strides=tuple(params['strides']), num_res_units=params['num_res_units'], norm=params['norm'])


def run(output: Path, *, threads=2, rounds=200):
    if output.exists(): raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    if not 1 <= threads <= 4 or not 100 <= rounds <= 1000: raise ValueError('BOUNDED_THREADS_AND_BOOTSTRAP_REQUIRED')
    models_path, datasets_path = ROOT / 'model_registry/models.json', ROOT / 'dataset_registry/tasks.json'
    registry = json.loads(models_path.read_text())
    source = next(model for model in registry['models'] if model['model_id'] == MODEL_ID)
    gate = model_inference.research_gate(source)
    if not gate['allowed']: raise PermissionError('REGISTERED_SOURCE_RESEARCH_GATE_BLOCKED')
    rights = enforce_training_license({'dataset_id': 'hc18-fetal-head'})
    require_training_authorization(MODEL_ID, 'hc18-fetal-head')
    bundle = source['artifact_bundle']
    checkpoint, manifest = [ROOT / bundle[key] for key in ['checkpoint_path', 'split_manifest_path']]
    if sha256_file(checkpoint) != bundle['checkpoint_sha256']: raise ValueError('ORIGINAL_CHECKPOINT_HASH_MISMATCH')
    originals = {str(path): sha256_file(path) for path in [models_path, datasets_path, checkpoint, manifest, ROOT / bundle['evaluation_report_path']]}
    payload = torch.load(checkpoint, map_location='cpu', weights_only=True)
    if payload['kind'] != 'semantic_segmenter' or payload['classes'] != ['fetal_head'] or payload['dataset_version'] != bundle['dataset_version']:
        raise ValueError('EXACT_BINARY_FETAL_HEAD_SOURCE_CONTRACT_REQUIRED')
    rows = read_samples(manifest)
    validation = [row for row in rows if row['split'] == 'val']
    if not validation: raise ValueError('VALIDATION_ROWS_REQUIRED')
    output.mkdir(parents=True, exist_ok=False)
    audit = audit_sources(rows, DATA_BASE, output / 'source-integrity.json')
    protocol = {'source_model_id': MODEL_ID, 'source_artifacts': originals, 'dataset_id': 'hc18-fetal-head',
        'rights': rights, 'code_sha256': sha256_file(Path(__file__)), 'source_integrity_sha256': sha256_file(output / 'source-integrity.json'),
        'validation_entries': [row['entry'] for row in validation], 'threshold_grid': THRESHOLDS, 'methods': METHODS,
        'selection': 'HIGHEST_FULL_VALIDATION_MEAN_NATIVE_DICE_THEN_CLOSEST_TO_0.5_THEN_RAW',
        'fallback': 'RETAIN_RAW_MASK_AND_COUNT_FIT_FAILURE_NO_CASE_REMOVAL', 'device': 'cpu', 'threads': threads,
        'selection_and_measurement_scope': 'REUSED_DEVELOPMENT_VALIDATION_NOT_INDEPENDENT_FINAL_COHORT',
        'new_test_predictions': 0, 'test_source_integrity_reads': audit['split_counts'].get('test', 0),
        'original_test_masks_used_for_parameter_selection': False, 'registry_promotion': False,
        'calibration': 'NO_NEW_PROBABILITY_CALIBRATION_ELLIPSE_MASK_IS_A_GEOMETRIC_DECISION_NOT_A_CALIBRATED_PROBABILITY'}
    (output / 'protocol.json').write_text(json.dumps(protocol, indent=2) + '\n')
    torch.set_num_threads(threads)
    network = build_network(payload).cpu().eval(); network.load_state_dict(payload['state_dict'])
    cached, references, calibration = [], [], []
    started = time.monotonic()
    with torch.inference_mode():
        for index, row in enumerate(validation):
            with Image.open(row['path']) as image:
                size = image.size
                logits = network(model_inference.segmenter_tensor(payload, image)).float().numpy()[0]
            if logits.shape[0] != 2 or not np.isfinite(logits).all(): raise ValueError('FINITE_BINARY_OUTPUT_REQUIRED')
            reference = image_array(row['mask_file']) > 127
            native, _ = apply_candidate(logits, size, 0.5, 'raw')
            direct = model_inference.mask_to_source(logits.argmax(0).astype(np.uint8), size).astype(bool)
            if not np.array_equal(native, direct): raise ValueError('ORIGINAL_ARGMAX_PARITY_FAILED')
            cached.append(logits); references.append(reference)
            calibration.append({'entry': row['entry'], **probability_diagnostics(logits, reference)})
            if (index + 1) % 25 == 0:
                print(json.dumps({'event': 'validation_inference', 'images': index + 1, 'total': len(validation)}), flush=True)
    del network
    np.savez_compressed(output / 'validation-logits.npz', logits=np.stack(cached), entries=np.array([row['entry'] for row in validation]))
    comparisons, winner, baseline_cases = [], None, None
    for threshold in THRESHOLDS:
        for method in METHODS:
            cases = []
            for row, logits, reference in zip(validation, cached, references):
                prediction, status = apply_candidate(logits, (reference.shape[1], reference.shape[0]), threshold, method)
                cases.append({'entry': row['entry'], 'group_id': row['group_id'], **overlap(reference, prediction),
                              'processing_status': status, 'prediction_pixel_sha256': hashlib.sha256(prediction.tobytes()).hexdigest()})
            score = float(np.mean([row['dice'] for row in cases]))
            comparisons.append({'threshold': threshold, 'method': method, 'mean_native_dice': score,
                                'processing_statuses': dict(Counter(row['processing_status'] for row in cases))})
            rank = (score, -abs(threshold - 0.5), method == 'raw')
            if winner is None or rank > winner[0]: winner = (rank, threshold, method, cases)
            if threshold == 0.5 and method == 'raw': baseline_cases = cases
    _, threshold, method, candidate_cases = winner
    config = {'schema_version': 'medtwin.hc18-development-candidate.v1', 'development_only': True,
              'source_model_id': MODEL_ID, 'source_checkpoint_sha256': bundle['checkpoint_sha256'],
              'implementation_sha256': protocol['code_sha256'], 'threshold': threshold, 'method': method,
              'projection_resolution': 'NATIVE_SOURCE_IMAGE_BEFORE_GEOMETRIC_MEASUREMENT', 'clinical_activation': False}
    (output / 'candidate.json').write_text(json.dumps(config, indent=2) + '\n')
    # Replay the saved configuration and logits, checking every native prediction.
    restored = json.loads((output / 'candidate.json').read_text())
    with np.load(output / 'validation-logits.npz', allow_pickle=False) as archive:
        for row, reference, logits in zip(candidate_cases, references, archive['logits']):
            prediction, _ = apply_candidate(logits, (reference.shape[1], reference.shape[0]), restored['threshold'], restored['method'])
            if hashlib.sha256(prediction.tobytes()).hexdigest() != row['prediction_pixel_sha256']:
                raise ValueError('FULL_VALIDATION_CONFIG_REPLAY_PARITY_FAILED')
    for cases, cut, strategy in [(baseline_cases, 0.5, 'raw'), (candidate_cases, threshold, method)]:
        for row, source_row, logits, reference in zip(cases, validation, cached, references):
            prediction, _ = apply_candidate(logits, (reference.shape[1], reference.shape[0]), cut, strategy)
            spacing = float(source_row['pixel_size_mm'])
            distances = _surface_distances(reference, prediction, (spacing, spacing))
            row['hd95_mm'] = distances['hausdorff_95'] if distances else None
            row['measurement'] = measurement(prediction, spacing, float(source_row['head_circumference_mm']))
    result = {'status': 'EXPLORATORY_HC18_POSTPROCESSING_COMPLETE', 'source_model_id': MODEL_ID,
        'candidate': config, 'comparisons': comparisons, 'baseline_validation': describe(baseline_cases, rounds),
        'candidate_validation': describe(candidate_cases, rounds), 'cases': {'baseline': baseline_cases, 'candidate': candidate_cases},
        'original_probability_diagnostics': {'scope': 'ORIGINAL_UNCALIBRATED_NETWORK_AT_MODEL_RESOLUTION_NOT_PROJECTED_MASK_PROBABILITY',
            'metrics_mean_per_image': {key: float(np.mean([row[key] for row in calibration])) for key in ['brier_score', 'ece_15_equal_width_bins', 'binary_cross_entropy']},
            'per_image': calibration, 'pixel_independence_assumed': False},
        'validation_replay_masks_exact': len(candidate_cases), 'original_argmax_native_parity': True,
        'seconds_inference_and_comparison': time.monotonic() - started, 'source_artifacts_unchanged': True,
        'new_test_predictions': 0, 'clinical_validation': False, 'models_promoted': 0,
        'limitations': ['Source labels are filled fits to publisher outlines; projection benefits are conditional on that annotation geometry.',
            'Threshold/projection selection reuses validation; external annotations and independent evaluation remain required.',
            'Filename groups do not newly prove physical patient separation.',
            'Mean case Dice and pooled pixel precision have different denominators; background pixel accuracy cannot certify the target.',
            'Failed ellipse fits retain raw masks and remain counted; measurement percentages use every validation image.']}
    if any(sha256_file(Path(path)) != expected for path, expected in originals.items()):
        raise ValueError('SOURCE_ARTIFACT_CHANGED_DURING_DEVELOPMENT')
    (output / 'development.json').write_text(json.dumps(result, indent=2, allow_nan=False) + '\n')
    print(json.dumps({key: result[key] for key in ['status', 'validation_replay_masks_exact', 'source_artifacts_unchanged', 'new_test_predictions']}), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--development-only', required=True, action='store_true')
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--bootstrap', type=int, default=200)
    args = parser.parse_args()
    run(args.output, threads=args.threads, rounds=args.bootstrap)


if __name__ == '__main__': main()
