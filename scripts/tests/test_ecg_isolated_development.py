"""Generated ECG software controls, never medical model performance evidence."""
import csv
import hashlib
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import torch

from ml_training import ecg, ecg_fusion, ecg_data as data, ecg_development as trainer, development_run, ptbxl


class TinyECG(torch.nn.Module):
    created = []
    def __init__(self, classes):
        super().__init__(); self.stem = torch.nn.Linear(12, 6); self.head = torch.nn.Linear(6, classes); self.calls = []
        self.created.append(self)
    def forward(self, x):
        if self.training: self.calls.append(hashlib.sha256(x.detach().cpu().numpy().tobytes()).hexdigest())
        return self.head(self.stem(x.mean(-1)))


class TinyFusion(torch.nn.Module):
    created = []
    def __init__(self, classes):
        super().__init__(); base = TinyECG(classes); self.stem = base.stem
        self.head = torch.nn.Linear(10, classes); self.calls = []; self.created.append(self)
    def forward(self, x, demographics):
        if self.training: self.calls.append(hashlib.sha256(x.detach().cpu().numpy().tobytes()).hexdigest())
        return self.head(torch.cat([self.stem(x.mean(-1)), demographics], dim=1))


def write_signal(root, name, digital, gain='1000.0(0)/mV'):
    path = root / (name + '.hea'); path.parent.mkdir(parents=True, exist_ok=True)
    path.with_suffix('.dat').write_bytes(digital.astype('<i2').tobytes())
    lines = [f'{path.stem} 12 100 1000']
    for column, lead in enumerate(ptbxl.LEADS):
        checksum = int(digital[:, column].astype(np.int64).sum()) % 65536
        lines.append(f'{path.stem}.dat 16 {gain} 16 0 {int(digital[0,column])} {checksum} 0 {lead}')
    path.write_text('\n'.join(lines) + '\n', encoding='ascii')


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    root = tmp_path; source = root / 'source'; source.mkdir()
    rows = []
    for index, fold in enumerate([1] * 5 + [9] * 4 + [10] * 2):
        name = f'records100/{index+1:05d}_lr'
        digital = np.random.default_rng(index).integers(-200, 200, (1000, 12)).astype(np.int16) + (100 if index % 2 else -100)
        write_signal(source, name, digital)
        codes = {f'C{k}': 100 for k in range(5) if (k + index) % 2 == 0}
        rows.append({'ecg_id': index + 1, 'patient_id': index + 1, 'strat_fold': fold, 'filename_lr': name,
                     'scp_codes': str(codes), 'age': str(40 + index) if fold != 10 else 'TEST_AGE_MUST_NOT_BE_PARSED', 'sex': str(index % 2)})
    with (source / 'ptbxl_database.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    with (source / 'scp_statements.csv').open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=['', 'diagnostic', 'diagnostic_class']); writer.writeheader()
        writer.writerows({'': f'C{k}', 'diagnostic': 1, 'diagnostic_class': label} for k, label in enumerate(ptbxl.SUPERCLASSES))
    for name in ['dataset_registry', 'model_registry', 'originals']: (root / name).mkdir()
    tasks = {'datasets': [{'id': 'ptb-xl-1.0.1', 'license': {'name': 'GENERATED_SOFTWARE_CONTROL_ONLY'}, 'tasks': [
        {'task_id': 'ptbxl-diagnostic-superclass', 'type': 'ECG_MULTILABEL', 'training_eligible': True, 'preparation': {}}]}]}
    def refresh():
        names = [str(path.relative_to(source)).replace('\\', '/') for path in source.rglob('*') if path.is_file() and path.name != 'SHA256SUMS.txt']
        (source / 'SHA256SUMS.txt').write_text(''.join(f'{data.sha256_file(source/name)}  {name}\n' for name in names), encoding='ascii')
        records, sums, meta = data.source_metadata(source)
        tasks['datasets'][0]['tasks'][0]['preparation']['dataset_version'] = meta['dataset_version']
        root.joinpath('dataset_registry/tasks.json').write_text(json.dumps(tasks))
        return records, sums
    records, sums = refresh()
    model_rows = []
    for model_id in ['ptbxl_ecg_baseline', 'ptbxl_ecg_demographic_fusion']:
        cp = root / 'originals' / (model_id + '.pt'); torch.save({'software_control': True, 'tensor': torch.ones(1)}, cp)
        report = root / 'originals' / (model_id + '.json'); report.write_text('ORIGINAL SOFTWARE CONTROL REPORT')
        card = root / 'originals' / (model_id + '.md'); card.write_text('ORIGINAL SOFTWARE CONTROL CARD')
        model_rows.append({'model_id': model_id, 'artifact_bundle': {'checkpoint_path': str(cp), 'checkpoint_sha256': data.sha256_file(cp),
            'evaluation_report_path': str(report), 'model_card_path': str(card)}})
    root.joinpath('model_registry/models.json').write_text(json.dumps({'models': model_rows}))
    proof_dir = root / 'artifacts/proof'; proof_dir.parent.mkdir()
    data.audit_sources(source, records, sums, proof_dir)
    proof = proof_dir / 'source-audit.json'
    monkeypatch.setattr(trainer, 'ROOT', root); monkeypatch.setattr(development_run, 'ROOT', root)
    monkeypatch.setattr(trainer, 'enforce_training_license', lambda *args: {'scope': 'GENERATED_SOFTWARE_CONTROL_ONLY'})
    monkeypatch.setattr(ecg, 'ResNet1d', TinyECG); monkeypatch.setattr(ecg_fusion, 'FusionNet', TinyFusion)
    TinyECG.created.clear(); TinyFusion.created.clear()
    def args(name='run'):
        return ['--dataset-root', str(source), '--source-audit', str(proof), '--development-only', '--output', str(root / 'artifacts' / name),
                '--epochs', '1', '--batch-size', '2']
    return type('Fixture', (), {'root': root, 'source': source, 'records': records, 'sums': sums, 'proof': proof,
        'refresh': staticmethod(refresh), 'args': staticmethod(args), 'rows': rows})()


def test_actual_baseline_gradient_updates_preserve_test_and_originals(fixture):
    f = fixture; originals = {p: data.sha256_file(p) for p in f.root.rglob('*') if p.is_file()}
    original_signal = trainer.strict_signal
    def guarded(root, record):
        assert record['split'] in {'train', 'val'}
        return original_signal(root, record)
    with patch.object(trainer, 'strict_signal', side_effect=guarded): assert ecg.main(f.args()) == 0
    out = f.root / 'artifacts/run'; report = json.loads(out.joinpath('report.json').read_text())
    assert report['history'][0]['training_records'] == 5
    assert report['held_out_test']['status'] == 'NOT_EVALUATED'
    assert not report['validation']['target_98_percent_qualified'] and not report['clinical_validation']
    assert all(data.sha256_file(p) == value for p, value in originals.items())
    candidate = json.loads(out.joinpath('candidate.json').read_text())
    assert len(candidate['artifacts']) == 8 and all(data.sha256_file(out / v['path']) == v['sha256'] for v in candidate['artifacts'].values())
    assert not candidate['clinical_activation']
    checkpoint = torch.load(out / 'model.pt', weights_only=True)
    torch.manual_seed(20261024); original = TinyECG(5)
    assert any(not torch.equal(original.state_dict()[key], value) for key, value in checkpoint['state_dict'].items())
    assert checkpoint['dataset_version'] != checkpoint['source_dataset_version']
    with pytest.raises(ValueError, match='NEW_OUTPUT_DIRECTORY_REQUIRED'): ecg.main(f.args())


def test_paired_arms_match_shared_initialisation_and_augmented_batches(fixture):
    f = fixture; assert ecg_fusion.main(f.args()) == 0
    out = f.root / 'artifacts/run'; comparison = json.loads(out.joinpath('comparison.json').read_text())
    assert comparison['initial_shared_encoder_sha256']['ecg_only'] == comparison['initial_shared_encoder_sha256']['fusion']
    trained_base = [model for model in TinyECG.created if model.calls]
    assert len(trained_base) == len(TinyFusion.created) == 1
    assert trained_base[0].calls == TinyFusion.created[0].calls
    assert not comparison['independent_superiority_established'] and comparison['test_predictions'] == 0
    assert (out / 'ecg_only/candidate.json').exists() and (out / 'fusion/candidate.json').exists()
    for arm in ('ecg_only', 'fusion'):
        checkpoint = torch.load(out / arm / 'model.pt', weights_only=True)
        assert len(checkpoint['classes']) == len(checkpoint['platt']) == len(checkpoint['thresholds']) == 5


def test_prepare_never_decodes_signals_or_constructs_models(fixture, monkeypatch):
    monkeypatch.setattr(trainer, 'strict_signal', lambda *a: pytest.fail('Signal decoded during preparation'))
    monkeypatch.setattr(ecg, 'ResNet1d', lambda *a: pytest.fail('Model built during preparation'))
    assert trainer.main(fixture.args() + ['--prepare-only']) == 0
    result = json.loads(fixture.root.joinpath('artifacts/run/preparation.json').read_text())
    assert result['signals_decoded'] == 0 and not result['model_constructed']


def test_rights_and_operator_gates_precede_metadata_and_device(fixture, monkeypatch):
    from ml_training.volumetric_manifest import enforce_training_license
    monkeypatch.setattr(trainer, 'enforce_training_license', enforce_training_license)
    monkeypatch.setattr(trainer, 'source_metadata', lambda *a: pytest.fail('Metadata loaded before permission'))
    with pytest.raises(PermissionError, match='not VERIFIED'): trainer.main(fixture.args())
    with pytest.raises(PermissionError): trainer.main(fixture.args() + ['--model-id', 'kidney_tumour_alias'])


def test_changed_protected_test_signal_bytes_block_fitting(fixture):
    f = fixture; path = f.source / (f.records[-1]['file'] + '.dat'); path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(ValueError, match='SIGNAL_OR_HEADER_CHANGED_AFTER_AUDIT'): trainer.main(f.args())
    assert not f.root.joinpath('artifacts/run').exists()


def test_complete_source_audit_is_required_before_any_fit(fixture):
    args = fixture.args(); at = args.index('--source-audit'); del args[at:at+2]
    with pytest.raises(PermissionError, match='FULL_PTBXL_SOURCE_AUDIT_REQUIRED'): trainer.main(args)
    assert trainer.main(args + ['--prepare-only']) == 0


def test_caps_keep_whole_patients_and_never_select_test_records():
    records = [{'ecg_id': i, 'patient_id': p, 'split': s} for i, p, s in [(1,'a','train'),(2,'a','train'),(3,'b','train'),(4,'c','val'),(5,'d','test')]]
    chosen = data.select_development(records, 13, 1, 1)
    assert all(row['split'] != 'test' for row in chosen)
    ids = {row['patient_id'] for row in chosen if row['split'] == 'train'}
    assert len(ids) == 1 and [row for row in chosen if row['patient_id'] in ids] == [row for row in records if row['patient_id'] in ids]


def test_patient_content_curation_protects_test_and_related_training_records():
    records = [{'ecg_id': i, 'patient_id': p, 'file': str(i), 'split': s} for i, p, s in [(1,'a','train'),(2,'a','train'),(3,'b','val'),(4,'c','test')]]
    audit = {'records': [{'files': {str(i)+'.dat': raw}, 'physical_sha256': raw} for i, raw in [(1,'same'),(2,'other'),(3,'val'),(4,'same')]]}
    kept, excluded = data.curated_records(records, audit)
    assert kept == records[2:] and {row['ecg_id'] for row in excluded} == {1, 2}
    assert kept[-1] == records[-1]


def test_development_conflict_policy_never_reads_test_labels():
    class Forbidden(dict):
        def __getitem__(self, key):
            if key == 'labels': raise AssertionError('Test labels used for development conflict policy')
            return super().__getitem__(key)
    records = [{'ecg_id':1,'split':'train','labels':['NORM']}, Forbidden(ecg_id=2, split='test')]
    audit = {'physical_signal_duplicate_sets': [{'sha256':'same','records':[{'ecg_id':1},{'ecg_id':2}]}]}
    assert trainer.development_label_conflicts(records, audit) == []


def test_exact_threshold_handles_full_precision_ties_and_matches_exhaustive():
    rng = np.random.default_rng(9)
    for _ in range(100):
        y = rng.integers(0, 2, size=15); p = rng.choice([.123412345, .12349999, .9], size=15)
        exhaustive = [(ecg.binary_stats(y, p >= threshold)['f1'] or 0., threshold) for threshold in np.unique(p)]
        assert trainer.exact_f1_threshold(y, p) == max(exhaustive)[1]
    assert trainer.exact_f1_threshold(np.array([1,0]), np.array([.91376123456,.91372123456])) == .91376123456


@pytest.mark.parametrize('field', ['frequency','samples','units','gain'])
def test_signal_contract_rejects_wrong_rate_length_units_or_gain(fixture, field):
    f = fixture; record = f.records[0]; path = f.source / (record['file'] + '.hea'); text = path.read_text()
    replacements = {'frequency': ('12 100 1000','12 500 1000'), 'samples': ('12 100 1000','12 100 999'),
                    'units': ('/mV','/uV'), 'gain': ('1000.0(0)/mV','0.0(0)/mV')}
    text = text.replace(*replacements[field]); path.write_text(text)
    with pytest.raises(ValueError): data.strict_signal(f.source, record)


def test_normalisation_uses_training_signals_only(fixture):
    f = fixture
    source_signal = data.strict_signal(f.source, f.records[5])
    changed = (source_signal.T * 1000 + 20000).astype(np.int16)
    write_signal(f.source, f.records[5]['file'], changed)
    selected = data.select_development(f.records, 3)
    run = development_run.DevelopmentRun('normalisation-control', 'ptbxl-diagnostic-superclass', {}, f.root / 'artifacts/norm')
    cache, mean, std, labels, indices = trainer.cache_development(run, f.source, selected)
    train = np.stack([data.strict_signal(f.source, row) for row in selected if row['split'] == 'train']).astype(np.float64)
    np.testing.assert_allclose(mean, train.mean(axis=(0,2)), rtol=1e-6, atol=1e-7)
    np.testing.assert_allclose(std, train.std(axis=(0,2)) + 1e-6, rtol=1e-6, atol=1e-7)
    assert np.load(cache, mmap_mode='r').shape == (9,12,1000)


def test_raw_copy_refusal_and_explicit_curation_keep_all_test_rows(fixture):
    f = fixture
    digital = np.fromfile(f.source / (f.records[-1]['file'] + '.dat'), dtype='<i2').reshape(1000,12)
    write_signal(f.source, f.records[0]['file'], digital)
    records, sums = f.refresh(); proof = f.root / 'artifacts/copies'
    data.audit_sources(f.source, records, sums, proof)
    args = f.args() + ['--source-audit', str(proof / 'source-audit.json')]
    with pytest.raises(PermissionError, match='COPIES_REQUIRE_CURATION'): trainer.main(args)
    assert trainer.main(args + ['--curate-development-copies', '--prepare-only']) == 0
    snapshot = json.loads(f.root.joinpath('artifacts/run/source-snapshot.json').read_text())
    assert len(snapshot['excluded_source_records']) == 1 and snapshot['protected_test_rows'] == 2
    with f.root.joinpath('artifacts/run/split-manifest.csv').open(newline='') as handle: rows = list(csv.DictReader(handle))
    assert {int(row['ecg_id']) for row in rows if row['split']=='test'} == {10,11}


def test_development_label_conflicts_require_explicit_exploratory_scope(fixture):
    f = fixture
    digital = np.fromfile(f.source / (f.records[0]['file']+'.dat'), dtype='<i2').reshape(1000,12)
    write_signal(f.source, f.records[1]['file'], digital)
    records, sums = f.refresh(); proof = f.root / 'artifacts/conflicts'
    data.audit_sources(f.source, records, sums, proof)
    args = f.args() + ['--source-audit', str(proof/'source-audit.json')]
    with pytest.raises(PermissionError, match='LABEL_CONFLICT_REVIEW'): trainer.main(args)
    assert trainer.main(args + ['--prepare-only','--exploratory']) == 0
    snapshot = json.loads(f.root.joinpath('artifacts/run/source-snapshot.json').read_text())
    assert len(snapshot['unresolved_development_label_conflicts']) == 1
    assert snapshot['unresolved_development_label_conflicts'][0]['reviewer'] is None


def test_no_candidate_is_finalised_when_source_changes_during_training(fixture, monkeypatch):
    f = fixture; original_train = trainer.train_arm
    def mutating(*args, **kwargs):
        result = original_train(*args, **kwargs)
        path = f.source / (f.records[-1]['file']+'.dat'); path.write_bytes(path.read_bytes()[:-2])
        return result
    monkeypatch.setattr(trainer, 'train_arm', mutating)
    with pytest.raises(ValueError, match='SIGNAL_OR_HEADER_CHANGED_AFTER_AUDIT'): trainer.main(f.args())
    assert not f.root.joinpath('artifacts/run/candidate.json').exists()


def test_registry_manifest_repair_is_metadata_only_and_idempotent(fixture):
    from collections import Counter
    from scripts.repair_ecg_manifest_metadata import repair, MODEL_ARCHS
    f = fixture; registry_path = f.root / 'model_registry/models.json'
    registry = json.loads(registry_path.read_text())
    version = json.loads(f.root.joinpath('dataset_registry/tasks.json').read_text())['datasets'][0]['tasks'][0]['preparation']['dataset_version']
    artifacts = []
    for row in registry['models']:
        bundle = row['artifact_bundle']; cp = Path(bundle['checkpoint_path'])
        torch.save({'kind':'ecg_classifier','arch':MODEL_ARCHS[row['model_id']],'classes':ptbxl.SUPERCLASSES,'leads':ptbxl.LEADS,
            'sampling_rate_hz':100,'samples':1000,'dataset_version':version,'state_dict':{'control':torch.ones(1)}}, cp)
        bundle['checkpoint_sha256'] = data.sha256_file(cp); bundle['dataset_version'] = version
        bundle['split_manifest_path'] = bundle['evaluation_report_path']
        Path(bundle['evaluation_report_path']).write_text(json.dumps({'dataset_version':version,'split_counts':dict(Counter(r['split'] for r in f.records)), 'notice':'GENERATED SOFTWARE CONTROL'}))
        row['status'] = 'READY_UNVALIDATED'; row['validated'] = False
        artifacts.extend(Path(bundle[key]) for key in ['checkpoint_path','evaluation_report_path','model_card_path'])
    registry_path.write_text(json.dumps(registry)); source_sha = data.sha256_file(registry_path)
    originals = {p:data.sha256_file(p) for p in artifacts}
    manifest = f.root / 'artifacts/original-manifest.csv'; data.save_manifest(manifest, f.records)
    result = repair(f.root, f.source, manifest, f.root / 'artifacts/repair')
    assert len(result['changes']) == 2 and result['registry_before_sha256'] == source_sha
    assert all(data.sha256_file(p) == sha for p,sha in originals.items())
    current = json.loads(registry_path.read_text())
    for before,after in zip(registry['models'],current['models']):
        expected = json.loads(json.dumps(before)); expected['artifact_bundle']['split_manifest_path'] = 'artifacts/original-manifest.csv'
        expected['artifact_bundle']['split_manifest_sha256'] = data.sha256_file(manifest)
        assert after == expected and after['validated'] is False
    current_sha = data.sha256_file(registry_path)
    again = repair(f.root, f.source, manifest, f.root / 'artifacts/repair-again')
    assert again['state'] == 'ALREADY_CORRECT_NO_MUTATION' and data.sha256_file(registry_path) == current_sha


def test_metadata_repair_cannot_rebind_original_models_to_a_curated_or_capped_view(fixture):
    from scripts.repair_ecg_manifest_metadata import repair
    f = fixture; before = data.sha256_file(f.root / 'model_registry/models.json')
    manifest = f.root / 'artifacts/incomplete-manifest.csv'; data.save_manifest(manifest, f.records[:-1])
    with pytest.raises(ValueError, match='EXACT_ORIGINAL_SOURCE_SPLIT_MANIFEST_REQUIRED'):
        repair(f.root, f.source, manifest, f.root / 'artifacts/refused-repair')
    assert data.sha256_file(f.root / 'model_registry/models.json') == before
    assert not f.root.joinpath('artifacts/refused-repair').exists()
