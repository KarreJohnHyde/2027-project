"""Generated detector software controls; never medical performance evidence."""
import copy
import csv
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest
import torch

from ml_training import detect, detector_data as data, detector_development as trainer, development_run
from ml_training.common import sha256_file


class TinyDetector(torch.nn.Module):
    def __init__(self):
        super().__init__(); self.weight = torch.nn.Parameter(torch.tensor(1.))
    def forward(self, images, targets=None):
        if targets is not None:
            return {'loss': (self.weight * torch.stack([image.mean() for image in images]).mean()).square()}
        return [{'boxes': torch.tensor([[4., 4., 12., 12.]], device=self.weight.device),
                 'scores': self.weight.sigmoid().reshape(1)} for image in images]


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    root = tmp_path
    for name in ('dataset_registry', 'model_registry', 'originals'): root.joinpath(name).mkdir()
    rows = []
    for index, split in enumerate(['train'] * 5 + ['val'] * 2 + ['test'] * 2):
        path = root / f'image-{index}.png'; label = root / f'label-{index}.txt'
        Image.fromarray(np.random.default_rng(index).integers(0, 255, (16, 16, 3), dtype=np.uint8)).save(path)
        label.write_text('0 .5 .5 .5 .5' if split != 'test' else 'TEST_LABEL_MUST_NOT_BE_PARSED')
        rows.append({'entry': path.name, 'path': str(path), 'label_file': str(label), 'split': split, 'group_id': f'g{index}'})
    manifest = root / 'samples.csv'
    def write_rows():
        with manifest.open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys()); writer.writeheader(); writer.writerows(rows)
    write_rows()
    source = root / 'originals/model.pt'
    torch.save({'kind': 'object_detector', 'arch': 'fasterrcnn_resnet50_fpn_v2', 'state_dict': TinyDetector().state_dict(),
                'classes': ['target'], 'task_id': 'fixture', 'dataset_version': 'fixture-v1'}, source)
    for name in ('report.json', 'model-card.md'): root.joinpath('originals', name).write_text('ORIGINAL GENERATED SOFTWARE CONTROL')
    tasks = {'datasets': [{'id': 'fixture', 'labels': 'YOLO', 'license': {'name': 'GENERATED_SOFTWARE_CONTROL_ONLY'},
        'tasks': [{'task_id': 'fixture', 'type': 'DETECTION', 'training_eligible': True, 'validation_ready': True,
            'preparation': {'sample_manifest': str(manifest), 'dataset_version': 'fixture-v1'}}]}]}
    root.joinpath('dataset_registry/tasks.json').write_text(json.dumps(tasks))
    root.joinpath('model_registry/models.json').write_text(json.dumps({'models': [{'model_id': 'fixture', 'supported_classes': ['target'],
        'artifact_bundle': {'checkpoint_path': 'originals/model.pt', 'checkpoint_sha256': sha256_file(source),
            'evaluation_report_path': 'originals/report.json', 'model_card_path': 'originals/model-card.md', 'label_definition': {'source': 'YOLO', 'category': 'all'}}}]}))
    proof_dir = root / 'artifacts/proof'; proof_dir.parent.mkdir()
    data.audit_content(rows, manifest, proof_dir)
    proof = proof_dir / 'content-audit.json'
    monkeypatch.setattr(trainer, 'ROOT', root); monkeypatch.setattr(development_run, 'ROOT', root)
    monkeypatch.setattr(trainer, 'enforce_training_license', lambda *a: {'scope': 'GENERATED_SOFTWARE_CONTROL_ONLY'})
    monkeypatch.setattr(trainer, 'source_weight_rights', lambda *a: {'allowed': True, 'blockers': [], 'scope': 'GENERATED_SOFTWARE_CONTROL_ONLY'})
    monkeypatch.setattr(trainer, 'build_model', lambda *a: TinyDetector())
    def args(name='run'):
        return ['--task-id', 'fixture', '--model-id', 'fixture', '--display-name', 'GENERATED SOFTWARE CONTROL', '--modality', 'fixture', '--anatomy', 'fixture',
                '--development-only', '--output', str(root / 'artifacts' / name), '--content-audit', str(proof), '--epochs', '3', '--batch-size', '2', '--min-size', '16', '--max-size', '16']
    return SimpleNamespace(root=root, rows=rows, manifest=manifest, proof=proof, args=args, write_rows=write_rows, tasks=tasks)


