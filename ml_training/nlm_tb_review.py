"""Read-only NLM TB source, annotation and development reader-agreement review.

This command does not train a model, replace labels, adjudicate readers, or
declare the existing cohort independent of development. Test cases are excluded
from reader-agreement statistics and the proposed development review queue.
"""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path
import re

import numpy as np
from PIL import Image, ImageFile

ROOT = Path(__file__).resolve().parents[1]
NAME = re.compile(r'^(CHNCXR|MCUCXR)_(\d{4})_([01])\.png$')


def digest(path):
    result = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b''): result.update(block)
    return result.hexdigest()


def geometry_review(shape: dict, width: int, height: int) -> list[str]:
    """Flag invalid geometry without clipping it or inventing lesion areas."""
    name = shape.get('name'); flags = []
    if name in {'polygon', 'polyline'}:
        xs, ys = shape.get('all_points_x', []), shape.get('all_points_y', [])
        if len(xs) != len(ys) or len(xs) < (3 if name == 'polygon' else 2): return ['INVALID_VERTEX_COUNT']
        points = list(zip(xs, ys))
    elif name == 'point':
        # The publisher VIA exports encode point coordinates as singleton arrays.
        scalar = lambda value: value[0] if isinstance(value, list) and len(value) == 1 else value
        points = [(scalar(shape.get('cx')), scalar(shape.get('cy')))]
    elif name == 'circle':
        x, y, radius = shape.get('cx'), shape.get('cy'), shape.get('r')
        if any(type(value) not in {int, float} or not math.isfinite(value) for value in (x, y, radius)) or radius <= 0:
            return ['INVALID_CIRCLE']
        points = [(x - radius, y - radius), (x + radius, y + radius)]
    else: return ['UNSUPPORTED_SHAPE:' + str(name)]
    if any(type(value) not in {int, float} or not math.isfinite(value) for point in points for value in point):
        return ['NONFINITE_OR_NONNUMERIC_COORDINATE']
    if any(not 0 <= x < width or not 0 <= y < height for x, y in points): flags.append('COORDINATE_OUTSIDE_IMAGE')
    if name == 'polygon':
        area2 = sum(x * points[(i + 1) % len(points)][1] - points[(i + 1) % len(points)][0] * y for i, (x, y) in enumerate(points))
        if len(set(points)) < 3 or abs(area2) == 0: flags.append('DEGENERATE_POLYGON')
    return flags


def agreement(first: set[str], second: set[str], cases: list[str]) -> dict:
    """Symmetric agreement: neither radiologist is designated ground truth."""
    both = sum(case in first and case in second for case in cases)
    only_a = sum(case in first and case not in second for case in cases)
    only_b = sum(case in second and case not in first for case in cases)
    absent = len(cases) - both - only_a - only_b
    n = len(cases)
    observed = (both + absent) / n if n else None
    expected = (((both + only_a) * (both + only_b) + (only_b + absent) * (only_a + absent)) / n**2) if n else None
    denominator = 2 * both + only_a + only_b
    return {'n': n, 'both_present': both, 'reader_1_only': only_a, 'reader_2_only': only_b, 'both_absent': absent,
            'raw_agreement': observed, 'positive_agreement_dice': 2 * both / denominator if denominator else None,
            'cohen_kappa': (observed - expected) / (1 - expected) if expected is not None and expected < 1 else None}


