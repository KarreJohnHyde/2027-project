"""Strict detector references and source-bound image/annotation integrity receipts."""
from __future__ import annotations

from collections import Counter, defaultdict
import argparse
import json
import math
from pathlib import Path

from PIL import Image

from scripts.audit_classifier_pixels import PIXEL_CONTRACT, scan_one
from ml_training.common import ROOT, read_samples, sha256_file


def check_manifest(rows):
    seen = {key: {} for key in ('entry', 'path', 'group_id', 'patient_id', 'subject_cluster', 'study_id', 'session_id', 'sha256', 'image_sha256')}
    entries = set(); coco_ids = set()
    for row in rows:
        if row.get('split') not in {'train', 'val', 'test'} or any(not row.get(key) for key in ('entry', 'path', 'group_id')):
            raise ValueError('COMPLETE_DETECTOR_SPLIT_IDENTITIES_REQUIRED')
        if row['entry'] in entries: raise ValueError('DUPLICATE_DETECTOR_MANIFEST_ENTRY')
        entries.add(row['entry'])
        if row.get('annotation_file'):
            identity = (str(Path(row['annotation_file']).resolve()).casefold(), str(row.get('image_id')))
            if not row.get('image_id') or identity in coco_ids: raise ValueError('UNIQUE_COCO_MANIFEST_IMAGE_REFERENCE_REQUIRED')
            coco_ids.add(identity)
        for key, values in seen.items():
            value = row.get(key)
            if not value: continue
            value = str(Path(value).resolve()).casefold() if key == 'path' else str(value)
            if values.setdefault(value, row['split']) != row['split']: raise ValueError('CROSS_SPLIT_DETECTOR_IDENTITY:' + key)
        if not row.get('annotation_file') and not row.get('label_file'):
            raise ValueError('EXPLICIT_DETECTOR_ANNOTATION_PATH_REQUIRED')


def annotation_paths(rows):
    return sorted({Path(row.get('annotation_file') or row['label_file']).resolve() for row in rows})


def audit_content(rows, manifest: Path, output: Path, *, allow_recorded_overlap=False):
    """Read all image pixels for integrity, hash annotations without parsing test labels."""
    before_manifest = sha256_file(manifest)
    metadata_findings = []
    try: check_manifest(rows)
    except ValueError as exc:
        if not allow_recorded_overlap or not str(exc).startswith('CROSS_SPLIT_DETECTOR_IDENTITY:'): raise
        metadata_findings.append(str(exc))
    output.mkdir(exist_ok=False)
    records = []; pixels = defaultdict(set)
    for index, row in enumerate(rows):
        path = Path(row['path']).resolve()
        record = scan_one({'row_index': index, 'entry': row['entry'], 'path': str(path), 'split': row['split'],
                           'group_id': row['group_id'], 'label': '', 'expected_sha256': sha256_file(path),
                           'max_pixels': 32_000_000, 'max_file_bytes': 64 * 1024**2})
        records.append(record)
        if record['status'] == 'DECODED': pixels[record['training_rgb_sha256']].add(row['split'])
        if (index + 1) % 250 == 0:
            print(json.dumps({'event': 'detector_integrity_progress', 'manifest': str(manifest), 'processed': index + 1, 'rows': len(rows)}), flush=True)
    annotations = [{'path': str(path), 'sha256': sha256_file(path)} for path in annotation_paths(rows)]
    receipt = {'schema_version': 'medtwin.detector-content-audit.v1', 'manifest': str(manifest.resolve()),
               'manifest_sha256': before_manifest, 'pixel_contract': PIXEL_CONTRACT, 'metadata_findings': metadata_findings,
               'records': records, 'annotation_files': annotations, 'statuses': dict(Counter(row['status'] for row in records)),
               'cross_split_pixel_duplicate_sets': sum(len(splits) > 1 for splits in pixels.values()),
               'source_code_sha256': sha256_file(Path(__file__)), 'shared_pixel_auditor_sha256': sha256_file(Path(__import__('scripts.audit_classifier_pixels', fromlist=['x']).__file__)),
               'annotation_semantics_reviewed': False, 'clinical_validation': False, 'models_trained': 0}
    if sha256_file(manifest) != before_manifest: raise ValueError('DETECTOR_MANIFEST_CHANGED_DURING_AUDIT')
    with (output / 'content-audit.json').open('x', encoding='utf-8') as handle: json.dump(receipt, handle, indent=2, allow_nan=False); handle.write('\n')
    return receipt


