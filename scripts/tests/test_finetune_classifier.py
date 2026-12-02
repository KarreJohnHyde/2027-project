"""Final-block gradients, exact epoch recovery and reserved-image exclusion."""
import csv
import json
from pathlib import Path

import numpy as np
from PIL import Image
import pytest
import torch
from torch import nn

from ml_training import finetune_classifier as trainer
from ml_training.common import sha256_file


class TinyResNet(nn.Module):
    def __init__(self):
        super().__init__()
        self.stem = nn.Conv2d(3, 4, 1)
        self.bn = nn.BatchNorm2d(4)
        self.layer4 = nn.Sequential(nn.Conv2d(4, 4, 1), nn.BatchNorm2d(4), nn.ReLU())
        self.fc = nn.Linear(4, 3)

    def forward(self, image):
        return self.fc(self.layer4(self.bn(self.stem(image))).mean((2, 3)))


@pytest.fixture
def authorized_data(tmp_path, monkeypatch):
    classes = ['red', 'green', 'blue']
    rows = []
    for split, repeats in (('train', 3), ('val', 2)):
        for label, color in zip(classes, ((240, 10, 10), (10, 240, 10), (10, 10, 240))):
            for index in range(repeats):
                path = tmp_path / f'{split}-{label}-{index}.png'
                Image.new('RGB', (12, 12), color).save(path)
                rows.append({'entry': path.name, 'path': str(path), 'label': label, 'split': split, 'group_id': path.name})
    rows.append({'entry': 'reserved', 'path': str(tmp_path / 'TEST_MUST_NOT_OPEN.png'),
                 'label': 'TEST_LABEL_OUTSIDE_ONTOLOGY', 'split': 'test', 'group_id': 'reserved'})
    manifest = tmp_path / 'samples.csv'
    with manifest.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    torch.manual_seed(17)
    checkpoint = tmp_path / 'source.pt'
    torch.save({'state_dict': TinyResNet().state_dict(), 'arch': 'resnet18', 'classes': classes,
        'image_size': 8, 'normalization': {'mean': trainer.classify.MEAN, 'std': trainer.classify.STD},
        'dataset_version': 'test-v1', 'temperature': 1.0}, checkpoint)
    (tmp_path / 'model_registry').mkdir()
    (tmp_path / 'model_registry/models.json').write_text('preserved')
    source = {'model_id': 'fixture', 'task': 'image_classification', 'supported_classes': classes,
        'artifact_bundle': {'checkpoint_path': str(checkpoint), 'checkpoint_sha256': sha256_file(checkpoint),
            'split_manifest_path': str(manifest), 'dataset_version': 'test-v1',
            'preprocessing_version': 'rgb-resize114-centercrop-imagenetnorm-v1'}}
    monkeypatch.setattr(trainer, 'ROOT', tmp_path)
    for name in ('ml_training/finetune_classifier.py', 'ml_training/classify.py',
                 'ml_training/refit_classification_head.py', 'backend/app/services/evaluation_metrics.py'):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('synthetic test identity source')
    # __file__ binds the actual trainer; shared-code identities bind this fixture.
    monkeypatch.setattr(trainer.model_inference, '_load_registry', lambda: {'models': [source]})
    monkeypatch.setattr(trainer.model_inference, '_report', lambda _: {'dataset_id': 'fixture'})
    monkeypatch.setattr(trainer.model_inference, 'research_gate', lambda _: {'allowed': True})
    monkeypatch.setattr(trainer, '_resolve_artifact_path', Path)
    monkeypatch.setattr(trainer, 'enforce_training_license', lambda _: {'authorized': True})
    monkeypatch.setattr(trainer, 'require_training_authorization', lambda *_: None)
    monkeypatch.setattr(trainer, 'verify_content_audit', lambda *_: {'sha256': 'fixture-audit', 'status': 'COMPLETE_TEST_FIXTURE'})
    monkeypatch.setattr(trainer, 'environment', lambda: {'device': 'cpu'})
    monkeypatch.setattr(trainer.classify, 'build', lambda *_, **__: TinyResNet())
    monkeypatch.setattr(trainer.classify, 'fit_temperature', lambda *_: 1.0)
    return tmp_path, checkpoint, source


