"""Read-only, source-bound decoding and exact training-RGB identity checks.

No model, image, split, label, registry or approval is changed. Pixel hashes use
the first frame converted to RGB without EXIF or ICC transforms, matching the
registered still-image classifier's source conversion before resize/crop.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import csv
import multiprocessing
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import struct
import sys
import warnings

from PIL import Image, ImageFile, __version__ as PILLOW_VERSION

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.medtwin_dataset_audit import digest, token

PIXEL_CONTRACT = 'medtwin-first-frame-RGB-native-dimensions-no-exif-no-icc-v1'


def scan_one(job: dict) -> dict:
    result = {key: job[key] for key in ('row_index', 'entry', 'path', 'split', 'group_id', 'label')}
    original_truncated = ImageFile.LOAD_TRUNCATED_IMAGES
    try:
        path = Path(job['path'])
        size = path.stat().st_size
        if size > job['max_file_bytes']:
            return {**result, 'status': 'DEFERRED_FILE_SIZE_LIMIT', 'bytes': size}
        with path.open('rb') as handle:
            raw = handle.read(job['max_file_bytes'] + 1)
        if len(raw) > job['max_file_bytes']:
            return {**result, 'status': 'DEFERRED_FILE_SIZE_LIMIT'}
        actual_sha = hashlib.sha256(raw).hexdigest()
        result.update(bytes=len(raw), source_sha256=actual_sha)
        if actual_sha != job['expected_sha256']:
            return {**result, 'status': 'SOURCE_BYTE_HASH_CHANGED', 'expected_sha256': job['expected_sha256']}
        ImageFile.LOAD_TRUNCATED_IMAGES = False
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                width, height = image.size
                if width * height > job['max_pixels']:
                    return {**result, 'status': 'DEFERRED_PIXEL_LIMIT', 'width': width, 'height': height}
                result.update(width=width, height=height, source_mode=image.mode, format=image.format)
                image.verify()
            with Image.open(io.BytesIO(raw)) as image:
                result.update(frames=int(getattr(image, 'n_frames', 1)), exif_orientation=int(image.getexif().get(274, 1)),
                              icc_profile_present=bool(image.info.get('icc_profile')),
                              transparency_present='A' in image.getbands() or 'transparency' in image.info)
                image.load()  # A valid header alone does not establish decodability.
                rgb = image.convert('RGB')
                extrema = rgb.getextrema()
                pixels = hashlib.sha256(PIXEL_CONTRACT.encode() + b'\0' + struct.pack('>II', width, height))
                pixels.update(rgb.tobytes())
                result.update(status='DECODED', training_rgb_sha256=pixels.hexdigest(), rgb_extrema=extrema,
                              spatially_constant=all(low == high for low, high in extrema))
        return result
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        return {**result, 'status': 'DECODE_OR_READ_FAILED', 'error_type': type(exc).__name__, 'error': str(exc)[:300]}
    finally:
        ImageFile.LOAD_TRUNCATED_IMAGES = original_truncated


def audit(manifests: list[Path], byte_audits: list[Path], output: Path, *, root: Path = ROOT,
          workers: int = 2, max_pixels: int = 32_000_000, max_file_bytes: int = 64 * 1024**2) -> dict:
    if not manifests or len(set(path.resolve() for path in manifests)) != len(manifests):
        raise ValueError('NONEMPTY_DISTINCT_MANIFESTS_REQUIRED')
    if not 1 <= workers <= 2 or max_pixels <= 0 or max_file_bytes <= 0:
        raise ValueError('POSITIVE_IMAGE_LIMITS_AND_ONE_OR_TWO_WORKERS_REQUIRED')
    if output.exists():
        raise ValueError('NEW_OUTPUT_DIRECTORY_REQUIRED')
    evidence = {}
    for path in byte_audits:
        for entry in json.loads(path.read_text(encoding='utf-8'))['manifests']:
            key = (root / entry['manifest']).resolve()
            if key in evidence:
                raise ValueError('AMBIGUOUS_DUPLICATED_BYTE_AUDIT_MANIFEST')
            evidence[key] = (entry, path, digest(path))
    prepared = []
    for path in manifests:
        path = path.resolve()
        if path not in evidence:
            raise ValueError('MATCHED_COMPLETE_BYTE_AUDIT_REQUIRED')
        entry, proof, proof_sha = evidence[path]
        if entry.get('manifest_truncated') is not False or digest(path) != entry['manifest_sha256']:
            raise ValueError('SOURCE_MANIFEST_CHANGED_OR_INCOMPLETE')
        with path.open(newline='', encoding='utf-8') as handle:
            rows = list(csv.DictReader(handle))
        byte_checks = entry['bytes']
        if len(rows) != byte_checks['checked'] or len(byte_checks['records']) != len(rows) or any(
            byte_checks.get(key) != 0 for key in ('missing_selected', 'archive_members_not_opened', 'deferred_by_budget', 'hash_mismatches')
        ):
            raise ValueError('COMPLETE_SOURCE_BYTE_COVERAGE_REQUIRED')
        by_path = {item['path_token']: item['sha256'] for item in byte_checks['records']}
        jobs = []
        for index, row in enumerate(rows):
            source_path = Path(row['path'])
            if not source_path.is_absolute():
                source_path = root / source_path
            expected = by_path.get(token(str(source_path)))
            if not expected:
                raise ValueError('EVERY_SOURCE_PATH_REQUIRES_PRIOR_HASH')
            jobs.append({'row_index': index, 'entry': row['entry'], 'path': str(source_path),
                         'split': row['split'], 'group_id': row.get('group_id', ''), 'label': row['label'],
                         'expected_sha256': expected, 'max_pixels': max_pixels, 'max_file_bytes': max_file_bytes})
        prepared.append((path, entry['manifest_sha256'], proof, proof_sha, jobs))
    output.mkdir(parents=True, exist_ok=False)
    report = {'schema_version': 'medtwin.classifier-pixel-audit.v1', 'generated_at': datetime.now(timezone.utc).isoformat(),
              'code_sha256': digest(Path(__file__)), 'pillow_version': PILLOW_VERSION, 'pixel_contract': PIXEL_CONTRACT,
              'limits': {'workers': workers, 'max_pixels_per_image': max_pixels, 'max_file_bytes': max_file_bytes},
              'manifests': [], 'cross_manifest_pixel_identity': [], 'source_modified': False,
              'notice': 'Technical image identity only. No patient identity, annotation adjudication, training rights, independent performance or clinical validity is established.'}
    global_pixels = defaultdict(list)
    # Spawn, not Linux's default fork: forking a process that already runs torch/OpenMP or server threads can
    # deadlock the child (CI #24 hung for 6 h on the two-worker test). Windows already spawns.
    pool = ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context('spawn')) if workers > 1 else None
    try:
        for index, (path, sha, proof, proof_sha, jobs) in enumerate(prepared):
            records_path = output / f'{index:02d}-{path.parent.name}.jsonl'
            statuses, modes, formats = Counter(), Counter(), Counter()
            flags = Counter()
            by_pixel = defaultdict(list)
            rows_out = []
            results = pool.map(scan_one, jobs, chunksize=16) if pool else map(scan_one, jobs)
            with records_path.open('w', encoding='utf-8') as handle:
                for count, result in enumerate(results, 1):
                    handle.write(json.dumps(result, allow_nan=False) + '\n')
                    statuses[result['status']] += 1
                    if result['status'] == 'DECODED':
                        modes[result['source_mode']] += 1
                        formats[result['format']] += 1
                        flags['spatially_constant'] += result['spatially_constant']
                        flags['multiple_frames'] += result['frames'] != 1
                        flags['nontrivial_exif_orientation'] += result['exif_orientation'] != 1
                        flags['transparency_present'] += result['transparency_present']
                        location = {key: result[key] for key in ('row_index', 'entry', 'path', 'split', 'group_id', 'label', 'source_sha256')}
                        by_pixel[result['training_rgb_sha256']].append(location)
                    else:
                        rows_out.append(result)
                    if count % 1000 == 0 or count == len(jobs):
                        handle.flush()
                        print(json.dumps({'event': 'pixel_audit_progress', 'manifest': str(path), 'processed': count,
                                          'rows': len(jobs), 'statuses': dict(statuses)}), flush=True)
            duplicate_sets, crossing, conflicts = [], [], []
            for pixel_sha, locations in by_pixel.items():
                if len(locations) > 1:
                    item = {'training_rgb_sha256': pixel_sha, 'rows': locations,
                            'distinct_file_sha256': len({row['source_sha256'] for row in locations})}
                    duplicate_sets.append(item)
                    if len({row['split'] for row in locations}) > 1:
                        crossing.append(item)
                    if len({row['label'] for row in locations}) > 1:
                        conflicts.append(item)
                global_pixels[pixel_sha].append({'manifest': str(path), 'row_indices': [row['row_index'] for row in locations]})
            duplicates_path = output / f'{index:02d}-{path.parent.name}-identity-findings.json'
            duplicates_path.write_text(json.dumps({'duplicate_sets': duplicate_sets, 'cross_split_sets': crossing,
                                                  'within_task_label_conflicts': conflicts}, indent=2) + '\n', encoding='utf-8')
            entry = {'manifest': str(path), 'manifest_sha256': sha, 'source_manifest_unchanged': digest(path) == sha,
                     'prior_byte_audit': str(proof.resolve()), 'prior_byte_audit_sha256': proof_sha,
                     'rows': len(jobs), 'statuses': dict(statuses), 'source_modes': dict(modes), 'formats': dict(formats),
                     'review_flags': dict(flags), 'pixel_duplicate_sets': len(duplicate_sets),
                     'cross_split_pixel_duplicate_sets': len(crossing),
                     'cross_split_sets_with_different_file_bytes': sum(item['distinct_file_sha256'] > 1 for item in crossing),
                     'within_task_label_conflict_sets': len(conflicts), 'failed_or_deferred_rows': rows_out,
                     'records_path': str(records_path.resolve()), 'records_sha256': digest(records_path),
                     'identity_findings_path': str(duplicates_path.resolve()), 'identity_findings_sha256': digest(duplicates_path)}
            report['manifests'].append(entry)
            (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            print(json.dumps({'event': 'manifest_complete', **{key: entry[key] for key in ('manifest', 'rows', 'statuses', 'cross_split_pixel_duplicate_sets', 'within_task_label_conflict_sets')}}), flush=True)
    finally:
        if pool:
            pool.shutdown(wait=True, cancel_futures=True)
    report['cross_manifest_pixel_identity'] = [{'training_rgb_sha256': sha, 'locations': locations}
        for sha, locations in global_pixels.items() if len(locations) > 1]
    report['summary'] = {
        'manifests': len(report['manifests']), 'rows': sum(entry['rows'] for entry in report['manifests']),
        'decoded': sum(entry['statuses'].get('DECODED', 0) for entry in report['manifests']),
        'failed_or_deferred': sum(len(entry['failed_or_deferred_rows']) for entry in report['manifests']),
        'source_manifests_unchanged': all(entry['source_manifest_unchanged'] for entry in report['manifests']),
        'cross_split_pixel_duplicate_sets': sum(entry['cross_split_pixel_duplicate_sets'] for entry in report['manifests']),
        'within_task_label_conflict_sets': sum(entry['within_task_label_conflict_sets'] for entry in report['manifests']),
        'cross_manifest_pixel_identity_sets': len(report['cross_manifest_pixel_identity']),
    }
    (output / 'report.json').write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', action='append', type=Path, required=True)
    parser.add_argument('--byte-audit', action='append', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--max-pixels', type=int, default=32_000_000)
    parser.add_argument('--max-file-mib', type=int, default=64)
    args = parser.parse_args()
    result = audit(args.manifest, args.byte_audit, args.output, workers=args.workers,
                   max_pixels=args.max_pixels, max_file_bytes=args.max_file_mib * 1024**2)
    print(json.dumps(result['summary']))
    return int(result['summary']['failed_or_deferred'] > 0 or not result['summary']['source_manifests_unchanged'])


if __name__ == '__main__':
    raise SystemExit(main())