def verify_content(receipt_path: Path, rows, manifest: Path, *, current_bytes):
    check_manifest(rows)
    data = json.loads(receipt_path.read_text(encoding='utf-8'))
    if (data.get('schema_version') != 'medtwin.detector-content-audit.v1' or data.get('pixel_contract') != PIXEL_CONTRACT
            or Path(data['manifest']).resolve() != manifest.resolve() or data['manifest_sha256'] != sha256_file(manifest)
            or data.get('statuses') != {'DECODED': len(rows)} or len(data['records']) != len(rows)):
        raise ValueError('COMPLETE_BOUND_DETECTOR_CONTENT_AUDIT_REQUIRED')
    pixels = defaultdict(set)
    for index, (row, record) in enumerate(zip(rows, data['records'])):
        if (record.get('row_index') != index or record.get('status') != 'DECODED'
                or any(row[key] != record.get(key) for key in ('entry', 'split', 'group_id'))
                or Path(record['path']).resolve() != Path(row['path']).resolve()):
            raise ValueError('DETECTOR_CONTENT_ROW_IDENTITY_MISMATCH')
        if current_bytes and sha256_file(Path(row['path'])) != record['source_sha256']: raise ValueError('DETECTOR_IMAGE_CHANGED_AFTER_AUDIT')
        pixels[record['training_rgb_sha256']].add(row['split'])
    if any(len(splits) > 1 for splits in pixels.values()): raise ValueError('CROSS_SPLIT_DETECTOR_PIXEL_COPIES_REQUIRE_CURATION')
    expected_paths = {str(path) for path in annotation_paths(rows)}
    if len(data['annotation_files']) != len(expected_paths) or {row['path'] for row in data['annotation_files']} != expected_paths:
        raise ValueError('COMPLETE_DETECTOR_ANNOTATION_BINDING_REQUIRED')
    for item in data['annotation_files']:
        if sha256_file(Path(item['path'])) != item['sha256']: raise ValueError('DETECTOR_ANNOTATIONS_CHANGED_AFTER_AUDIT')
    return {'path': str(receipt_path.resolve()), 'sha256': sha256_file(receipt_path), 'rows': len(rows),
            'current_image_bytes_rechecked': current_bytes, 'test_annotations_parsed': False}