def test_only_final_block_and_head_receive_gradients_and_bn_statistics_stay_frozen():
    network = TinyResNet()
    parameters = trainer.final_block_parameters(network)
    before = trainer.frozen_state(network)
    optimizer = torch.optim.SGD(parameters, lr=0.1)
    loss = nn.CrossEntropyLoss()(network(torch.rand(3, 3, 8, 8)), torch.tensor([0, 1, 2]))
    loss.backward()
    assert network.stem.weight.grad is None and network.layer4[0].weight.grad is not None
    assert network.fc.weight.grad is not None
    optimizer.step()
    assert all(torch.equal(value, network.state_dict()[name]) for name, value in before.items())


def test_epoch_resume_matches_uninterrupted_training_and_never_opens_test(authorized_data, monkeypatch):
    root, checkpoint, _ = authorized_data
    original = sha256_file(checkpoint)
    settings = {'content_audit': root / 'audit.json', 'epochs': 2, 'batch_size': 3, 'threads': 1, 'rounds': 100}
    complete = trainer.run('fixture', root / 'complete', **settings)
    save = trainer.atomic_checkpoint
    calls = []

    def interrupt_after_epoch(path, state):
        save(path, state)
        calls.append(state['last_epoch'])
        if state['last_epoch'] == 1:
            raise RuntimeError('simulated interruption after persisted epoch')

    monkeypatch.setattr(trainer, 'atomic_checkpoint', interrupt_after_epoch)
    with pytest.raises(RuntimeError, match='simulated interruption'):
        trainer.run('fixture', root / 'resumed', **settings)
    assert calls == [0, 1]
    monkeypatch.setattr(trainer, 'atomic_checkpoint', save)
    recovered = trainer.run('fixture', root / 'resumed', resume=True, **settings)
    a = torch.load(root / 'complete/resume.pt', weights_only=True)
    b = torch.load(root / 'resumed/resume.pt', weights_only=True)
    assert all(torch.equal(value, b['model'][name]) for name, value in a['model'].items())
    assert complete['epochs'] == recovered['epochs']
    assert recovered['source_artifacts_unchanged'] and recovered['registry_unchanged']
    assert recovered['frozen_parameters_and_buffers_unchanged'] and recovered['test_images_opened'] == 0
    assert recovered['portable_parity']['argmax_disagreements'] == 0
    assert recovered['candidate_validation']['n'] == 6
    assert sha256_file(checkpoint) == original
    with pytest.raises(ValueError, match='RUN_ALREADY_COMPLETED'):
        trainer.run('fixture', root / 'resumed', resume=True, **settings)


def test_resume_rechecks_rights_before_loading_recovery_state(authorized_data, monkeypatch):
    root, _, _ = authorized_data
    def deny(_):
        raise PermissionError('rights revoked')
    monkeypatch.setattr(trainer, 'enforce_training_license', deny)
    with pytest.raises(PermissionError, match='rights revoked'):
        trainer.run('fixture', root / 'unavailable', content_audit=root / 'audit.json', resume=True)
    assert not (root / 'unavailable').exists()


def test_resume_rejects_changed_optimization_protocol(authorized_data):
    root, _, _ = authorized_data
    out = root / 'run'
    out.mkdir()
    (out / 'protocol.json').write_text(json.dumps({'identity': {'learning_rate': 0.5}}))
    with pytest.raises(ValueError, match='RESUME_IDENTITY_OR_SETTINGS_MISMATCH'):
        trainer.run('fixture', out, content_audit=root / 'audit.json', resume=True)


@pytest.mark.parametrize('rate', [float('nan'), float('inf'), 0, -0.1, 0.1])
def test_invalid_learning_rates_are_rejected_before_loading_sources(tmp_path, rate):
    with pytest.raises(ValueError, match='FINITE_LEARNING_RATE'):
        trainer.run('unknown', tmp_path / 'out', content_audit=tmp_path / 'absent', learning_rate=rate)