def test_gradient_training_preserves_test_sources_and_all_candidate_roles(fixture):
    f = fixture; before = {path: sha256_file(path) for path in f.root.rglob('*') if path.is_file()}
    original_open = Image.open; original_read = Path.read_text
    test_images = {row['path'] for row in f.rows if row['split'] == 'test'}
    test_labels = {row['label_file'] for row in f.rows if row['split'] == 'test'}
    def guarded_image(path, *a, **kw):
        assert str(path) not in test_images
        return original_open(path, *a, **kw)
    def guarded_text(path, *a, **kw):
        assert str(path) not in test_labels
        return original_read(path, *a, **kw)
    with patch.object(Image, 'open', side_effect=guarded_image), patch.object(Path, 'read_text', guarded_text):
        assert detect.main(f.args()) == 0
    output = f.root / 'artifacts/run'; report = json.loads(output.joinpath('report.json').read_text())
    assert [row['training_images'] for row in report['history']] == [5, 5, 5]
    assert report['held_out_test']['status'] == 'NOT_EVALUATED' and not report['target_98_percent_qualified']
    assert all(sha256_file(path) == sha for path, sha in before.items())
    candidate = json.loads(output.joinpath('candidate.json').read_text())
    assert len(candidate['artifacts']) == 8 and not candidate['clinical_activation']
    assert all(sha256_file(output / row['path']) == row['sha256'] for row in candidate['artifacts'].values())
    state = torch.load(output / 'model.pt', weights_only=True)
    assert not torch.equal(state['state_dict']['weight'], torch.tensor(1.))
    assert len(json.loads(output.joinpath('predictions-validation.json').read_text())) == 2
    with pytest.raises(ValueError, match='NEW_OUTPUT_DIRECTORY_REQUIRED'): trainer.main(f.args())


def test_interrupted_epoch_resume_is_exact_and_resume_source_is_unchanged(fixture):
    f = fixture
    trainer.main(f.args('full'))
    trainer.main(f.args('partial') + ['--stop-after-epoch', '1'])
    source = f.root / 'artifacts/partial/resume-epoch-0001.pt'; before = sha256_file(source)
    assert not f.root.joinpath('artifacts/partial/candidate.json').exists()
    trainer.main(f.args('resumed') + ['--resume-from', str(source)])
    full = torch.load(f.root / 'artifacts/full/resume-epoch-0003.pt', weights_only=True)
    resumed = torch.load(f.root / 'artifacts/resumed/resume-epoch-0003.pt', weights_only=True)
    assert full['history'] == resumed['history'] and torch.equal(full['model']['weight'], resumed['model']['weight'])
    assert full['optimizer']['param_groups'] == resumed['optimizer']['param_groups']
    assert sha256_file(source) == before
    with pytest.raises(ValueError, match='RESUME_IDENTITY'):
        trainer.main(f.args('invalid-resume') + ['--resume-from', str(source), '--lr', '.005'])


def test_prepare_and_content_audit_never_construct_or_load_a_model(fixture, monkeypatch):
    f = fixture; monkeypatch.setattr(trainer, 'build_model', lambda *a: pytest.fail('Model built during preparation'))
    with patch.object(torch, 'load', side_effect=AssertionError('Checkpoint loaded')), patch.object(Image, 'open', side_effect=AssertionError('Image opened')):
        assert trainer.main(f.args('prepared') + ['--prepare-only']) == 0
    with patch.object(torch, 'load', side_effect=AssertionError('Checkpoint loaded')):
        assert trainer.main(f.args('audited') + ['--audit-only']) == 0
    audit = json.loads(f.root.joinpath('artifacts/audited/source-content-audit/content-audit.json').read_text())
    assert audit['statuses'] == {'DECODED': 9} and not audit['annotation_semantics_reviewed']


def test_rights_denial_precedes_data_read(fixture, monkeypatch):
    from ml_training.volumetric_manifest import enforce_training_license
    monkeypatch.setattr(trainer, 'enforce_training_license', enforce_training_license)
    monkeypatch.setattr(trainer, 'read_samples', lambda *a: pytest.fail('Data opened before permission gate'))
    with pytest.raises(PermissionError, match='not VERIFIED'): trainer.main(fixture.args())


