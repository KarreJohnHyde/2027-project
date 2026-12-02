"""Real tiny-image paired development excludes test images and preserves sources."""
import copy
import csv
import json
from pathlib import Path

import pytest
import torch
from torch import nn
from PIL import Image

from ml_training import skin_development as trainer, skin_fusion
from ml_training.common import sha256_file


class TinyEncoder(nn.Module):
    def __init__(self):
        super().__init__()
        self.projection = nn.Linear(3, 512)
        self.fc = nn.Linear(512, 6)

    def forward(self, image):
        return self.fc(self.projection(image.mean((2, 3))))


def test_paired_development_uses_train_statistics_and_no_reserved_images(tmp_path, monkeypatch):
    rows = []
    for split, offset in (('train', 20), ('val', 40)):
        for index, label in enumerate(skin_fusion.CLASS_NAMES):
            path = tmp_path / f'{split}-{label}.png'
            Image.new('RGB', (12, 12), (index * 40, 20, 240)).save(path)
            rows.append({'image_path': str(path), 'image_sha256': sha256_file(path), 'label': label,
                'patient_id': f'{split}-{index}', 'features': {'age': str(offset + index), 'gender': 'FEMALE', 'region': 'ARM'}, 'split': split})
    rows.append({'image_path': str(tmp_path / 'TEST_MUST_NOT_OPEN.png'), 'image_sha256': 'reserved',
                 'label': 'NEV', 'patient_id': 'reserved', 'features': {'age': '99', 'region': 'UNKNOWN'}, 'split': 'test'})
    source = tmp_path / 'source.jsonl'
    source.write_text('\n'.join(map(json.dumps, rows)))
    schema = trainer.skin_metadata.fit_encoder([row['features'] for row in rows if row['split'] == 'train'])
    torch.manual_seed(7)
    state = TinyEncoder().state_dict()
    sources = []
    original_hashes = []
    for arm, identity in trainer.ARMS.items():
        path = tmp_path / (arm + '.pt')
        payload = {'state_dict': copy.deepcopy(state), 'arch': 'resnet18', 'image_size': 8,
            'classes': sorted(skin_fusion.CLASS_NAMES.values()), 'dataset_version': sha256_file(source),
            'normalization': {'mean': list(trainer.classify.MEAN), 'std': list(trainer.classify.STD)}, 'temperature': 1.0}
        if arm == 'image_tabular':
            payload.update(clinical_metadata_encoder=schema, clinical_metadata_weights=torch.zeros((6, schema['dimension'])))
        torch.save(payload, path)
        sources.append({'model_id': identity, 'artifact_bundle': {'checkpoint_path': str(path), 'checkpoint_sha256': sha256_file(path)}})
        original_hashes.append((path, sha256_file(path)))
    (tmp_path / 'model_registry').mkdir()
    registry = tmp_path / 'model_registry/models.json'
    registry.write_text(json.dumps({'models': sources}))
    grouping = tmp_path / 'groups.json'
    grouping.write_text(json.dumps({row['patient_id']: row['patient_id'] for row in rows}))
    (tmp_path / 'dataset_registry').mkdir()
    (tmp_path / 'dataset_registry/tasks.json').write_text(json.dumps({'datasets': [{'id': trainer.DATASET_ID,
        'tasks': [{'task_id': trainer.TASK_ID, 'training_eligible': True, 'flags': ['SYNTHETIC_UNIT_TEST_ONLY'],
            'preparation': {'dataset_version': sha256_file(source), 'copy_group_map_path': str(grouping), 'copy_group_map_sha256': sha256_file(grouping)}}]}]}))
    monkeypatch.setattr(trainer, 'ROOT', tmp_path)
    monkeypatch.setattr(skin_fusion, 'SOURCE', source)
    monkeypatch.setattr(skin_fusion, 'load_rows', lambda: rows)
    monkeypatch.setattr(trainer, 'enforce_training_license', lambda _: {'authorized': True, 'synthetic_unit_test_only': True})
    monkeypatch.setattr(trainer, 'require_training_authorization', lambda **_: None)
    monkeypatch.setattr(trainer.model_inference, '_load_registry', lambda: {'models': sources})
    monkeypatch.setattr(trainer.model_inference, 'research_gate', lambda _: {'allowed': True})
    monkeypatch.setattr(trainer, '_resolve_artifact_path', Path)
    monkeypatch.setattr(trainer.classify, 'build', lambda *_, **__: TinyEncoder())
    monkeypatch.setattr(skin_fusion, 'fit_temperature', lambda *_: 1.0)
    monkeypatch.setattr(trainer, 'environment', lambda: {'execution_device': 'cpu'})
    result = trainer.run(tmp_path / 'run', threads=1, rounds=100, acknowledge_exploratory=True)
    assert result['test_images_opened'] == 0 and not result['model_promotion']
    assert result['source_checkpoints_and_registry_preserved']
    fusion = json.loads((tmp_path / 'run/image_tabular/development.json').read_text())
    assert fusion['clinical_metadata_encoder']['age_mean'] == 22.5
    assert len(fusion['clinical_attribute_contract_refusals']) == fusion['validation_rows'] == 6
    assert fusion['full_cohort_forced_scores'] and fusion['serving_gates_not_used_to_remove_rows']
    assert fusion['portable_parity']['argmax_disagreements'] == 0
    for path, sha in original_hashes:
        assert sha256_file(path) == sha
    with (tmp_path / 'run/image_tabular/predictions_validation.csv').open(newline='') as handle:
        predictions = list(csv.DictReader(handle))
    assert len(predictions) == 6 and all(row['group_id'].startswith('val') for row in predictions)


def test_live_rights_gate_runs_before_original_data_or_output(tmp_path, monkeypatch):
    def deny(_): raise PermissionError('research permission unavailable')
    monkeypatch.setattr(trainer, 'enforce_training_license', deny)
    with pytest.raises(PermissionError, match='research permission unavailable'):
        trainer.run(tmp_path / 'run', acknowledge_exploratory=True)
    assert not (tmp_path / 'run').exists()


def test_legacy_entrypoint_requires_explicit_development_flags(monkeypatch, capsys):
    monkeypatch.setattr('sys.argv', ['skin_fusion'])
    with pytest.raises(SystemExit) as error:
        skin_fusion.main()
    assert error.value.code == 2
    assert '--development-only' in capsys.readouterr().err
