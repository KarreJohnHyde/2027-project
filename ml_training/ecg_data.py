"""PTB-XL source-bound signal audits and split-preserving development views."""
from __future__ import annotations

from collections import Counter, defaultdict
import csv
import hashlib
import json
from pathlib import Path

import numpy as np

from ml_training import ptbxl
from ml_training.common import sha256_file


def source_metadata(root: Path):
    records, statements, excluded = ptbxl.load_metadata(root)
    sums = ptbxl.publisher_checksums(root)
    ptbxl.verify_files(['ptbxl_database.csv', 'scp_statements.csv'], sums, root)
    ids, paths = set(), set()
    for record in records:
        if record['ecg_id'] in ids or record['file'] in paths: raise ValueError('UNIQUE_ECG_RECORD_AND_SOURCE_PATH_REQUIRED')
        if record['fold'] not in range(1, 11) or not record['patient_id'] or not set(record['labels']) <= set(ptbxl.SUPERCLASSES): raise ValueError('VALID_ECG_FOLD_PATIENT_AND_ONTOLOGY_REQUIRED')
        ids.add(record['ecg_id']); paths.add(record['file'])
        if not (root / (record['file'] + '.hea')).resolve().is_relative_to(root.resolve()): raise ValueError('CONTAINED_PTBXL_RECORD_REQUIRED')
    patients = ptbxl.assert_patient_disjoint(records)
    return records, sums, {'excluded': excluded, 'patients': patients, 'dataset_version': ptbxl.dataset_version(records, sums), 'diagnostic_statements': len(statements)}


def strict_signal(root: Path, record: dict):
    header_path = root / (record['file'] + '.hea')
    header = ptbxl.read_header(header_path)
    if header['frequency'] != 100 or header['samples'] != 1000 or len(header['signals']) != 12:
        raise ValueError('PTBXL_100HZ_1000_SAMPLES_12_LEADS_REQUIRED')
    lines = [line for line in header_path.read_text(encoding='ascii').splitlines() if line.strip() and not line.startswith('#')]
    if int(lines[0].split()[1]) != 12 or len(lines[1:]) != 12: raise ValueError('COMPLETE_12_LEAD_HEADER_REQUIRED')
    for line, lead in zip(lines[1:], header['signals']):
        if line.split()[2].split('/')[-1].casefold() != 'mv' or not np.isfinite(lead['gain']) or lead['gain'] <= 0:
            raise ValueError('FINITE_POSITIVE_GAIN_AND_MV_UNITS_REQUIRED')
        path = header_path.with_name(lead['file'])
        if not path.resolve().is_relative_to(root.resolve()): raise ValueError('CONTAINED_WFDB_SIGNAL_REQUIRED')
    signal = ptbxl.read_record(header_path).T.astype('<f4')
    if signal.shape != (12, 1000) or not np.isfinite(signal).all(): raise ValueError('FINITE_NATIVE_12_BY_1000_SIGNAL_REQUIRED')
    return signal


def audit_sources(root: Path, records, sums, output: Path):
    output.mkdir(exist_ok=False)
    proofs = []; raw_groups, physical_groups = defaultdict(list), defaultdict(list)
    for index, record in enumerate(records):
        proof = {'ecg_id': record['ecg_id'], 'patient_id': record['patient_id'], 'file': record['file'], 'split': record['split']}
        try:
            files = [(record['file'] + suffix) for suffix in ('.hea', '.dat')]
            hashes = {name: sha256_file(root / name) for name in files}
            if any(sums.get(name) != digest for name, digest in hashes.items()): raise ValueError('PUBLISHER_SIGNAL_OR_HEADER_CHECKSUM_MISMATCH')
            signal = strict_signal(root, record)
            proof.update(status='VERIFIED', files=hashes, physical_sha256=hashlib.sha256(b'medtwin-ptbxl-physical-mv-12x1000-float32-v1\0' + signal.tobytes()).hexdigest(),
                         zero_variance_leads=int(np.sum(np.ptp(signal, axis=1) == 0)))
            raw_groups[hashes[record['file'] + '.dat']].append(proof)
            physical_groups[proof['physical_sha256']].append(proof)
        except (OSError, ValueError, IndexError) as exc: proof.update(status='FAILED', error_type=type(exc).__name__, error=str(exc))
        proofs.append(proof)
        if (index + 1) % 1000 == 0: print(json.dumps({'event': 'ecg_source_audit', 'processed': index + 1, 'records': len(records)}), flush=True)
    def duplicates(mapping):
        return [{'sha256': digest, 'records': [{key: row[key] for key in ('ecg_id', 'patient_id', 'file', 'split')} for row in values],
                 'crosses_splits': len({row['split'] for row in values}) > 1} for digest, values in mapping.items() if len(values) > 1]
    report = {'schema_version': 'medtwin.ptbxl-source-audit.v1', 'dataset_root': str(root.resolve()),
        'dataset_version': ptbxl.dataset_version(records, sums), 'records': proofs, 'record_statuses': dict(Counter(row['status'] for row in proofs)),
        'publisher_checksum_manifest_sha256': sha256_file(root / 'SHA256SUMS.txt'),
        'metadata_hashes': {name: sha256_file(root / name) for name in ('ptbxl_database.csv', 'scp_statements.csv')},
        'source_code_sha256': sha256_file(Path(__file__)), 'wfdb_reader_sha256': sha256_file(Path(ptbxl.__file__)),
        'raw_signal_duplicate_sets': duplicates(raw_groups), 'physical_signal_duplicate_sets': duplicates(physical_groups),
        'test_signals_decoded_for_integrity_only': True, 'training_performed': False, 'clinical_validation': False}
    with (output / 'source-audit.json').open('x', encoding='utf-8') as handle: json.dump(report, handle, indent=2, allow_nan=False); handle.write('\n')
    print(json.dumps({'records': len(records), 'statuses': report['record_statuses'],
        'raw_cross_split_sets': sum(row['crosses_splits'] for row in report['raw_signal_duplicate_sets']),
        'physical_cross_split_sets': sum(row['crosses_splits'] for row in report['physical_signal_duplicate_sets'])}), flush=True)
    return report


