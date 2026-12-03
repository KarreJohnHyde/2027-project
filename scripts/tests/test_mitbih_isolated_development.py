"""Generated packed ECG controls; no real medical model is fitted here."""
import ast
import csv
import hashlib
import json
from pathlib import Path
import struct
import zipfile

import numpy as np
import pytest
import torch

from ml_training import development_run, mitbih, mitbih_data as data, mitbih_development as development
from scripts.tests.private_artifact_guard import require_private_path


def pack212(digital):
    x = digital.astype(np.int32) & 4095
    return np.column_stack([x[:, 0] & 255, ((x[:, 0] >> 8) & 15) | ((x[:, 1] >> 4) & 240), x[:, 1] & 255]).astype(np.uint8).tobytes()


@pytest.fixture
def source(tmp_path, monkeypatch):
    root = tmp_path / 'project'; root.mkdir()
    (root / 'ml_training').mkdir()
    for module in (data, mitbih):
        (root / 'ml_training' / Path(module.__file__).name).write_bytes(Path(module.__file__).read_bytes())
    monkeypatch.setattr(development, 'ROOT', root)
    monkeypatch.setattr(development_run, 'ROOT', root)
    monkeypatch.setattr(mitbih, 'DS1', [101, 106, 108, 109, 201])
    monkeypatch.setattr(mitbih, 'DS2', [202, 234])
    monkeypatch.setattr(development, 'VALIDATION_RECORDS', [108, 109])
    for name, payload in [('model_registry/models.json', {'models': []}), ('dataset_registry/tasks.json', {'datasets': []}),
                          ('rights_registry/resources.json', {'resources': []}), ('dataset_registry/release_context.json', {'training_purpose': 'research'})]:
        path = root / name; path.parent.mkdir(parents=True, exist_ok=True); path.write_text(json.dumps(payload))
    contents = {}; samples = 2048
    records = mitbih.DS1 + mitbih.DS2
    for number in records:
        t = np.arange(samples); x = np.column_stack([np.sin(t / (10. + number / 100.) + number) * 700, np.cos(t / 13. + number) * 300]).astype(np.int32)
        header = f'{number} 2 360 {samples}\n' + ''.join(f'{number}.dat 212 200 12 0 {x[0,k]} {int(x[:,k].sum()) % 65536} 0 {lead}\n' for k, lead in enumerate(['MLII', 'V5']))
        annotations = b''.join(struct.pack('<H', (code << 10) | (120 if index == 0 else 140)) for index, code in enumerate([1,4,5,6]*3)) + b'\0\0'
        contents[str(number)+'.hea'] = header.encode(); contents[str(number)+'.dat'] = pack212(x); contents[str(number)+'.atr'] = annotations
    contents['RECORDS'] = ('\n'.join(map(str, records)) + '\n').encode()
    contents['SHA256SUMS.txt'] = ''.join(hashlib.sha256(value).hexdigest() + ' ' + name + '\n' for name,value in sorted(contents.items())).encode()
    archive = root / 'generated-fixture.zip'
    with zipfile.ZipFile(archive, 'w') as z:
        for name,value in contents.items(): z.writestr(mitbih.PREFIX + name, value)
    receipt = archive.with_name(archive.name + '.receipt.json')
    receipt.write_text(json.dumps({'sha256': hashlib.sha256(archive.read_bytes()).hexdigest(), 'bytes': archive.stat().st_size,
                                  'synthetic_test_fixture': True, 'licence': 'Original generated control; no patient data or approval record'}))
    audit_dir = root / 'artifacts/source-audit'
    audit = data.audit_sources(archive, audit_dir)
    monkeypatch.setattr(development, 'rights_evidence', lambda digest: {'authorized': True, 'scope': 'GENERATED_TEST_CONTROL_ONLY'})
    return root, archive, audit_dir / 'source-audit.json', audit