def test_source_weight_rights_block_fit_but_not_preparation(fixture, monkeypatch):
    monkeypatch.setattr(trainer, 'source_weight_rights', lambda *a: {'allowed': False, 'blockers': ['WEIGHT_REVIEW_REQUIRED']})
    with pytest.raises(PermissionError, match='WEIGHT_REVIEW_REQUIRED'): trainer.main(fixture.args())
    assert trainer.main(fixture.args('prepared') + ['--prepare-only']) == 0


def test_metadata_leakage_is_checked_before_caps(fixture):
    f = fixture; f.rows[-1]['group_id'] = f.rows[0]['group_id']; f.write_rows()
    with pytest.raises(ValueError, match='CROSS_SPLIT_DETECTOR_IDENTITY'): trainer.main(f.args() + ['--max-train-samples', '2'])
    assert not f.root.joinpath('artifacts/run').exists()


def test_changed_test_annotation_bytes_fail_before_fitting(fixture):
    f = fixture; Path(f.rows[-1]['label_file']).write_text('CHANGED TEST LABEL BYTES')
    with pytest.raises(ValueError, match='ANNOTATIONS_CHANGED'): trainer.main(f.args())
    assert not f.root.joinpath('artifacts/run').exists()


def test_changed_test_image_and_pixel_copies_fail_closed(fixture):
    f = fixture; Path(f.rows[-1]['path']).write_bytes(Path(f.rows[0]['path']).read_bytes())
    with pytest.raises(ValueError, match='IMAGE_CHANGED'): trainer.main(f.args())
    data.audit_content(f.rows, f.manifest, f.root / 'artifacts/reviewed-copies')
    with pytest.raises(ValueError, match='PIXEL_COPIES_REQUIRE_CURATION'):
        trainer.main(f.args() + ['--content-audit', str(f.root / 'artifacts/reviewed-copies/content-audit.json')])


@pytest.mark.parametrize('line', ['0 .9 .5 .5 .5', '0 .5 .5 -.5 .5', '1.5 .5 .5 .5 .5', '0 nan .5 .5 .5', '0 .2 .2 .4 .4 .5', '0 .1 .1 1.1 .1 .1 .5'])
def test_yolo_invalid_targets_are_not_silently_clipped_or_dropped(fixture, line):
    row = fixture.rows[0]; Path(row['label_file']).write_text(line)
    with pytest.raises(ValueError): data.strict_targets([row], 'YOLO')


def test_yolo_empty_negative_and_explicit_class_merge_are_supported(fixture):
    row = fixture.rows[0]; path = Path(row['label_file'])
    path.write_text(''); assert data.strict_targets([row], 'YOLO')[0]['boxes'] == []
    path.write_text('2 .25 .25 .25 .25\n3 .5 .5 .5 .5')
    assert len(data.strict_targets([row], 'YOLO', yolo_classes={3})[0]['boxes']) == 1
    path.unlink()
    with pytest.raises(ValueError, match='EXPLICIT_YOLO_LABEL_FILE_REQUIRED'): data.strict_targets([row], 'YOLO')


def test_coco_selected_ids_filter_before_test_target_values_are_interpreted(fixture):
    f = fixture; row = {**f.rows[0], 'image_id': '1', 'annotation_file': str(f.root / 'coco.json')}
    payload = {'categories': [{'id': 9, 'name': 'target'}], 'images': [{'id': 1, 'file_name': Path(row['path']).name, 'width': 16, 'height': 16}],
        'annotations': [{'id': 1, 'image_id': 1, 'category_id': 9, 'bbox': [1., 1., 4., 4.]}, {'image_id': 999, 'bbox': 'PROTECTED_TEST_TARGET_MUST_NOT_BE_PARSED'}]}
    Path(row['annotation_file']).write_text(json.dumps(payload))
    assert data.strict_targets([row], 'COCO', 'target')[0]['boxes'] == [[1, 1, 5, 5]]
    payload['annotations'][0]['bbox'] = [-1., 1., 4., 4.]; Path(row['annotation_file']).write_text(json.dumps(payload))
    with pytest.raises(ValueError, match='NO_SILENT_CLIPPING'): data.strict_targets([row], 'COCO', 'target')
    with pytest.raises(ValueError, match='EXACT_COCO_CATEGORY'): data.strict_targets([row], 'COCO', 'nonexistent')


