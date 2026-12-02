"""Generated software controls for annotation review; no clinical measurements."""
import csv
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest

from ml_training import nlm_tb_review as review


@pytest.mark.parametrize('shape', [
    {'name': 'point', 'cx': [2], 'cy': [3]},
    {'name': 'point', 'cx': 2, 'cy': 3},
    {'name': 'circle', 'cx': 4, 'cy': 4, 'r': 2},
    {'name': 'polygon', 'all_points_x': [1, 5, 1], 'all_points_y': [1, 1, 5]},
    {'name': 'polyline', 'all_points_x': [1, 5], 'all_points_y': [1, 5]},
])
def test_delivered_geometry_forms_are_supported(shape):
    assert review.geometry_review(shape, 10, 10) == []


@pytest.mark.parametrize('shape,flag', [
    ({'name': 'point', 'cx': [2, 3], 'cy': [3]}, 'NONFINITE_OR_NONNUMERIC_COORDINATE'),
    ({'name': 'point', 'cx': float('nan'), 'cy': 3}, 'NONFINITE_OR_NONNUMERIC_COORDINATE'),
    ({'name': 'point', 'cx': 10, 'cy': 3}, 'COORDINATE_OUTSIDE_IMAGE'),
    ({'name': 'polygon', 'all_points_x': [1, 2, 3], 'all_points_y': [1, 2, 3]}, 'DEGENERATE_POLYGON'),
    ({'name': 'polygon', 'all_points_x': [1], 'all_points_y': [1]}, 'INVALID_VERTEX_COUNT'),
    ({'name': 'circle', 'cx': 3, 'cy': 3, 'r': -1}, 'INVALID_CIRCLE'),
    ({'name': 'mystery'}, 'UNSUPPORTED_SHAPE:mystery'),
])
def test_invalid_geometry_is_reported_without_clipping(shape, flag):
    assert flag in review.geometry_review(shape, 10, 10)


def test_symmetric_reader_agreement_has_no_truth_reader():
    result = review.agreement({'a', 'b'}, {'a', 'c'}, ['a', 'b', 'c', 'd'])
    assert result == {'n': 4, 'both_present': 1, 'reader_1_only': 1, 'reader_2_only': 1, 'both_absent': 1,
                      'raw_agreement': .5, 'positive_agreement_dice': .5, 'cohen_kappa': 0.}
    assert review.agreement({'a', 'c'}, {'a', 'b'}, ['a', 'b', 'c', 'd']) == result


def test_absent_reference_pattern_does_not_become_perfect_positive_dice():
    result = review.agreement(set(), set(), ['a', 'b'])
    assert result['raw_agreement'] == 1
    assert result['positive_agreement_dice'] is None
    assert result['cohen_kappa'] is None


def row(name, split): return {'path': name, 'entry': name, 'case': name, 'split': split}
def regions(*patterns): return {'regions': [{'region_attributes': {pattern: 'good'}} for pattern in patterns]}


def test_test_annotation_values_are_never_inspected_for_agreement():
    class Forbidden:
        def __getitem__(self, key): raise AssertionError('Test labels entered agreement')
    first = {'a': regions('A'), 'b': regions(), 'test': Forbidden()}
    second = {'a': regions(), 'b': regions('A'), 'test': Forbidden()}
    result = review.development_agreement(first, second, [row('a', 'train'), row('b', 'val'), row('test', 'test')], ['A'], rounds=20)
    assert result['development_cases'] == 2 and result['test_cases_excluded'] == 1
    assert len(result['review_queue']) == 2
    assert all(item['split'] != 'test' and item['reviewer'] is None for item in result['review_queue'])
    assert result['reference_reader'] is None and result['model_performance'] is False


def test_rare_pattern_intervals_withhold_undefined_bootstraps():
    names = list('abcdef')
    reader = {name: regions('A') if name == 'a' else regions() for name in names}
    result = review.development_agreement(reader, reader, [row(name, 'train') for name in names], ['A'], rounds=100)
    interval = result['patterns'][0]['confidence_intervals_95']['positive_agreement_dice']
    assert interval['status'] == 'WITHHELD_TOO_MANY_UNDEFINED_RESAMPLES'
    assert interval['low'] is None and interval['high'] is None
    assert result == review.development_agreement(reader, reader, [row(name, 'train') for name in names], ['A'], rounds=100)


def test_duplicate_case_keys_and_missing_reader_cases_fail_closed():
    a = {'a': regions('A'), 'b': regions()}
    with pytest.raises(ValueError, match='UNIQUE_IMAGE_AND_CASE'):
        review.development_agreement(a, a, [row('a', 'train'), {**row('b', 'test'), 'case': 'a'}], ['A'])
    with pytest.raises(ValueError, match='MATCHED_READERS'):
        review.development_agreement(a, {'a': regions('A')}, [row('a', 'train'), row('b', 'test')], ['A'])


@pytest.mark.parametrize('mode', ['1', 'L'])
def test_binary_mask_native_encodings_are_accepted(tmp_path, mode):
    path = tmp_path / 'mask.png'
    image = Image.new('L', (12, 10)); image.putpixel((1, 1), 255); image.convert(mode).save(path)
    result = review.scan_mask((path, review.digest(path), 12, 10, 'fixture', 'polygon'))
    assert result['status'] == 'DECODED' and result['binary_foreground_mask']
    assert result['nonzero_pixels'] == 1 and 'review_flag' not in result