def arguments(source, name, *extra):
    root, archive, audit, _ = source
    return ['--development-only', '--archive', str(archive), '--source-audit', str(audit), '--output', str(root/'artifacts'/name),
            '--validation-records', '108', '109', '--epochs', '2', '--batch-size', '7', '--threads', '1', *extra]


def test_actual_neural_updates_and_protected_test_exclusion(source, monkeypatch):
    called = []; original = data.strict_record
    def guarded(archive, number, checksums):
        assert number not in mitbih.DS2 and number != 201
        called.append(number); return original(archive, number, checksums)
    monkeypatch.setattr(data, 'strict_record', guarded)
    assert development.main(arguments(source, 'fit', '--calibrate-temperature', '--class-weighting', 'sqrt_frequency')) == 0
    root = source[0]; out = root / 'artifacts/fit'
    candidate = json.loads((out/'candidate.json').read_text()); assert len(candidate['artifacts']) == 8 and not candidate['automatic_registry_promotion']
    report = json.loads((out/'report.json').read_text())
    assert report['test_model_predictions'] == 0 and report['excluded_development_beats'] == 10
    assert all(row['train_records'] == 20 and row['batches'] == 3 for row in report['history'])
    assert set(called) == {101,106,108,109}
    torch.manual_seed(mitbih.SEED); initial = mitbih.BeatNet(4).state_dict()
    trained = torch.load(out/'model.pt', map_location='cpu', weights_only=False)
    assert any(not torch.equal(initial[k], trained['state_dict'][k]) for k in initial)
    predictions = list(csv.DictReader((out/'predictions-validation.csv').open()))
    assert {int(row['record']) for row in predictions} == {108,109}
    assert report['validation']['confidence_intervals_95']['status'].startswith('WITHHELD')


def test_resume_reproduces_uninterrupted_weights_and_history(source):
    development.main(arguments(source, 'full'))
    development.main(arguments(source, 'part', '--stop-after-epoch', '1'))
    root = source[0]
    assert not (root/'artifacts/part/candidate.json').exists()
    development.main(arguments(source, 'resume', '--resume-from', str(root/'artifacts/part/epoch-1.pt')))
    full = torch.load(root/'artifacts/full/model.pt', map_location='cpu', weights_only=False)
    resumed = torch.load(root/'artifacts/resume/model.pt', map_location='cpu', weights_only=False)
    assert all(torch.equal(full['state_dict'][k], resumed['state_dict'][k]) for k in full['state_dict'])
    assert json.loads((root/'artifacts/full/report.json').read_text())['history'] == json.loads((root/'artifacts/resume/report.json').read_text())['history']
    with pytest.raises(ValueError, match='RESUME_IDENTITY'):
        development.main(arguments(source, 'wrong-resume', '--resume-from', str(root/'artifacts/part/epoch-1.pt'), '--class-weighting', 'none'))


def test_prepare_never_decodes_signals_or_constructs_model(source, monkeypatch):
    monkeypatch.setattr(data, 'strict_record', lambda *a: pytest.fail('No signal decoding during preparation'))
    monkeypatch.setattr(mitbih, 'BeatNet', lambda *a: pytest.fail('No medical model during preparation'))
    monkeypatch.setattr(development, 'rights_evidence', lambda digest: {'authorized': False})
    development.main(arguments(source, 'prepare', '--prepare-only'))
    receipt = json.loads((source[0]/'artifacts/prepare/preparation.json').read_text())
    assert receipt['medical_models_constructed'] == receipt['signals_decoded_for_fitting'] == 0 and receipt['fit_blockers']


def test_rights_gate_precedes_signal_and_model_work(source, monkeypatch):
    monkeypatch.setattr(development, 'rights_evidence', lambda digest: {'authorized': False})
    monkeypatch.setattr(development, 'verified_beats', lambda *a: pytest.fail('Rights must precede data review'))
    with pytest.raises(PermissionError, match='TRAINING_RIGHTS_REQUIRED'): development.main(arguments(source, 'denied'))
    assert not (source[0]/'artifacts/denied').exists()


