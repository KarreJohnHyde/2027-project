"""Different encodings, source drift, full decoding and bounded audit coverage."""
import csv
import hashlib
import json
from pathlib import Path
import struct

from PIL import Image, PngImagePlugin
import pytest

from scripts import audit_classifier_pixels as scanner


def job(path, **changes):
    return {'row_index': 0, 'entry': path.name, 'path': str(path), 'split': 'train', 'group_id': 'g',
            'label': 'one', 'max_pixels': 1000, 'max_file_bytes': 10000,
            'expected_sha256': scanner.digest(path), **changes}


def fixture_manifest(root):
    folder = root / 'cohort'
    folder.mkdir()
    one, two = folder / 'one.png', folder / 'two.png'
    image = Image.new('RGB', (9, 7), (12, 30, 50))
    image.putpixel((0, 0), (8, 7, 6))
    image.save(one)
    metadata = PngImagePlugin.PngInfo()
    metadata.add_text('comment', 'different encoding and metadata, identical decoded RGB')
    image.save(two, pnginfo=metadata, compress_level=0)
    rows = [{'entry': path.name, 'path': str(path), 'label': label, 'group_id': group, 'split': split}
            for path, label, group, split in ((one, 'one', 'train-group', 'train'), (two, 'two', 'test-group', 'test'))]
    manifest = folder / 'samples.csv'
    with manifest.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    entry = {'manifest': 'cohort/samples.csv', 'manifest_sha256': scanner.digest(manifest), 'manifest_truncated': False,
             'bytes': {'checked': 2, 'missing_selected': 0, 'archive_members_not_opened': 0,
                       'deferred_by_budget': 0, 'hash_mismatches': 0,
                       'records': [{'path_token': scanner.token(str(path)), 'sha256': scanner.digest(path)} for path in (one, two)]}}
    proof = root / 'byte-audit.json'
    proof.write_text(json.dumps({'manifests': [entry]}))
    return manifest, proof, one, two


def test_different_file_bytes_match_training_rgb_and_conflicting_labels_are_retained(tmp_path):
    manifest, proof, one, two = fixture_manifest(tmp_path)
    assert scanner.digest(one) != scanner.digest(two)
    result = scanner.audit([manifest], [proof], tmp_path / 'out', root=tmp_path, workers=1)
    assert result['summary']['decoded'] == 2
    assert result['summary']['cross_split_pixel_duplicate_sets'] == 1
    assert result['summary']['within_task_label_conflict_sets'] == 1
    findings = json.loads(Path(result['manifests'][0]['identity_findings_path']).read_text())
    assert findings['cross_split_sets'][0]['distinct_file_sha256'] == 2
    assert {row['label'] for row in findings['within_task_label_conflicts'][0]['rows']} == {'one', 'two'}
    assert scanner.digest(manifest) == result['manifests'][0]['manifest_sha256']


def test_full_decode_refuses_truncation_even_if_header_opens(tmp_path):
    path = tmp_path / 'truncated.png'
    Image.new('RGB', (50, 50), 'red').save(path)
    path.write_bytes(path.read_bytes()[:-20])
    result = scanner.scan_one(job(path, max_pixels=10000))
    assert result['status'] == 'DECODE_OR_READ_FAILED'
    assert 'training_rgb_sha256' not in result


def test_limits_and_source_drift_are_explicit_not_clean(tmp_path):
    path = tmp_path / 'image.png'
    Image.new('RGB', (20, 20), 'red').save(path)
    assert scanner.scan_one(job(path, max_pixels=200))['status'] == 'DEFERRED_PIXEL_LIMIT'
    assert scanner.scan_one(job(path, max_file_bytes=10))['status'] == 'DEFERRED_FILE_SIZE_LIMIT'
    assert scanner.scan_one(job(path, expected_sha256='0' * 64))['status'] == 'SOURCE_BYTE_HASH_CHANGED'


def test_hash_retains_dimensions_and_follows_rgb_conversion_without_exif_rotation(tmp_path):
    one, two = tmp_path / 'one.png', tmp_path / 'two.png'
    Image.new('L', (2, 3), 30).save(one)
    Image.new('RGB', (3, 2), (30, 30, 30)).save(two)
    a, b = scanner.scan_one(job(one)), scanner.scan_one(job(two))
    assert a['training_rgb_sha256'] != b['training_rgb_sha256']
    exif = Image.Exif()
    exif[274] = 6
    three = tmp_path / 'orientation.jpg'
    Image.new('RGB', (8, 4), 'red').save(three, exif=exif)
    c = scanner.scan_one(job(three))
    assert (c['width'], c['height'], c['exif_orientation']) == (8, 4, 6)
    with Image.open(three) as source:
        expected = hashlib.sha256(scanner.PIXEL_CONTRACT.encode() + b'\0' + struct.pack('>II', 8, 4) + source.convert('RGB').tobytes()).hexdigest()
    assert c['training_rgb_sha256'] == expected


def test_missing_prior_coverage_and_changed_manifest_are_rejected_before_output(tmp_path):
    manifest, proof, _, _ = fixture_manifest(tmp_path)
    manifest.write_text(manifest.read_text() + '\n')
    with pytest.raises(ValueError, match='SOURCE_MANIFEST_CHANGED'):
        scanner.audit([manifest], [proof], tmp_path / 'out', root=tmp_path, workers=1)
    assert not (tmp_path / 'out').exists()


def test_two_worker_scan_matches_serial_identity_findings(tmp_path):
    manifest, proof, _, _ = fixture_manifest(tmp_path)
    serial = scanner.audit([manifest], [proof], tmp_path / 'serial', root=tmp_path, workers=1)
    parallel = scanner.audit([manifest], [proof], tmp_path / 'parallel', root=tmp_path, workers=2)
    assert serial['summary'] == parallel['summary']
    a = json.loads(Path(serial['manifests'][0]['identity_findings_path']).read_text())
    b = json.loads(Path(parallel['manifests'][0]['identity_findings_path']).read_text())
    assert a == b
