"""Strict source-bound MIT-BIH review and patient-separated beat development."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path, PurePosixPath
import zipfile

import numpy as np

from ml_training import mitbih
from ml_training.common import sha256_file
from ml_training.replacement_cpu import assert_patient_disjoint, patient_key

SCHEMA = 'medtwin.mitbih-source-audit.v1'


def strict_annotations(data: bytes, samples: int):
    if len(data) % 2: raise ValueError('EVEN_ANNOTATION_BYTE_COUNT_REQUIRED')
    words = np.frombuffer(data, dtype='<u2')
    index, time, ended = 0, 0, False
    result = []
    while index < len(words):
        word = int(words[index]); index += 1
        code, value = word >> 10, word & 1023
        if word == 0:
            if np.any(words[index:] != 0): raise ValueError('NONZERO_BYTES_AFTER_ANNOTATION_TERMINATOR')
            ended = True; break
        if code == 59:
            if value != 0 or index + 2 > len(words): raise ValueError('COMPLETE_SKIP_INTERVAL_REQUIRED')
            delta = (int(words[index]) << 16) | int(words[index + 1]); index += 2
            if delta >= 2**31: delta -= 2**32
            time += delta
            if time < 0 or time >= samples: raise ValueError('SKIP_INTERVAL_OUTSIDE_RECORD')
        elif code == 63:
            if not result or index + (value + 1) // 2 > len(words): raise ValueError('COMPLETE_ATTACHED_AUX_REQUIRED')
            index += (value + 1) // 2
        elif code in {60, 61, 62}:
            if not result: raise ValueError('ANNOTATION_MODIFIER_REQUIRES_PREVIOUS_ANNOTATION')
        else:
            if not 1 <= code <= 58: raise ValueError('VALID_ANNOTATION_CODE_REQUIRED')
            time += value
            if time < 0 or time >= samples or (result and time < result[-1][0]): raise ValueError('ORDERED_IN_RECORD_ANNOTATIONS_REQUIRED')
            result.append((time, code))
    if not ended or not result: raise ValueError('TERMINATED_NONEMPTY_ANNOTATIONS_REQUIRED')
    peaks = [time for time, code in result if code in mitbih.AAMI or code in (12, 13, 38)]
    if any(b <= a for a, b in zip(peaks, peaks[1:])): raise ValueError('STRICTLY_INCREASING_REFERENCE_BEATS_REQUIRED')
    return result


def verified_archive(path: Path):
    receipt_path = path.with_name(path.name + '.receipt.json')
    receipt = json.loads(receipt_path.read_text(encoding='utf-8'))
    digest = sha256_file(path)
    if receipt.get('sha256') != digest or receipt.get('bytes') != path.stat().st_size:
        raise ValueError('MITBIH_ARCHIVE_RECEIPT_MISMATCH')
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        if len(names) != len(set(names)) or any(PurePosixPath(name).is_absolute() or '..' in PurePosixPath(name).parts or '\\' in name for name in names):
            raise ValueError('UNIQUE_CONTAINED_ARCHIVE_MEMBERS_REQUIRED')
        checksum_bytes = archive.read(mitbih.PREFIX + 'SHA256SUMS.txt')
        checksums = {}
        for line in checksum_bytes.decode('ascii').splitlines():
            if not line.strip(): continue
            value, name = line.split(maxsplit=1); name = name.lstrip('*')
            if len(value) != 64 or any(c not in '0123456789abcdef' for c in value) or name in checksums:
                raise ValueError('UNIQUE_PUBLISHER_CHECKSUMS_REQUIRED')
            checksums[name] = value
        source_records = [int(line) for line in archive.read(mitbih.PREFIX + 'RECORDS').decode('ascii').splitlines() if line.strip()]
        if len(source_records) != len(set(source_records)): raise ValueError('UNIQUE_SOURCE_RECORDS_REQUIRED')
    return {'archive_path': str(path.resolve()), 'archive_sha256': digest, 'archive_bytes': path.stat().st_size,
        'receipt_sha256': sha256_file(receipt_path), 'receipt': receipt,
        'publisher_checksum_manifest_sha256': hashlib.sha256(checksum_bytes).hexdigest(), 'source_records': source_records}, checksums


def strict_record(archive: zipfile.ZipFile, number: int, checksums: dict):
    files = {}; contents = {}
    for suffix in ('.hea', '.dat', '.atr'):
        name = str(number) + suffix; value = archive.read(mitbih.PREFIX + name)
        digest = hashlib.sha256(value).hexdigest()
        if checksums.get(name) != digest: raise ValueError('MITBIH_PUBLISHER_MEMBER_HASH_MISMATCH')
        files[name] = {'sha256': digest, 'bytes': len(value)}; contents[suffix] = value
    text = contents['.hea'].decode('ascii')
    header = mitbih.read_header(text)
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith('#')]
    if (header['record'] != str(number) or header['frequency'] != 360 or header['signals'] != 2
            or len(header['leads']) != 2 or header['samples'] <= 0 or len(lines) != 3):
        raise ValueError('NATIVE_TWO_LEAD_360HZ_HEADER_REQUIRED')
    for line, lead in zip(lines[1:], header['leads']):
        gain_unit = line.split()[2].split('/')
        if (line.split()[0] != str(number) + '.dat' or '(' in line.split()[2] or lead['format'] != '212' or not np.isfinite(lead['gain']) or lead['gain'] <= 0
                or (len(gain_unit) > 1 and gain_unit[1].casefold() != 'mv')):
            raise ValueError('NATIVE_SHARED_212_MV_SIGNAL_REQUIRED')
    expected_bytes = header['samples'] * 3  # Exactly two packed samples per time point.
    if len(contents['.dat']) != expected_bytes: raise ValueError('EXACT_FORMAT_212_PAYLOAD_REQUIRED')
    digital = mitbih.read_212(contents['.dat'], 2, header['samples'])
    for column, lead in enumerate(header['leads']):
        if int(digital[0, column]) != lead['initial'] or int(digital[:, column].astype(np.int64).sum()) % 65536 != lead['checksum'] % 65536:
            raise ValueError('MITBIH_HEADER_SIGNAL_CHECKSUM_MISMATCH')
    annotations = strict_annotations(contents['.atr'], header['samples'])
    signal = None
    mlii = [i for i, lead in enumerate(header['leads']) if lead['name'] == 'MLII']
    if len(mlii) > 1: raise ValueError('UNIQUE_MLII_REQUIRED')
    if mlii:
        column = mlii[0]; lead = header['leads'][column]
        signal = (digital[:, column].astype(np.float32) - lead['baseline']) / lead['gain']
        if not np.isfinite(signal).all(): raise ValueError('FINITE_PHYSICAL_SIGNAL_REQUIRED')
    return {'signal': signal, 'frequency': 360., 'annotations': annotations, 'files': files, 'header': header,
        'physical_sha256': None if signal is None else hashlib.sha256(np.asarray(signal, dtype='<f4').tobytes()).hexdigest()}


def beat_rows(record, number):
    if record['signal'] is None: raise ValueError('MLII_REQUIRED_FOR_BEAT_ENDPOINT')
    peaks = [(time, code) for time, code in record['annotations'] if code in mitbih.AAMI or code in (12, 13, 38)]
    signal = record['signal']; rr = np.diff([time for time, _ in peaks]) / record['frequency']
    for index in range(1, len(peaks) - 1):
        time, code = peaks[index]
        if code not in mitbih.AAMI or time - mitbih.BEFORE < 0 or time + mitbih.AFTER > len(signal): continue
        local = float(rr[max(0, index - 10):index].mean())
        yield {'record': number, 'patient_id': patient_key(number), 'sample': int(time), 'annotation_code': code,
            'label': mitbih.AAMI[code], 'previous_rr_s': float(rr[index - 1]), 'next_rr_s': float(rr[index]),
            'prior_local_mean_rr_s': local,
            'physical_window_sha256': hashlib.sha256(np.asarray(signal[time-mitbih.BEFORE:time+mitbih.AFTER], dtype='<f4').tobytes()).hexdigest(),
            'constant_window': bool(np.ptp(signal[time-mitbih.BEFORE:time+mitbih.AFTER]) == 0)}


def audit_sources(path: Path, output: Path):
    identity, checksums = verified_archive(path)
    output.mkdir(parents=True, exist_ok=False)
    records = []; windows = defaultdict(list)
    manifest = output / 'source-beats.csv'
    with zipfile.ZipFile(path) as archive, manifest.open('x', newline='', encoding='utf-8') as handle:
        writer = None
        for number in identity['source_records']:
            record = strict_record(archive, number, checksums)
            selected = number in mitbih.DS1 + mitbih.DS2
            counts = Counter(); constant = 0
            if selected:
                for row in beat_rows(record, number):
                    row['historical_role'] = 'development' if number in mitbih.DS1 else 'test'
                    if writer is None: writer = csv.DictWriter(handle, fieldnames=list(row)); writer.writeheader()
                    writer.writerow(row); counts[row['label']] += 1; constant += row['constant_window']
                    windows[row['physical_window_sha256']].append({key: row[key] for key in ('record', 'patient_id', 'sample', 'label', 'historical_role')})
            records.append({'record': number, 'patient_id': patient_key(number), 'files': record['files'], 'samples': record['header']['samples'],
                'lead_names': [lead['name'] for lead in record['header']['leads']], 'physical_mlii_sha256': record['physical_sha256'],
                'annotations': len(record['annotations']), 'annotation_codes': dict(Counter(str(code) for _, code in record['annotations'])),
                'selected_for_endpoint': selected, 'class_counts': dict(counts), 'constant_beat_windows': constant})
    duplicates = [{'sha256': digest, 'records': rows, 'crosses_historical_development_test': len({row['historical_role'] for row in rows}) > 1,
                   'conflicting_labels': len({row['label'] for row in rows}) > 1} for digest, rows in windows.items() if len(rows) > 1]
    report = {'schema_version': SCHEMA, 'identity': identity, 'records': records, 'record_count': len(records),
        'source_files_verified': sum(len(row['files']) for row in records), 'source_beat_manifest': str(manifest.resolve()),
        'source_beat_manifest_sha256': sha256_file(manifest), 'physical_window_duplicate_sets': duplicates,
        'known_linkage': {'records': [201, 202], 'patient_key': '201-202', 'source': 'https://physionet.org/content/mitdb/1.0.0/',
            'development_exclusion_required': [201], 'independent_patient_identity_established': False},
        'source_code_sha256': sha256_file(Path(__file__)), 'legacy_reader_sha256': sha256_file(Path(mitbih.__file__)),
        'training_performed': False, 'test_signals_decoded_for_integrity_only': True, 'test_model_predictions': 0, 'clinical_validation': False}
    with (output / 'source-audit.json').open('x', encoding='utf-8') as handle: json.dump(report, handle, indent=2, allow_nan=False); handle.write('\n')
    return report


def verified_beats(path: Path, audit_path: Path):
    identity, _ = verified_archive(path)
    audit = json.loads(audit_path.read_text(encoding='utf-8'))
    if audit.get('schema_version') != SCHEMA or audit['identity'] != identity or audit['source_code_sha256'] != sha256_file(Path(__file__)):
        raise ValueError('CURRENT_SOURCE_BOUND_MITBIH_AUDIT_REQUIRED')
    source_manifest = Path(audit['source_beat_manifest'])
    if sha256_file(source_manifest) != audit['source_beat_manifest_sha256']: raise ValueError('MITBIH_BEAT_MANIFEST_CHANGED')
    with source_manifest.open(newline='', encoding='utf-8') as handle: rows = list(csv.DictReader(handle))
    if {r['record'] for r in rows} != {str(n) for n in mitbih.DS1 + mitbih.DS2}: raise ValueError('COMPLETE_ENDPOINT_RECORDS_REQUIRED')
    keys = [(row['record'], row['sample']) for row in rows]
    if len(keys) != len(set(keys)): raise ValueError('UNIQUE_REFERENCE_BEATS_REQUIRED')
    return rows, audit


def assign_roles(rows, validation_records):
    if not validation_records or len(set(validation_records)) != len(validation_records) or not set(validation_records) <= (set(mitbih.DS1) - {201}):
        raise ValueError('EXPLICIT_UNIQUE_DS1_VALIDATION_RECORDS_REQUIRED')
    result, excluded = [], []
    for row in rows:
        number = int(row['record']); value = dict(row)
        if number == 201: excluded.append(value); continue
        value['split'] = 'test' if number in mitbih.DS2 else ('val' if number in validation_records else 'train')
        value['patient_id'] = patient_key(number)
        result.append(value)
    parts = {split: sorted({int(row['record']) for row in result if row['split'] == split}) for split in ('train', 'val', 'test')}
    if not all(parts.values()): raise ValueError('NONEMPTY_BEAT_PARTITIONS_REQUIRED')
    assert_patient_disjoint(parts)
    owners = defaultdict(set)
    for row in result: owners[row['physical_window_sha256']].add(row['split'])
    if any(len(value) > 1 for value in owners.values()): raise ValueError('CROSS_SPLIT_PHYSICAL_BEAT_COPIES')
    for split in ('train', 'val'):
        labels = {row['label'] for row in result if row['split'] == split}
        if labels != set(mitbih.CLASSES): raise ValueError('ALL_FOUR_CLASSES_REQUIRED_IN_DEVELOPMENT_AND_VALIDATION')
    return result, excluded, parts


def save_rows(path: Path, rows):
    with path.open('x', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)


def development_arrays(path: Path, rows, rr_context):
    if rr_context not in {'reference_next', 'past_rr'}: raise ValueError('EXPLICIT_REFERENCE_RR_CONTEXT_REQUIRED')
    if not rows or any(row['split'] not in {'train', 'val'} for row in rows): raise ValueError('TEST_BEATS_MUST_NOT_ENTER_DEVELOPMENT_ARRAYS')
    _, checksums = verified_archive(path)
    by_record = defaultdict(list)
    for index, row in enumerate(rows): by_record[int(row['record'])].append((index, row))
    windows = np.empty((len(rows), 256), dtype=np.float32); intervals = np.empty((len(rows), 3), dtype=np.float32)
    with zipfile.ZipFile(path) as archive:
        for number, selected in by_record.items():
            if number in mitbih.DS2 or number == 201: raise ValueError('HELD_PATIENT_MUST_NOT_BE_DECODED_FOR_FITTING')
            record = strict_record(archive, number, checksums)
            source = {row['sample']: row for row in beat_rows(record, number)}
            for index, row in selected:
                sample = int(row['sample']); current = source.get(sample)
                if current is None or any(str(current[key]) != str(row[key]) for key in ('label', 'physical_window_sha256', 'annotation_code')):
                    raise ValueError('EXACT_REFERENCE_BEAT_BINDING_REQUIRED')
                window = record['signal'][sample-mitbih.BEFORE:sample+mitbih.AFTER]
                centre = np.median(window); spread = np.percentile(window, 95) - np.percentile(window, 5)
                windows[index] = (window - centre) / (spread + 1e-6)
                previous, local = current['previous_rr_s'], current['prior_local_mean_rr_s']
                intervals[index] = [previous, current['next_rr_s'] if rr_context == 'reference_next' else local, previous / (local + 1e-6)]
    if not np.isfinite(windows).all() or not np.isfinite(intervals).all(): raise ValueError('FINITE_BEAT_DEVELOPMENT_ARRAYS_REQUIRED')
    return windows, intervals, np.array([mitbih.CLASSES.index(row['label']) for row in rows], dtype=np.int64)