def verify_audit(path: Path, root: Path, records, sums, *, current_bytes, allow_crossing=False):
    audit = json.loads(path.read_text(encoding='utf-8'))
    if (audit.get('schema_version') != 'medtwin.ptbxl-source-audit.v1' or Path(audit['dataset_root']).resolve() != root.resolve()
            or audit.get('dataset_version') != ptbxl.dataset_version(records, sums) or audit.get('record_statuses') != {'VERIFIED': len(records)}
            or len(audit['records']) != len(records) or audit['publisher_checksum_manifest_sha256'] != sha256_file(root / 'SHA256SUMS.txt')):
        raise ValueError('COMPLETE_SOURCE_MATCHED_PTBXL_AUDIT_REQUIRED')
    for name, digest in audit['metadata_hashes'].items():
        if sha256_file(root / name) != digest: raise ValueError('PTBXL_METADATA_CHANGED_AFTER_AUDIT')
    raw, physical = defaultdict(set), defaultdict(set)
    for record, proof in zip(records, audit['records']):
        if proof.get('status') != 'VERIFIED' or any(record[key] != proof.get(key) for key in ('ecg_id', 'patient_id', 'file', 'split')):
            raise ValueError('PTBXL_AUDIT_RECORD_IDENTITY_MISMATCH')
        expected = {record['file'] + suffix for suffix in ('.hea', '.dat')}
        if set(proof['files']) != expected or any(sums.get(name) != digest for name, digest in proof['files'].items()):
            raise ValueError('PTBXL_AUDIT_PUBLISHER_FILE_BINDING_MISMATCH')
        if current_bytes and any(sha256_file(root / name) != digest for name, digest in proof['files'].items()):
            raise ValueError('PTBXL_SIGNAL_OR_HEADER_CHANGED_AFTER_AUDIT')
        raw[proof['files'][record['file'] + '.dat']].add(record['split']); physical[proof['physical_sha256']].add(record['split'])
    crossings = sum(len(roles) > 1 for roles in raw.values()) + sum(len(roles) > 1 for roles in physical.values())
    if crossings and not allow_crossing: raise ValueError('CROSS_SPLIT_PTBXL_SIGNAL_COPIES_REQUIRE_CURATION')
    return audit


def curated_records(records, audit):
    """Patient/content closure; protect every original test record and retain val before train."""
    parent = list(range(len(records)))
    def find(i):
        while parent[i] != i: parent[i] = parent[parent[i]]; i = parent[i]
        return i
    seen = {key: {} for key in ('patient', 'raw', 'physical')}
    for index, (record, proof) in enumerate(zip(records, audit['records'])):
        for kind, value in [('patient', record['patient_id']), ('raw', proof['files'][record['file'] + '.dat']), ('physical', proof['physical_sha256'])]:
            if value in seen[kind]: parent[find(index)] = find(seen[kind][value])
            else: seen[kind][value] = index
    components = defaultdict(list)
    for index in range(len(records)): components[find(index)].append(index)
    excluded = {}
    for component, indices in components.items():
        roles = {records[index]['split'] for index in indices}
        keep = 'test' if 'test' in roles else 'val' if 'val' in roles else 'train'
        for index in indices:
            if records[index]['split'] != keep: excluded[index] = {'component': component, 'protected_role': keep}
    kept = [record for index, record in enumerate(records) if index not in excluded]
    assert [row for row in kept if row['split'] == 'test'] == [row for row in records if row['split'] == 'test']
    return kept, [{'source_index': index, **records[index], **why} for index, why in sorted(excluded.items())]


def select_development(records, seed, max_train_patients=0, max_val_patients=0):
    if min(max_train_patients, max_val_patients) < 0: raise ValueError('NONNEGATIVE_PATIENT_CAPS_REQUIRED')
    selected = []
    for split, maximum in (('train', max_train_patients), ('val', max_val_patients)):
        ids = sorted({row['patient_id'] for row in records if row['split'] == split}, key=lambda value: hashlib.sha256(f'{seed}:{value}'.encode()).hexdigest())
        keep = set(ids[:maximum] if maximum else ids)
        selected.extend(row for row in records if row['split'] == split and row['patient_id'] in keep)
    return selected


def save_manifest(path, records):
    with path.open('x', encoding='utf-8', newline='') as handle:
        writer = csv.writer(handle); writer.writerow(['ecg_id', 'patient_id', 'file', 'fold', 'split', *ptbxl.SUPERCLASSES])
        for row in records: writer.writerow([row[key] for key in ('ecg_id', 'patient_id', 'file', 'fold', 'split')] + [int(name in row['labels']) for name in ptbxl.SUPERCLASSES])