def test_patient_identity_and_test_membership(source):
    rows, _ = data.verified_beats(source[1], source[2]); view, excluded, parts = data.assign_roles(rows, [108,109])
    assert {int(r['record']) for r in excluded} == {201} and parts['test'] == mitbih.DS2
    assert [r for r in rows if int(r['record']) in mitbih.DS2] == [{k:v for k,v in r.items() if k != 'split'} for r in view if r['split']=='test']
    # Reference source keys already bind 201 and 202 to the same person.
    assert {r['patient_id'] for r in excluded} == {'201-202'}
    with pytest.raises(ValueError, match='DS1_VALIDATION'): data.assign_roles(rows, [201,108])
    with pytest.raises(ValueError, match='DS1_VALIDATION'): data.assign_roles(rows, [202])
    with pytest.raises(ValueError, match='TEST_BEATS'): data.development_arrays(source[1], [r for r in view if r['split']=='test'], 'reference_next')


def test_reference_context_ablation_preserves_waveform_membership(source):
    rows, _ = data.verified_beats(source[1], source[2]); view,_,_ = data.assign_roles(rows,[108,109]); selected=[r for r in view if r['split']=='train']
    x, rr, y = data.development_arrays(source[1], selected, 'reference_next')
    px, past, py = data.development_arrays(source[1], selected, 'past_rr')
    assert np.array_equal(x,px) and np.array_equal(y,py)
    assert np.array_equal(rr[:,[0,2]],past[:,[0,2]])
    assert np.allclose(past[:,1],[float(r['prior_local_mean_rr_s']) for r in selected])
    assert np.allclose(rr[:,1],[float(r['next_rr_s']) for r in selected])


@pytest.mark.parametrize('payload,error',[(b'\1','EVEN_ANNOTATION'),(struct.pack('<H',59<<10),'SKIP'),
    (struct.pack('<H',(63<<10)|3)+b'\0\0','AUX'),(struct.pack('<H',(1<<10)|10),'TERMINATED'),
    (b'\0\0'+b'\1\4','NONZERO_BYTES'),(struct.pack('<H',60<<10)+b'\0\0','MODIFIER')])
def test_truncated_or_unbound_annotations_are_refused(payload,error):
    with pytest.raises(ValueError,match=error): data.strict_annotations(payload,10000)


def test_skip_aux_and_modifiers_follow_official_format():
    word=lambda code,value:struct.pack('<H',(code<<10)|value)
    payload=word(1,10)+word(63,3)+b'abc\0'+word(60,1)+word(59,0)+struct.pack('<HH',0,2000)+word(5,20)+b'\0\0'
    assert data.strict_annotations(payload,5000)==[(10,1),(2030,5)]
    signed=word(1,20)+word(59,0)+struct.pack('<HH',65535,65526)+word(5,1)+b'\0\0'
    with pytest.raises(ValueError,match='ORDERED'): data.strict_annotations(signed,5000)


def test_source_receipt_and_manifest_changes_are_refused(source):
    manifest=Path(source[3]['source_beat_manifest']); manifest.write_text(manifest.read_text()+'\n')
    with pytest.raises(ValueError,match='MANIFEST_CHANGED'): data.verified_beats(source[1],source[2])
    with source[1].open('ab') as f:f.write(b'tamper')
    with pytest.raises(ValueError,match='RECEIPT_MISMATCH'): data.verified_archive(source[1])


def test_changed_sources_during_fitting_never_finalize_candidate(source, monkeypatch):
    original=development.fit_development
    def changed(*args):
        result=original(*args)
        Path(source[2]).write_text(Path(source[2]).read_text()+'\n')
        return result
    monkeypatch.setattr(development,'fit_development',changed)
    with pytest.raises(ValueError,match='PROTECTED_MITBIH_SOURCE_CHANGED'): development.main(arguments(source,'changed'))
    assert not (source[0]/'artifacts/changed/candidate.json').exists()


