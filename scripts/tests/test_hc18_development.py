"""Native geometry, complete-case scoring and isolated HC18 development checks."""
import csv
import hashlib
import json
from pathlib import Path
import zipfile

import numpy as np
from PIL import Image
import pytest
import torch

from ml_training import hc18_development as trainer
from ml_training.common import sha256_file


def test_threshold_ties_and_native_geometry_follow_original_serving_path():
    logits = np.zeros((2, 4, 6), dtype=np.float32)
    logits[1, 1:3, 2:4] = 3
    actual, status = trainer.apply_candidate(logits, (18, 8), .5, 'raw')
    assert actual.shape == (8, 18) and status == 'RAW_MASK'
    expected = trainer.model_inference.mask_to_source(logits.argmax(0).astype(np.uint8), (18, 8)).astype(bool)
    assert np.array_equal(actual, expected) and actual.sum() == 24
    with pytest.raises(ValueError, match='BOUNDED_CONFIGURATION'):
        trainer.apply_candidate(np.full((2, 4, 6), np.nan), (18, 8), .5, 'raw')


def test_ellipse_projection_preserves_known_native_ellipse_and_empty_failure():
    yy, xx = np.mgrid[:240, :400]
    mask = ((xx - 180) / 110) ** 2 + ((yy - 120) / 70) ** 2 <= 1
    projected, status = trainer.ellipse_projection(mask)
    assert projected.shape == mask.shape and status == 'PROJECTED'
    assert trainer.overlap(mask, projected)['dice'] > .99
    empty = np.zeros_like(mask)
    returned, status = trainer.ellipse_projection(empty)
    assert np.array_equal(returned, empty) and status.startswith('FALLBACK_')


def test_physical_units_and_invalid_spacing_are_explicit():
    yy, xx = np.mgrid[:240, :400]
    mask = ((xx - 180) / 110) ** 2 + ((yy - 120) / 70) ** 2 <= 1
    first = trainer.measurement(mask, .2, 100)
    second = trainer.measurement(mask, .4, 100)
    assert second['measured_mm'] == pytest.approx(2 * first['measured_mm'])
    with pytest.raises(ValueError, match='POSITIVE_FINITE'):
        trainer.measurement(mask, float('nan'), 100)
    assert trainer.measurement(np.zeros_like(mask), .2, 100)['status'] == 'FIT_FAILED'


def test_failed_cases_stay_in_overlap_and_measurement_denominators():
    reference = np.ones((8, 8), dtype=bool)
    good = {'group_id': 'a', **trainer.overlap(reference, reference), 'processing_status': 'RAW_MASK',
            'hd95_mm': 0, 'measurement': {'error_mm': 0}}
    bad = {'group_id': 'b', **trainer.overlap(reference, np.zeros_like(reference)),
           'processing_status': 'FALLBACK_ELLIPSE_FIT_FAILED', 'hd95_mm': None, 'measurement': {'error_mm': None}}
    result = trainer.describe([good, bad], 100)
    assert result['images'] == 2 and result['per_image_metrics']['dice']['mean_per_image'] == .5
    assert result['per_image_metrics']['precision']['undefined_images'] == 1
    assert result['measurement']['fit_failures'] == 1 and result['measurement']['within_3mm_all_images'] == .5
    assert result['confidence_intervals_95']['precision']['status'] == 'NOT_COMPUTED_UNDEFINED_CASE_VALUES'
    assert result['foreground_point_objective']['status'] == 'BELOW_POINT_TARGET'


def test_probability_diagnostics_are_not_projected_mask_probabilities():
    logits = np.zeros((2, 10, 10), dtype=np.float32)
    reference = np.zeros((20, 30), dtype=bool); reference[:, :15] = True
    result = trainer.probability_diagnostics(logits, reference)
    assert result['brier_score'] == .25
    assert result['ece_15_equal_width_bins'] == 0
    assert result['binary_cross_entropy'] == pytest.approx(np.log(2))


def test_source_receipt_mismatch_refuses_before_decoding_or_writing(tmp_path):
    source = tmp_path / 'training_set.zip'; source.write_bytes(b'corrupt archive')
    source.with_name(source.name + '.receipt.json').write_text(json.dumps({'sha256': '0' * 64}))
    with pytest.raises(ValueError, match='PUBLISHER_SOURCE_RECEIPT_MISMATCH'):
        trainer.audit_sources([], tmp_path, tmp_path / 'audit.json')
    assert not (tmp_path / 'audit.json').exists()