def strict_targets(rows, label_format, category=None, yolo_classes=None):
    """Development rows only: reject malformed references instead of clipping/dropping."""
    if label_format not in {'COCO', 'YOLO'}: raise ValueError('SUPPORTED_DETECTOR_LABEL_FORMAT_REQUIRED')
    if any(row['split'] not in {'train', 'val'} for row in rows): raise ValueError('ONLY_DEVELOPMENT_TARGETS_MAY_BE_PARSED')
    documents = {}; selected_ids = defaultdict(set)
    for row in rows:
        if label_format == 'COCO': selected_ids[row['annotation_file']].add(int(row['image_id']))
    items = []
    for row in rows:
        with Image.open(row['path']) as image: width, height = image.size
        boxes = []
        if label_format == 'COCO':
            path = row['annotation_file']
            if path not in documents:
                data = json.loads(Path(path).read_text(encoding='utf-8'))
                categories = {item['id']: item['name'] for item in data['categories']}
                if len(categories) != len(data['categories']): raise ValueError('UNIQUE_COCO_CATEGORY_IDS_REQUIRED')
                if category is not None and list(categories.values()).count(category) != 1: raise ValueError('EXACT_COCO_CATEGORY_REQUIRED')
                images = {item['id']: item for item in data['images']}
                if len(images) != len(data['images']): raise ValueError('UNIQUE_COCO_IMAGE_IDS_REQUIRED')
                per_image = defaultdict(list); seen_annotations = set()
                for annotation in data['annotations']:
                    # Discard protected/test image roles before interpreting any target values.
                    if annotation.get('image_id') not in selected_ids[path]: continue
                    # A record listed twice for one image would double-count its box, so (image, id) must be unique.
                    # Ids alone need not be: ARCADE's stenosis train.json joins two annotation batches whose ids
                    # both start at 1, on disjoint images (audited 2 Dec 2026).
                    key = (annotation['image_id'], annotation['id'])
                    if key in seen_annotations: raise ValueError('UNIQUE_SELECTED_COCO_ANNOTATION_IDS_REQUIRED')
                    seen_annotations.add(key)
                    if annotation.get('iscrowd', 0) or annotation.get('ignore', 0): raise ValueError('CROWD_OR_IGNORED_REFERENCE_PROTOCOL_REQUIRED')
                    if annotation['category_id'] not in categories: raise ValueError('COCO_CATEGORY_REFERENCE_MISSING')
                    if category is None or categories[annotation['category_id']] == category:
                        bbox = annotation['bbox']
                        if len(bbox) != 4 or any(type(v) not in {int, float} or not math.isfinite(v) for v in bbox): raise ValueError('FINITE_COCO_BOX_REQUIRED')
                        x, y, w, h = bbox
                        per_image[annotation['image_id']].append([x, y, x + w, y + h])
                documents[path] = (images, per_image)
            images, per_image = documents[path]
            metadata = images.get(int(row['image_id']))
            if not metadata or (metadata['width'], metadata['height']) != (width, height): raise ValueError('COCO_IMAGE_DIMENSIONS_OR_ID_MISMATCH')
            if Path(metadata['file_name']).name != Path(row['path']).name: raise ValueError('COCO_IMAGE_FILENAME_MISMATCH')
            boxes = per_image[int(row['image_id'])]
        else:
            path = row.get('label_file')
            if not path or not Path(path).is_file(): raise ValueError('EXPLICIT_YOLO_LABEL_FILE_REQUIRED_EMPTY_FILE_MAY_DECLARE_NEGATIVE')
            for line in Path(path).read_text(encoding='utf-8').splitlines():
                if not line.strip(): continue
                try: values = [float(value) for value in line.split()]
                except ValueError as exc: raise ValueError('NUMERIC_YOLO_REFERENCE_REQUIRED') from exc
                if not values or not all(math.isfinite(v) for v in values) or values[0] < 0 or not values[0].is_integer(): raise ValueError('FINITE_INTEGER_YOLO_CLASS_REQUIRED')
                if len(values) == 5:
                    _, cx, cy, w, h = values; normalized = [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
                elif len(values) >= 7 and len(values) % 2 == 1:
                    xs, ys = values[1::2], values[2::2]
                    if any(not 0 <= v <= 1 for v in values[1:]): raise ValueError('YOLO_POLYGON_OUTSIDE_IMAGE')
                    normalized = [min(xs), min(ys), max(xs), max(ys)]
                else: raise ValueError('YOLO_BOX_OR_POLYGON_ARITY_REQUIRED')
                x1, y1, x2, y2 = normalized
                if not (0 <= x1 < x2 <= 1 and 0 <= y1 < y2 <= 1): raise ValueError('POSITIVE_IN_BOUNDS_YOLO_REFERENCE_REQUIRED')
                if yolo_classes is None or int(values[0]) in yolo_classes: boxes.append([x1 * width, y1 * height, x2 * width, y2 * height])
        if any(not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height) for x1, y1, x2, y2 in boxes):
            raise ValueError('POSITIVE_IN_BOUNDS_DETECTOR_REFERENCE_REQUIRED_NO_SILENT_CLIPPING')
        items.append({**row, 'width': width, 'height': height, 'boxes': boxes})
    return items


def main(argv=None):
    parser = argparse.ArgumentParser(description='Read-only detector image and annotation-byte audit; no fitting or label adjudication')
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--allow-recorded-overlap', action='store_true', help='Document known metadata overlaps during audit; fitting still refuses them')
    args = parser.parse_args(argv)
    output = args.output.resolve()
    if not output.is_relative_to((ROOT / 'artifacts').resolve()) or output.is_relative_to((ROOT / 'artifacts/training').resolve()):
        raise ValueError('PRIVATE_DETECTOR_AUDIT_OUTPUT_REQUIRED')
    result = audit_content(read_samples(args.manifest), args.manifest, output, allow_recorded_overlap=args.allow_recorded_overlap)
    print(json.dumps({'rows': len(result['records']), 'statuses': result['statuses'], 'metadata_findings': result['metadata_findings'],
                      'cross_split_pixel_duplicate_sets': result['cross_split_pixel_duplicate_sets'], 'annotation_files_hashed': len(result['annotation_files'])}), flush=True)
    return 0


if __name__ == '__main__': raise SystemExit(main())