def development_agreement(first: dict, second: dict, rows: list[dict], patterns: list[str], *, rounds=500, seed=20261118) -> dict:
    if rounds < 1 or len(set(patterns)) != len(patterns): raise ValueError('POSITIVE_ROUNDS_AND_UNIQUE_PATTERNS_REQUIRED')
    bindings = {}
    for row in rows:
        if row.get('split') not in {'train', 'val', 'test'} or not row.get('case'): raise ValueError('COMPLETE_CASE_SPLIT_BINDING_REQUIRED')
        filename = Path(row['path']).name
        if filename in bindings or any(value['case'] == row['case'] for value in bindings.values()):
            raise ValueError('UNIQUE_IMAGE_AND_CASE_BINDING_REQUIRED')
        bindings[filename] = row
    if set(first) != set(second) or not set(first) <= set(bindings): raise ValueError('MATCHED_READERS_AND_SOURCE_CASES_REQUIRED')
    # Filter roles before inspecting any region labels for agreement.
    cases = sorted(name for name in first if bindings[name]['split'] in {'train', 'val'})
    if not cases: raise ValueError('NONEMPTY_DEVELOPMENT_CASES_REQUIRED')
    declared = set(patterns)
    def presence(reader):
        result = {pattern: set() for pattern in patterns}
        for name in cases:
            for region in reader[name]['regions']:
                attrs = region['region_attributes']
                if len(attrs) != 1 or not set(attrs) <= declared: raise ValueError('SINGLE_DECLARED_ABNORMALITY_REQUIRED')
                result[next(iter(attrs))].add(name)
        return result
    a, b = presence(first), presence(second)
    rng = np.random.default_rng(seed)
    indices = rng.integers(0, len(cases), size=(rounds, len(cases)))
    metrics = []
    for pattern in patterns:
        point = agreement(a[pattern], b[pattern], cases)
        values = [agreement(a[pattern], b[pattern], [cases[i] for i in sample]) for sample in indices]
        intervals = {}
        for key in ('raw_agreement', 'positive_agreement_dice', 'cohen_kappa'):
            defined = [value[key] for value in values if value[key] is not None]
            status = 'COMPUTED_APPROXIMATE_PERCENTILE_BOOTSTRAP' if point[key] is not None and len(defined) >= math.ceil(.9 * rounds) else 'WITHHELD_TOO_MANY_UNDEFINED_RESAMPLES'
            intervals[key] = {'status': status, 'defined_resamples': len(defined), 'rounds': rounds, 'unit': 'publisher case key',
                              'low': float(np.quantile(defined, .025)) if status.startswith('COMPUTED') else None,
                              'high': float(np.quantile(defined, .975)) if status.startswith('COMPUTED') else None}
        metrics.append({'pattern': pattern, **point, 'confidence_intervals_95': intervals})
    queue = []
    for name in cases:
        differences = [pattern for pattern in patterns if (name in a[pattern]) != (name in b[pattern])]
        if differences: queue.append({'entry': bindings[name]['entry'], 'case': bindings[name]['case'], 'split': bindings[name]['split'],
                                     'discordant_patterns': differences, 'reviewer': None, 'adjudicated_labels': None, 'status': 'UNREVIEWED'})
    return {'development_cases': len(cases), 'test_cases_excluded': sum(bindings[name]['split'] == 'test' for name in first),
            'patterns': metrics, 'review_queue': queue, 'model_performance': False, 'reference_reader': None,
            'independent_external_cohort': False, 'notice': 'Presence agreement on existing development cases only. No reader was adjudicated as truth; point/line regions are not area segmentations.'}


def scan_mask(job):
    path, expected_sha, width, height, role, shape = job
    result = {'path': str(path), 'role': role, 'annotation_shape': shape}
    try:
        if path.stat().st_size > 64 * 1024**2: raise ValueError('MASK_FILE_SIZE_LIMIT')
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_sha: raise ValueError('MASK_SOURCE_CHANGED_AFTER_LISTING_AUDIT')
        if ImageFile.LOAD_TRUNCATED_IMAGES: raise ValueError('STRICT_PIL_DECODER_REQUIRED')
        with Image.open(io.BytesIO(raw)) as image:
            if image.size != (width, height) or width * height > 32_000_000: raise ValueError('MASK_IMAGE_DIMENSIONS_MISMATCH')
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            histogram = image.histogram()
            result.update(status='DECODED', width=width, height=height, mode=image.mode,
                          frames=int(getattr(image, 'n_frames', 1)), nonzero_pixels=width * height - histogram[0] if image.mode in {'1', 'L'} else None,
                          binary_foreground_mask=image.mode in {'1', 'L'} and all(count == 0 for count in histogram[1:255]))
            if result['nonzero_pixels'] == 0: result['review_flag'] = 'EMPTY_MASK'
            elif not result['binary_foreground_mask']: result['review_flag'] = 'NONSTANDARD_MASK_REPRESENTATION'
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError) as exc:
        result.update(status='FAILED', error=str(exc))
    return result