def test_full_source_audit_binds_archive_table_and_exact_derived_references(tmp_path):
    reference_table = tmp_path / 'training_set_pixel_size_and_HC.csv'
    rows, references = [], []
    yy, xx = np.mgrid[:40, :60]
    filled = ((xx - 30) / 20) ** 2 + ((yy - 20) / 12) ** 2 <= 1
    outline = filled & ~__import__('scipy').ndimage.binary_erosion(filled)
    ys, xs = np.nonzero(outline)
    ellipse = trainer.hc18_measure.fit_ellipse(np.stack([xs, ys], axis=1))
    derived = trainer.hc18_measure.filled_mask(outline.shape, ellipse)
    for index, split in enumerate(['train', 'val', 'test']):
        path, mask = tmp_path / f'{index}_HC.png', tmp_path / f'filled-{index}.png'
        annotation = path.with_name(path.stem + '_Annotation.png')
        Image.fromarray(((xx + yy + index) % 255).astype(np.uint8)).save(path)
        Image.fromarray((outline * 255).astype(np.uint8)).save(annotation)
        Image.fromarray((derived * 255).astype(np.uint8)).save(mask)
        rows.append({'entry': path.name, 'path': str(path), 'mask_file': str(mask), 'split': split,
                     'group_id': str(index), 'pixel_size_mm': '.2', 'head_circumference_mm': '20'})
        references.append({'filename': path.name, 'pixel size(mm)': '.2', 'head circumference (mm)': '20'})
    with reference_table.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(references[0])); writer.writeheader(); writer.writerows(references)
    archive = tmp_path / 'training_set.zip'
    with zipfile.ZipFile(archive, 'w') as handle:
        for row in rows:
            path = Path(row['path'])
            for source in [path, path.with_name(path.stem + '_Annotation.png')]:
                handle.write(source, 'training_set/' + source.name)
    for source in [archive, reference_table]:
        source.with_name(source.name + '.receipt.json').write_text(json.dumps({'sha256': sha256_file(source)}))
    audit = trainer.audit_sources(rows, tmp_path, tmp_path / 'audit.json')
    assert audit['source_files_checked'] == 9 and audit['derived_references_exact']
    assert audit['cross_split_gray_pixel_copy_sets'] == 0
    changed = derived.copy(); changed[0, 0] = not changed[0, 0]
    Image.fromarray((changed * 255).astype(np.uint8)).save(rows[0]['mask_file'])
    with pytest.raises(ValueError, match='DERIVED_FILLED_ELLIPSE_REFERENCE_MISMATCH'):
        trainer.audit_sources(rows, tmp_path, tmp_path / 'refused.json')
    assert not (tmp_path / 'refused.json').exists()


def test_perfect_cluster_scores_do_not_receive_zero_width_certification():
    reference = np.eye(8, dtype=bool)
    cases = [{'group_id': str(index), **trainer.overlap(reference, reference), 'processing_status': 'RAW_MASK',
              'hd95_mm': 0, 'measurement': {'error_mm': 0}} for index in range(20)]
    report = trainer.describe(cases, 100)
    assert report['foreground_point_objective']['status'] == 'POINT_EXCEEDS_REQUIRES_INDEPENDENT_EVALUATION'
    assert report['confidence_intervals_95']['dice']['status'] == 'NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL'


def test_existing_destination_refuses_before_reading_registry(tmp_path, monkeypatch):
    monkeypatch.setattr(trainer, 'ROOT', tmp_path)
    with pytest.raises(ValueError, match='NEW_OUTPUT_DIRECTORY_REQUIRED'):
        trainer.run(tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_normal_entry_only_predicts_validation_and_replays_every_saved_mask(tmp_path, monkeypatch):
    class Tiny(torch.nn.Module):
        def __init__(self):
            super().__init__(); self.scale = torch.nn.Parameter(torch.tensor(1.0))
        def forward(self, images):
            return torch.cat([-images, images], dim=1) * self.scale
    classes = ['fetal_head']
    rows = []
    for index in range(2):
        picture = np.zeros((24, 32), dtype=np.uint8); picture[5:19, 7:25] = 255
        path, mask = tmp_path / f'image-{index}.png', tmp_path / f'mask-{index}.png'
        Image.fromarray(picture).save(path); Image.fromarray(picture).save(mask)
        rows.append({'entry': path.name, 'path': str(path), 'mask_file': str(mask), 'group_id': str(index),
                     'split': 'val', 'pixel_size_mm': '.2', 'head_circumference_mm': '20'})
    rows.append({'entry': 'test', 'path': str(tmp_path / 'TEST_MUST_NOT_PREDICT.png'), 'mask_file': 'unused',
                 'group_id': 'test', 'split': 'test', 'pixel_size_mm': '.2', 'head_circumference_mm': '20'})
    manifest = tmp_path / 'samples.csv'
    with manifest.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    checkpoint = tmp_path / 'source.pt'
    torch.save({'kind': 'semantic_segmenter', 'classes': classes, 'dataset_version': 'software-fixture',
                'input_size': 16, 'state_dict': Tiny().state_dict()}, checkpoint)
    report = tmp_path / 'original.json'; report.write_text('{}')
    (tmp_path / 'model_registry').mkdir(); (tmp_path / 'dataset_registry').mkdir()
    source = {'model_id': trainer.MODEL_ID, 'artifact_bundle': {'checkpoint_path': str(checkpoint), 'split_manifest_path': str(manifest),
        'evaluation_report_path': str(report), 'dataset_version': 'software-fixture', 'checkpoint_sha256': sha256_file(checkpoint)}}
    (tmp_path / 'model_registry/models.json').write_text(json.dumps({'models': [source]}))
    (tmp_path / 'dataset_registry/tasks.json').write_text('{}')
    monkeypatch.setattr(trainer, 'ROOT', tmp_path)
    monkeypatch.setattr(trainer.model_inference, 'research_gate', lambda _: {'allowed': True})
    monkeypatch.setattr(trainer, 'enforce_training_license', lambda _: {'authorized': True, 'scope': 'SOFTWARE_FIXTURE_ONLY'})
    monkeypatch.setattr(trainer, 'require_training_authorization', lambda *args: None)
    monkeypatch.setattr(trainer, 'build_network', lambda _: Tiny())
    def audit(*args):
        args[2].write_text('{}'); return {'split_counts': {'test': 1}}
    monkeypatch.setattr(trainer, 'audit_sources', audit)
    result = trainer.run(tmp_path / 'development', threads=1, rounds=100)
    assert result['validation_replay_masks_exact'] == 2 and result['new_test_predictions'] == 0
    assert result['baseline_validation']['images'] == 2 and result['source_artifacts_unchanged']
    assert all(row['entry'] != 'test' for row in result['cases']['candidate'])