def test_low_class_recall_cannot_hide_behind_majority_accuracy():
    truth=np.array([0]*97+[1,2,3]); p=np.tile([.97,.01,.01,.01],(100,1))
    metrics=development.metrics_for(truth,p,np.arange(100))
    assert metrics['accuracy']==.97 and metrics['per_class']['S']['sensitivity']==0
    assert metrics['macro_precision'] is None and not metrics['target_98_percent_qualified']
    assert all(metrics['per_class'][c]['specificity'] is not None for c in mitbih.CLASSES)


def test_native_packed_values_match_signed_12bit_extremes():
    values=np.array([[-2048,2047],[-1,0],[1,-2]],dtype=np.int32)
    assert np.array_equal(mitbih.read_212(pack212(values),2,3),values)


@pytest.mark.parametrize('change,error', [('payload', 'EXACT_FORMAT_212'), ('frequency', '360HZ'), ('gain', 'NATIVE_SHARED_212'),
                                       ('baseline', 'NATIVE_SHARED_212'), ('units', 'NATIVE_SHARED_212'), ('checksum', 'HEADER_SIGNAL_CHECKSUM')])
def test_strict_record_contract_rejects_unsupported_signal_changes(source, change, error):
    identity, checksums = data.verified_archive(source[1])
    with zipfile.ZipFile(source[1]) as archive:
        contents = {name: archive.read(name) for name in archive.namelist()}
    header = mitbih.PREFIX + '101.hea'; signal = mitbih.PREFIX + '101.dat'
    if change == 'payload': contents[signal] += b'\0\0\0'
    elif change == 'frequency': contents[header] = contents[header].replace(b'360', b'250', 1)
    elif change == 'gain': contents[header] = contents[header].replace(b'212 200', b'212 0', 1)
    elif change == 'baseline': contents[header] = contents[header].replace(b'212 200', b'212 200(1024)', 1)
    elif change == 'units': contents[header] = contents[header].replace(b'212 200', b'212 200/uV', 1)
    else: contents[signal] = bytes([contents[signal][0] ^ 1]) + contents[signal][1:]
    # Rebind container/member checksums to isolate the native contract check.
    for name in (header, signal): checksums[name.removeprefix(mitbih.PREFIX)] = hashlib.sha256(contents[name]).hexdigest()
    changed = source[0] / ('changed-' + change + '.zip')
    with zipfile.ZipFile(changed, 'w') as archive:
        for name, value in contents.items(): archive.writestr(name, value)
    with zipfile.ZipFile(changed) as archive, pytest.raises(ValueError, match=error): data.strict_record(archive, 101, checksums)


def test_preserved_helpers_and_delegated_entrypoint():
    root = Path(mitbih.__file__).resolve().parents[1]
    backup = root / 'artifacts/development-2026-11-18/mitbih-before-isolation.py'
    require_private_path(backup)  # artifacts/ stays out of the public repository
    definitions = lambda p: {n.name: ast.dump(n,include_attributes=False) for n in ast.parse(p.read_text()).body if isinstance(n,(ast.ClassDef,ast.FunctionDef))}
    before, after = definitions(backup), definitions(Path(mitbih.__file__))
    assert len(before) == 10
    assert all(before[name] == after[name] for name in before if name != 'main')


def test_actual_rights_query_fails_closed_without_inventing_records():
    result = development.rights_evidence.__module__
    assert result == 'ml_training.mitbih_development'
    evidence = development.rights_evidence('0' * 64)
    # Training stays refused: no per-archive rights record exists for this (unknown) source hash.
    assert evidence['authorized'] is False
    assert evidence['dataset_and_annotation_resources']['allowed'] is False
    # Since 2026-11-21 the dataset itself is registered (owner-approved, dataset_registry/tasks.json) with its verified
    # ODC-By 1.0 evidence, so the dataset-level check is authorised for research only. That alone grants nothing.
    canonical = evidence['canonical_dataset']
    assert canonical['authorized'] is True and canonical['training_purpose'] == 'research'
    assert canonical['license_name'] == 'Open Data Commons Attribution License v1.0' and canonical['authorization_status'] == 'VERIFIED'