def review(source: Path, manifest: Path, pixel_audit: Path, output: Path, *, workers=2, rounds=500):
    if workers not in {1, 2}: raise ValueError('ONE_OR_TWO_MASK_WORKERS_REQUIRED')
    source, manifest, output = source.resolve(), manifest.resolve(), output.resolve()
    if not output.is_relative_to((ROOT / 'artifacts').resolve()) or output.is_relative_to((ROOT / 'artifacts/training').resolve()):
        raise ValueError('PRIVATE_REVIEW_ARTIFACT_OUTPUT_REQUIRED')
    output.mkdir(parents=True, exist_ok=False)
    tasks_path = ROOT / 'dataset_registry/tasks.json'
    tasks = json.loads(tasks_path.read_text(encoding='utf-8'))
    dataset = next(row for row in tasks['datasets'] if row['id'] == 'nlm-tb-cxr')
    task = next(row for row in dataset['tasks'] if row['task_id'] == 'nlm-tb-cxr-classification')
    if Path(dataset['location']).resolve() != source or Path(task['preparation']['sample_manifest']).resolve() != manifest:
        raise ValueError('CANONICAL_NLM_SOURCE_BINDING_REQUIRED')
    originals = {str(path): digest(path) for path in (tasks_path, ROOT / 'model_registry/models.json', ROOT / 'rights_registry/resources.json', manifest, source / 'manifest.json')}
    with manifest.open(newline='', encoding='utf-8') as handle: rows = list(csv.DictReader(handle))
    audit = json.loads(pixel_audit.read_text(encoding='utf-8'))
    pixel = next(row for row in audit['manifests'] if Path(row['manifest']).resolve() == manifest)
    if pixel['manifest_sha256'] != digest(manifest) or pixel['statuses'] != {'DECODED': len(rows)} or digest(Path(pixel['records_path'])) != pixel['records_sha256']:
        raise ValueError('COMPLETE_BOUND_NLM_PIXEL_AUDIT_REQUIRED')
    image_records = [json.loads(line) for line in Path(pixel['records_path']).read_text(encoding='utf-8').splitlines()]
    images = {Path(row['path']).name: row for row in image_records}
    if len(images) != len(rows): raise ValueError('UNIQUE_SOURCE_IMAGE_NAMES_REQUIRED')
    listing = json.loads((source / 'manifest.json').read_text(encoding='utf-8'))
    receipts, seen, failures = {}, set(), []
    with (output / 'publisher-listing-checks.jsonl').open('x', encoding='utf-8') as handle:
        for entry in listing:
            path = (source / entry['path']).resolve()
            if not path.is_relative_to(source) or path in seen: raise ValueError('UNIQUE_CONTAINED_PUBLISHER_PATH_REQUIRED')
            seen.add(path); record = {'path': str(path), 'listed_bytes': entry['size'], 'listing_etag': entry['etag']}
            try:
                before = path.stat(); md5, sha = hashlib.md5(), hashlib.sha256()
                with path.open('rb') as data:
                    for block in iter(lambda: data.read(1024 * 1024), b''): md5.update(block); sha.update(block)
                after = path.stat()
                if (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns): raise ValueError('SOURCE_CHANGED_DURING_READ')
                record.update(bytes=after.st_size, sha256=sha.hexdigest(), local_md5=md5.hexdigest())
                if not re.fullmatch('[0-9a-f]{32}', entry['etag']): raise ValueError('LISTING_ETAG_NOT_SINGLE_MD5_SHAPED')
                if after.st_size != entry['size'] or md5.hexdigest() != entry['etag']: raise ValueError('LOCAL_BYTES_DO_NOT_MATCH_MIRROR_LISTING')
                record['status'] = 'MATCHES_LOCAL_MIRROR_LISTING'
            except (OSError, ValueError) as exc: record.update(status='FAILED', error=str(exc)); failures.append(record)
            receipts[path] = record
            handle.write(json.dumps(record) + '\n')
    binding_issues, cases, note_paths = [], {}, []
    for row in rows:
        path = Path(row['path']).resolve()
        match = NAME.fullmatch(path.name)
        if not path.is_relative_to(source) or not match or path not in receipts: raise ValueError('LISTED_SOURCE_RADIOGRAPH_REQUIRED')
        site = 'shenzhen' if match[1] == 'CHNCXR' else 'montgomery'
        case = site + '-' + match[2]
        if case in cases: binding_issues.append({'case': case, 'issue': 'REPEATED_FILENAME_CASE_ID'})
        cases[case] = row['split']
        if row['site'] != site or row['case'] != case or row['label'] != ('normal' if match[3] == '0' else 'tuberculosis'):
            binding_issues.append({'entry': row['entry'], 'issue': 'FILENAME_METADATA_OR_LABEL_MISMATCH'})
        pixel_record = images[path.name]
        if receipts[path].get('sha256') != pixel_record['source_sha256']: binding_issues.append({'entry': row['entry'], 'issue': 'SOURCE_CHANGED_AFTER_PIXEL_AUDIT'})
        note = path.parent.parent / 'ClinicalReadings' / (path.stem + '.txt')
        if note not in receipts or receipts[note]['status'] != 'MATCHES_LOCAL_MIRROR_LISTING': binding_issues.append({'entry': row['entry'], 'issue': 'SOURCE_CLINICAL_READING_MISSING_OR_CHANGED'})
        else: note_paths.append(str(note))
    readers, summaries, mask_jobs = [], [], []
    schema_patterns = None
    for folder in ('Annotations', 'Annotations-2'):
        base = source / 'Shenzhen-Hospital-CXR-Set' / folder
        aggregate = next((base / 'Annotations_json').glob('*AllinOne*.json'))
        payload = json.loads(aggregate.read_text(encoding='utf-8-sig'))
        reader = {}; shape_counts, attr_values = Counter(), Counter()
        issues, unrepresented, expected_masks = [], [], set()
        with next(base.glob('*.csv')).open(encoding='utf-8-sig', newline='') as handle:
            table = csv.DictReader(handle); patterns = table.fieldnames[1:]; table_rows = list(table)
        if schema_patterns is None: schema_patterns = patterns
        if schema_patterns != patterns: raise ValueError('MATCHED_READER_PATTERN_ONTOLOGY_REQUIRED')
        counts_by_file = {row['imagename']: row for row in table_rows}
        if len(counts_by_file) != len(table_rows): raise ValueError('UNIQUE_READER_STATISTICS_KEYS_REQUIRED')
        for key, item in payload.items():
            name = item['filename']
            if name in reader or name not in images: raise ValueError('UNIQUE_ANNOTATED_SOURCE_IMAGE_REQUIRED')
            reader[name] = item
            image = images[name]
            if item['size'] != image['bytes']: issues.append({'image': name, 'issue': 'ANNOTATION_SOURCE_SIZE_MISMATCH'})
            separate = base / 'Annotations_json/SeparateFiles' / (Path(name).stem + '.json')
            if json.loads(separate.read_text(encoding='utf-8-sig')) != {key: item}: issues.append({'image': name, 'issue': 'AGGREGATE_SEPARATE_JSON_MISMATCH'})
            counts = Counter()
            for number, region in enumerate(item['regions'], 1):
                shape = region['shape_attributes']; kind = shape.get('name'); shape_counts[kind] += 1
                attrs = region['region_attributes']; attr_values.update(map(str, attrs.values()))
                if len(attrs) != 1 or not set(attrs) <= set(patterns): raise ValueError('SINGLE_DECLARED_READER_PATTERN_REQUIRED')
                pattern = next(iter(attrs)); counts[pattern] += 1
                for flag in geometry_review(shape, image['width'], image['height']): issues.append({'image': name, 'region': number, 'issue': flag})
                mask = base / 'masks' / f'{Path(name).stem}_{pattern}_{number}.png'
                if mask.exists():
                    expected_masks.add(mask.resolve())
                    mask_jobs.append((mask, receipts[mask.resolve()]['sha256'], image['width'], image['height'], folder, kind))
                else: unrepresented.append({'image': name, 'region': number, 'shape': kind, 'missing_polygon_mask': kind == 'polygon'})
            if name not in counts_by_file: issues.append({'image': name, 'issue': 'STATISTICS_ROW_MISSING'})
            else:
                for pattern in patterns:
                    try: expected = int(counts_by_file[name][pattern])
                    except (ValueError, TypeError): expected = -1
                    if counts[pattern] != expected: issues.append({'image': name, 'pattern': pattern, 'issue': 'CSV_JSON_REGION_COUNT_MISMATCH', 'json': counts[pattern], 'csv': expected})
        actual_masks = {p.resolve() for p in (base / 'masks').glob('*.png')}
        # Decode every delivered mask even when its instance ordinal does not
        # match the aggregate JSON order. Do not guess a geometry reassignment.
        for path in sorted(actual_masks - expected_masks):
            match = re.match(r'^(CHNCXR_\d{4}_[01])_', path.name)
            if not match or match[1] + '.png' not in images: raise ValueError('UNMATCHED_MASK_SOURCE_IMAGE_UNKNOWN')
            image = images[match[1] + '.png']
            mask_jobs.append((path, receipts[path]['sha256'], image['width'], image['height'], folder, 'UNBOUND_JSON_INSTANCE_ORDINAL'))
        summaries.append({'folder': str(base), 'annotation_json': str(aggregate), 'annotation_json_sha256': digest(aggregate), 'cases': len(reader),
                          'regions_by_shape': dict(shape_counts), 'attribute_values': dict(attr_values), 'structural_issues': issues,
                          'regions_without_mask': unrepresented, 'unmatched_mask_paths': [str(p) for p in sorted(actual_masks - expected_masks)],
                          'area_reference_notice': 'Points and polylines are location/line references. Their existence or rasterization does not make them adjudicated lesion-area ground truth.'})
        readers.append(reader)
    mont = source / 'Montgomery-County-CXR-Set/MontgomerySet/ManualMask'
    montgomery_mask_coverage = {}
    expected_mont_names = {name for name in images if name.startswith('MCUCXR_')}
    for side in ('leftMask', 'rightMask'):
        actual_names = {p.name for p in (mont / side).glob('*.png')}
        montgomery_mask_coverage[side] = {'matched_image_names': len(actual_names & expected_mont_names),
            'missing_image_names': sorted(expected_mont_names - actual_names), 'unmatched_mask_names': sorted(actual_names - expected_mont_names)}
        for path in sorted((mont / side).glob('*.png')):
            image = images[path.name]
            mask_jobs.append((path, receipts[path.resolve()]['sha256'], image['width'], image['height'], 'montgomery-' + side, 'lung_area'))
    mask_statuses, mask_flags = Counter(), Counter()
    with ThreadPoolExecutor(max_workers=workers) as pool, (output / 'mask-review.jsonl').open('x', encoding='utf-8') as handle:
        for number, result in enumerate(pool.map(scan_mask, mask_jobs), 1):
            handle.write(json.dumps(result) + '\n'); mask_statuses[result['status']] += 1
            if result.get('review_flag'): mask_flags[result['review_flag']] += 1
            if number % 500 == 0: print(json.dumps({'event': 'annotation_mask_progress', 'processed': number, 'total': len(mask_jobs)}), flush=True)
    compared = development_agreement(*readers, rows, schema_patterns, rounds=rounds)
    with (output / 'development-reader-agreement.json').open('x', encoding='utf-8') as handle: json.dump(compared, handle, indent=2, allow_nan=False); handle.write('\n')
    with (output / 'clinical-reading-paths.json').open('x') as handle: json.dump({'files': note_paths, 'contents_parsed_or_used_for_fitting': False}, handle, indent=2)
    rights_path = ROOT / 'rights_registry/resources.json'
    rights = [row for row in json.loads(rights_path.read_text(encoding='utf-8'))['resources'] if row['resource_id'].startswith('nlm-tb-cxr:')]
    report = {'schema_version': 'medtwin.nlm-tb-source-review.v1', 'generated_at': datetime.now(timezone.utc).isoformat(),
              'code_sha256': digest(Path(__file__)), 'source_root': str(source), 'manifest': str(manifest), 'originals': originals,
              'pixel_audit': str(pixel_audit.resolve()), 'pixel_audit_sha256': digest(pixel_audit), 'radiographs': len(rows),
              'local_listing_files': len(listing), 'local_listing_bytes': sum(row['size'] for row in listing), 'listing_failures': failures,
              'listing_notice': 'Matches the existing local mirror listing ETags against local MD5; not a fresh remote publisher attestation.',
              'filename_case_keys': len(cases), 'case_identity_notice': 'Filename-derived publisher case keys only; longitudinal patient identity is not independently established.',
              'filename_or_label_binding_issues': binding_issues, 'paired_clinical_readings': len(note_paths), 'readers': summaries,
              'mask_files_reviewed': len(mask_jobs), 'mask_statuses': dict(mask_statuses), 'mask_review_flags': dict(mask_flags),
              'montgomery_mask_coverage': montgomery_mask_coverage,
              'development_reader_cases': compared['development_cases'], 'reader_test_cases_excluded': compared['test_cases_excluded'],
              'development_cases_queued_for_review': len(compared['review_queue']), 'existing_resource_rights': rights,
              'new_rights_approvals': 0, 'training_experiments': 0, 'test_model_predictions': 0, 'models_promoted': 0,
              'clinically_qualified': False, 'originals_preserved': all(digest(Path(path)) == value for path, value in originals.items())}
    if not report['originals_preserved']: raise ValueError('SOURCE_OR_REGISTRY_CHANGED_DURING_REVIEW')
    with (output / 'report.json').open('x', encoding='utf-8') as handle: json.dump(report, handle, indent=2, allow_nan=False); handle.write('\n')
    print(json.dumps({key: report[key] for key in ('radiographs', 'local_listing_files', 'listing_failures', 'mask_files_reviewed', 'mask_statuses', 'mask_review_flags', 'development_reader_cases', 'reader_test_cases_excluded', 'development_cases_queued_for_review')}), flush=True)
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('source-root', 'manifest', 'pixel-audit', 'output'): parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--bootstrap', type=int, default=500)
    args = parser.parse_args(argv)
    review(args.source_root, args.manifest, args.pixel_audit, args.output, workers=args.workers, rounds=args.bootstrap)
    return 0


if __name__ == '__main__': raise SystemExit(main())