def test_coco_annotation_id_reused_on_another_image_is_kept_but_a_repeated_record_is_refused(fixture):
    f = fixture; coco = f.root / 'coco.json'
    rows = [{**f.rows[index], 'image_id': str(index + 1), 'annotation_file': str(coco)} for index in (0, 1)]
    images = [{'id': index + 1, 'file_name': Path(row['path']).name, 'width': 16, 'height': 16} for index, row in enumerate(rows)]
    annotations = [{'id': 1, 'image_id': 1, 'category_id': 9, 'bbox': [1., 1., 4., 4.]},
                   {'id': 1, 'image_id': 2, 'category_id': 9, 'bbox': [2., 2., 4., 4.]}]
    coco.write_text(json.dumps({'categories': [{'id': 9, 'name': 'target'}], 'images': images, 'annotations': annotations}))
    assert [item['boxes'] for item in data.strict_targets(rows, 'COCO', 'target')] == [[[1, 1, 5, 5]], [[2, 2, 6, 6]]]
    annotations.append({'id': 1, 'image_id': 2, 'category_id': 9, 'bbox': [8., 8., 4., 4.]})
    coco.write_text(json.dumps({'categories': [{'id': 9, 'name': 'target'}], 'images': images, 'annotations': annotations}))
    with pytest.raises(ValueError, match='UNIQUE_SELECTED_COCO_ANNOTATION_IDS_REQUIRED'): data.strict_targets(rows, 'COCO', 'target')


def test_score_sweep_preserves_full_precision_and_complete_ties():
    items = [{'width': 20, 'height': 20, 'boxes': [[1., 1., 5., 5.]]}]
    boxes = [{'bbox': [1., 1., 5., 5.], 'score': .91376123456789}, {'bbox': [10., 10., 15., 15.], 'score': .912}]
    sweep = trainer.threshold_sweep(items, [boxes])
    assert sweep['chosen']['threshold'] == .91376123456789 and sweep['chosen']['precision'] == 1.
    boxes[1]['score'] = boxes[0]['score']
    tied = trainer.threshold_sweep(items, [boxes])
    assert tied == trainer.threshold_sweep(items, [list(reversed(boxes))])
    assert tied['chosen']['tp'] == tied['chosen']['fp'] == 1
    assert tied['chosen']['f1'] == 2 / 3


def test_score_tie_matching_is_input_order_independent():
    items = [{'width': 20, 'height': 20, 'boxes': [[0., 0., 10., 10.], [4., 0., 14., 10.]]}]
    boxes = [{'bbox': [1., 0., 11., 10.], 'score': .8}, {'bbox': [0., 0., 10., 10.], 'score': .8}]
    a, b = trainer.threshold_sweep(items, [boxes]), trainer.threshold_sweep(items, [list(reversed(boxes))])
    assert a == b and a['chosen']['tp'] == 2


def test_undefined_detection_precision_remains_null():
    point = trainer.threshold_sweep([{'width': 10, 'height': 10, 'boxes': [[1, 1, 4, 4]]}], [[]])['chosen']
    assert point['precision'] is None and point['recall'] == 0 and point['f1'] == 0


def test_offline_builder_never_requests_pretrained_weights(monkeypatch):
    called = {}
    def constructor(**kwargs):
        called.update(kwargs)
        return SimpleNamespace(roi_heads=SimpleNamespace(box_predictor=SimpleNamespace(cls_score=SimpleNamespace(in_features=4))))
    monkeypatch.setattr(detect, 'fasterrcnn_resnet50_fpn_v2', constructor)
    monkeypatch.setattr(detect, 'FastRCNNPredictor', lambda *args: 'fixture_predictor')
    trainer.build_model(64, 96)
    assert called == {'weights': None, 'weights_backbone': None, 'min_size': 64, 'max_size': 96}