def test_empty_changed_and_wrong_size_masks_are_distinguished(tmp_path):
    path = tmp_path / 'mask.png'; Image.new('L', (12, 10)).save(path)
    sha = review.digest(path)
    assert review.scan_mask((path, sha, 12, 10, 'fixture', 'point'))['review_flag'] == 'EMPTY_MASK'
    assert review.scan_mask((path, sha, 10, 10, 'fixture', 'point'))['status'] == 'FAILED'
    path.write_bytes(b'changed')
    result = review.scan_mask((path, sha, 12, 10, 'fixture', 'point'))
    assert result['status'] == 'FAILED' and 'SOURCE_CHANGED' in result['error']


def test_whole_review_covers_unbound_masks_and_preserves_originals(tmp_path):
    root = tmp_path; source = root / 'source'; source.mkdir()
    rows = []; pixel_records = []
    for index, (site, name, split) in enumerate([('shenzhen', 'CHNCXR_0327_1.png', 'train'), ('shenzhen', 'CHNCXR_0328_1.png', 'test'),
                                               ('montgomery', 'MCUCXR_0001_0.png', 'val'), ('montgomery', 'MCUCXR_0002_0.png', 'test')]):
        folder = source / ('Shenzhen-Hospital-CXR-Set' if site == 'shenzhen' else 'Montgomery-County-CXR-Set/MontgomerySet')
        (folder / 'CXR_png').mkdir(parents=True, exist_ok=True); (folder / 'ClinicalReadings').mkdir(exist_ok=True)
        image = folder / 'CXR_png' / name; Image.new('L', (16, 16), 10 + index).save(image)
        (folder / 'ClinicalReadings' / (image.stem + '.txt')).write_text('GENERATED SOFTWARE CONTROL')
        rows.append({'entry': site + '/' + name, 'path': str(image), 'site': site, 'case': site + '-' + name.split('_')[1], 'label': 'tuberculosis' if site == 'shenzhen' else 'normal', 'split': split})
        pixel_records.append({'path': str(image), 'bytes': image.stat().st_size, 'width': 16, 'height': 16, 'source_sha256': review.digest(image)})
        if site == 'montgomery':
            for side in ('leftMask', 'rightMask'):
                mask = folder / 'ManualMask' / side / name; mask.parent.mkdir(parents=True, exist_ok=True)
                Image.new('1', (16, 16), 1).save(mask)
    for reader_folder in ('Annotations', 'Annotations-2'):
        base = source / 'Shenzhen-Hospital-CXR-Set' / reader_folder
        (base / 'Annotations_json/SeparateFiles').mkdir(parents=True); (base / 'masks').mkdir()
        aggregate = {}; table = []
        for row_image in rows[:2]:
            image = Path(row_image['path']); name = image.name; key = name + str(image.stat().st_size)
            item = {'filename': name, 'size': image.stat().st_size, 'regions': [{'shape_attributes': {'name': 'polygon', 'all_points_x': [1, 8, 1], 'all_points_y': [1, 1, 8]}, 'region_attributes': {'A': 'good'}}]}
            aggregate[key] = item
            (base / 'Annotations_json/SeparateFiles' / (image.stem + '.json')).write_text(json.dumps({key: item}))
            # Deliberate source instance ordinal mismatch in reader 2; still decode its mask.
            ordinal = 1 if reader_folder == 'Annotations' else 2
            Image.new('L', (16, 16), 255).save(base / 'masks' / f'{image.stem}_A_{ordinal}.png')
            table.append({'imagename': name, 'A': 1, 'B': 0})
        (base / 'Annotations_json/Annotations_AllinOne.json').write_text(json.dumps(aggregate))
        with (base / 'statistics.csv').open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=['imagename', 'A', 'B']); writer.writeheader(); writer.writerows(table)
    listed = [{'path': str(p.relative_to(source)), 'size': p.stat().st_size, 'etag': hashlib.md5(p.read_bytes()).hexdigest()} for p in source.rglob('*') if p.is_file()]
    (source / 'manifest.json').write_text(json.dumps(listed))
    manifest = root / 'samples.csv'
    with manifest.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    records_path = root / 'pixels.jsonl'; records_path.write_text(''.join(json.dumps(row) + '\n' for row in pixel_records))
    audit = root / 'pixel-audit.json'
    audit.write_text(json.dumps({'manifests': [{'manifest': str(manifest), 'manifest_sha256': review.digest(manifest), 'statuses': {'DECODED': 4},
                                               'records_path': str(records_path), 'records_sha256': review.digest(records_path)}]}))
    for name in ('dataset_registry', 'model_registry', 'rights_registry'): root.joinpath(name).mkdir()
    root.joinpath('dataset_registry/tasks.json').write_text(json.dumps({'datasets': [{'id': 'nlm-tb-cxr', 'location': str(source), 'tasks': [{'task_id': 'nlm-tb-cxr-classification', 'preparation': {'sample_manifest': str(manifest)}}]}]}))
    root.joinpath('model_registry/models.json').write_text('{"models":[]}')
    root.joinpath('rights_registry/resources.json').write_text('{"resources":[]}')
    before = {p: review.digest(p) for p in root.rglob('*') if p.is_file()}
    with patch.object(review, 'ROOT', root):
        result = review.review(source, manifest, audit, root / 'artifacts/review', workers=1, rounds=20)
    assert result['mask_files_reviewed'] == 8 and result['mask_statuses'] == {'DECODED': 8}
    assert len(result['readers'][1]['unmatched_mask_paths']) == 2
    assert result['development_reader_cases'] == result['reader_test_cases_excluded'] == 1
    assert result['paired_clinical_readings'] == 4 and not result['listing_failures']
    assert result['originals_preserved'] and all(review.digest(p) == value for p, value in before.items())
    assert result['training_experiments'] == result['new_rights_approvals'] == result['models_promoted'] == 0