def test_operator_hold_is_enforced_through_dataset_alias(fixture, monkeypatch):
    from ml_training import authorization
    f = fixture; f.tasks['datasets'][0]['id'] = 'kits19'
    f.root.joinpath('dataset_registry/tasks.json').write_text(json.dumps(f.tasks))
    held = f.root / 'held-protocol.json'
    held.write_text(json.dumps({'state': 'BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW',
                               'operational_authorization': {'gpu_training_authorized': False}}))
    monkeypatch.setattr(authorization, 'PROTOCOL', held)
    monkeypatch.setattr(authorization, 'CPU_PROTOCOL', f.root / 'no-cpu-approval.json')
    with pytest.raises(PermissionError, match='BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW'):
        trainer.main(f.args() + ['--prepare-only'])
    assert not (f.root / 'artifacts/run').exists()


def test_readonly_audit_can_document_overlap_but_never_authorize_fitting(fixture):
    f = fixture; f.rows[-1]['group_id'] = f.rows[0]['group_id']; f.write_rows()
    output = f.root / 'artifacts/overlap-audit'
    audited = data.audit_content(f.rows, f.manifest, output, allow_recorded_overlap=True)
    assert audited['metadata_findings'] == ['CROSS_SPLIT_DETECTOR_IDENTITY:group_id']
    assert audited['statuses'] == {'DECODED': 9}
    with pytest.raises(ValueError, match='CROSS_SPLIT_DETECTOR_IDENTITY'):
        data.verify_content(output / 'content-audit.json', f.rows, f.manifest, current_bytes=True)


def test_missing_content_audit_cannot_fit_and_legacy_resume_write_flag_is_retired(fixture):
    args = fixture.args(); at = args.index('--content-audit'); del args[at:at+2]
    with pytest.raises(PermissionError, match='FULL_DETECTOR_CONTENT_AUDIT_REQUIRED'): trainer.main(args)
    assert trainer.main(args + ['--prepare-only']) == 0
    with pytest.raises(SystemExit): trainer.main(fixture.args('legacy') + ['--resume-file', str(fixture.root / 'external.pt')])
    assert not fixture.root.joinpath('external.pt').exists()


def test_protected_test_targets_are_rejected_before_any_image_is_opened(fixture):
    with patch.object(Image, 'open', side_effect=AssertionError('Test image opened')):
        with pytest.raises(ValueError, match='ONLY_DEVELOPMENT_TARGETS'):
            data.strict_targets([fixture.rows[-1]], 'YOLO')


def test_manifest_coco_identity_cannot_alias_distinct_source_rows(fixture):
    rows = copy.deepcopy(fixture.rows)
    for row in rows[:2]: row.update(annotation_file='same.json', image_id='1')
    with pytest.raises(ValueError, match='UNIQUE_COCO_MANIFEST_IMAGE_REFERENCE'): data.check_manifest(rows)


def test_rank_sweep_matches_exhaustive_operating_points():
    rng = np.random.default_rng(20261118)
    for repeat in range(50):
        items = [{'width': 24, 'height': 24, 'boxes': [[1., 1., 8., 8.], [8., 8., 16., 16.]]}]
        boxes = []
        for index in range(12):
            x, y = rng.integers(0, 17, size=2)
            boxes.append({'bbox': [float(x), float(y), float(x + 7), float(y + 7)], 'score': float(rng.choice([.2, .5, .913741234]))})
        canonical = sorted(boxes, key=lambda row: (-row['score'], tuple(row['bbox'])))
        sweep = trainer.threshold_sweep(items, [boxes])
        exhaustive = [detect.operating_point(items, [canonical], value) for value in sorted({row['score'] for row in boxes}, reverse=True)]
        assert sweep['candidates'] == exhaustive
        assert sweep['chosen'] == max(exhaustive, key=lambda row: (row['f1'], row['threshold']))


def test_registered_target_definition_cannot_silently_change(fixture):
    with pytest.raises(ValueError, match='TARGET_ONTOLOGY_MISMATCH'):
        trainer.main(fixture.args() + ['--class-name', 'different_target'])
    assert not fixture.root.joinpath('artifacts/run').exists()


def test_registered_initialization_is_refused_with_a_rebuilt_split(fixture, monkeypatch):
    """The registered checkpoint saw canonical training images that a rebuilt split may put in validation."""
    f = fixture
    monkeypatch.setattr(trainer, 'load_amendment', lambda *a: (f.manifest, [], {'kind': 'REBUILD', 'record': 'r', 'record_sha256': 'x'}))
    with pytest.raises(ValueError, match='REGISTERED_INITIALIZATION_INCOMPATIBLE_WITH_REBUILT_SPLIT'):
        trainer.main(f.args() + ['--split-amendment', str(f.root / 'rebuild.json')])
    assert not f.root.joinpath('artifacts/run').exists()


def test_resume_with_a_split_amendment_loads_under_weights_only(fixture, monkeypatch):
    """The Path-typed --split-amendment once entered the resume identity, so torch.load(weights_only=True) refused it."""
    f = fixture
    record = f.root / 'rebuild.json'; record.write_text('{"status": "PASSED"}')
    monkeypatch.setattr(trainer, 'load_amendment', lambda *a: (f.manifest, [], {'kind': 'REBUILD', 'record': str(record), 'record_sha256': sha256_file(record)}))
    amendment = ['--split-amendment', str(record), '--initialization', 'random']
    trainer.main(f.args('partial') + amendment + ['--stop-after-epoch', '1'])
    source = f.root / 'artifacts/partial/resume-epoch-0001.pt'
    trainer.main(f.args('resumed') + amendment + ['--resume-from', str(source)])
    final = torch.load(f.root / 'artifacts/resumed/resume-epoch-0003.pt', weights_only=True)
    assert final['epoch'] == 3 and final['identity']['config']['split_amendment'] == str(f.root / 'rebuild.json')


class MiniDetector(torch.nn.Module):
    """Parameter names of the torchvision detector, at toy size."""
    def __init__(self, classes, extra=False):
        super().__init__()
        self.backbone = torch.nn.Module(); self.backbone.body = torch.nn.Module()
        for name in ('conv1', 'layer1', 'layer2', 'layer4'): setattr(self.backbone.body, name, torch.nn.Linear(2, 2))
        self.roi_heads = torch.nn.Module(); self.roi_heads.box_predictor = torch.nn.Linear(2, classes)
        if extra: self.unexpected = torch.nn.Linear(1, 1)


def test_coco_initialization_comes_only_from_the_hash_checked_local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(torch.hub, 'get_dir', lambda: str(tmp_path))
    with pytest.raises(FileNotFoundError, match='COCO_DETECTOR_WEIGHTS_NOT_IN_LOCAL_CACHE'):
        trainer.cached_coco_detector_weights()
    name = Path(detect.FasterRCNN_ResNet50_FPN_V2_Weights.COCO_V1.url).name
    tmp_path.joinpath('checkpoints').mkdir(); tmp_path.joinpath('checkpoints', name).write_bytes(b'not the published weights')
    with pytest.raises(ValueError, match='COCO_DETECTOR_WEIGHTS_HASH_MISMATCH'):
        trainer.cached_coco_detector_weights()


def test_coco_initialization_replaces_only_the_class_head_and_freezes_the_stem(tmp_path):
    coco = MiniDetector(91); path = tmp_path / 'coco.pth'; torch.save(coco.state_dict(), path)
    model = MiniDetector(2); head = copy.deepcopy(model.roi_heads.box_predictor.state_dict())
    trainer.load_coco_initialization(model, path)
    assert torch.equal(model.backbone.body.layer2.weight, coco.backbone.body.layer2.weight)
    assert all(torch.equal(value, head[key]) for key, value in model.roi_heads.box_predictor.state_dict().items())
    trainable = {name for name, parameter in model.named_parameters() if parameter.requires_grad}
    assert {'backbone.body.layer2.weight', 'backbone.body.layer4.weight', 'roi_heads.box_predictor.weight'} <= trainable
    assert not trainable & {'backbone.body.conv1.weight', 'backbone.body.layer1.weight'}
    torch.save(MiniDetector(91, extra=True).state_dict(), path)
    with pytest.raises(ValueError, match='COCO_DETECTOR_INITIALIZATION_KEY_MISMATCH'):
        trainer.load_coco_initialization(MiniDetector(2), path)


def test_non_default_detector_arm_needs_a_protocol(fixture):
    f = fixture
    for extra in (['--arch', 'retinanet_v2'], ['--anchor-profile', 'v9-small']):
        with pytest.raises(ValueError, match='V9_ARM_REQUIRES_APPROVED_PROTOCOL'):
            trainer.main(f.args('arm-' + extra[1]) + extra + ['--initialization', 'random'])
