"""Generated detector software controls for the V9 ARCADE protocol arms; never medical performance evidence."""
import hashlib

import pytest
import torch

from ml_training import detector_development as trainer


def anchor_counts(model):
    return model.rpn.anchor_generator.num_anchors_per_location()


def test_default_profile_keeps_torchvision_anchors():
    model = trainer.build_model(64, 96)
    assert anchor_counts(model) == [3] * 5
    assert model.rpn.head.cls_logits.out_channels == 3


def test_v9_small_profile_matches_the_registered_protocol():
    model = trainer.build_model(64, 96, anchor_profile='v9-small')
    generator = model.rpn.anchor_generator
    assert [list(sizes) for sizes in generator.sizes] == [[8], [16], [32], [64], [128]]
    assert all(list(ratios) == [0.25, 0.5, 1.0, 2.0, 4.0] for ratios in generator.aspect_ratios)
    assert anchor_counts(model) == [5] * 5
    assert model.rpn.head.cls_logits.out_channels == 5 and model.rpn.head.bbox_pred.out_channels == 20
    model.eval()
    with torch.no_grad():
        output = model([torch.rand(3, 64, 80)])
    assert set(output[0]) == {'boxes', 'labels', 'scores'}


def test_unknown_anchor_profile_is_refused():
    with pytest.raises(ValueError, match='UNKNOWN_ANCHOR_PROFILE'):
        trainer.build_model(64, 96, anchor_profile='wide')


def test_coco_initialization_with_small_anchors_reinitializes_only_shape_dependent_rpn_layers(tmp_path):
    torch.manual_seed(0)
    coco = trainer.build_model(64, 96)
    coco.roi_heads.box_predictor = trainer.detect.FastRCNNPredictor(coco.roi_heads.box_predictor.cls_score.in_features, 91)
    path = tmp_path / 'coco.pth'; torch.save(coco.state_dict(), path)
    torch.manual_seed(1)
    model = trainer.build_model(64, 96, anchor_profile='v9-small')
    fresh_logits = model.rpn.head.cls_logits.weight.detach().clone()
    trainer.load_coco_initialization(model, path, anchor_profile='v9-small')
    assert torch.equal(model.rpn.head.conv[0][0].weight, coco.rpn.head.conv[0][0].weight)
    assert torch.equal(model.backbone.body.layer3[0].conv1.weight, coco.backbone.body.layer3[0].conv1.weight)
    assert torch.equal(model.rpn.head.cls_logits.weight, fresh_logits)
    with pytest.raises(ValueError, match='COCO_DETECTOR_INITIALIZATION_KEY_MISMATCH'):
        trainer.load_coco_initialization(trainer.build_model(64, 96, anchor_profile='v9-small'), path)


def test_validation_halves_follow_the_protocol_rule_and_never_split_a_group():
    rows = [{'entry': f'e{index}', 'split': 'val', 'group_id': str(index // 2)} for index in range(40)]
    rows += [{'entry': 't0', 'split': 'train', 'group_id': '99'}]
    select, confirm = trainer.validation_halves(rows, 'arcade-stenosis-v9:')
    assert select and confirm and not {r['entry'] for r in select} & {r['entry'] for r in confirm}
    assert len(select) + len(confirm) == 40
    for row in select:
        assert int(hashlib.sha256(f"arcade-stenosis-v9:{row['group_id']}".encode()).hexdigest(), 16) % 2 == 0
    assert not {r['group_id'] for r in select} & {r['group_id'] for r in confirm}
    with pytest.raises(ValueError, match='VALIDATION_GROUP_REQUIRED'):
        trainer.validation_halves([{'entry': 'x', 'split': 'val', 'group_id': ''}], 'arcade-stenosis-v9:')


def test_fixed_operating_point_uses_only_boxes_at_or_above_the_cutoff():
    items = [{'entry': 'a', 'boxes': [[0, 0, 10, 10]], 'width': 32, 'height': 32}]
    predicted = [[{'bbox': [0, 0, 10, 10], 'score': .9}, {'bbox': [20, 20, 30, 30], 'score': .2}]]
    point = trainer.fixed_operating_point(items, predicted, .5)
    assert (point['tp'], point['fp'], point['fn']) == (1, 0, 0) and point['threshold'] == .5
    point = trainer.fixed_operating_point(items, predicted, .1)
    assert (point['tp'], point['fp'], point['fn']) == (1, 1, 0)
    point = trainer.fixed_operating_point(items, predicted, .95)
    assert (point['tp'], point['fp'], point['fn']) == (0, 0, 1)


def _protocol(**changes):
    protocol = {'protocol_id': 'p', 'task_id': 't', 'model_id': 'm', 'state': 'RUNS_APPROVED', 'runs_approved': True,
                'data': {'corrected_split': {'amendment_record_sha256': 'a' * 64, 'validation_select_salt': 's:'}},
                'training': {'detector_anchor_profile': 'v9-small'}}
    protocol.update(changes)
    return protocol


def _run(**changes):
    run = {'task_id': 't', 'model_id': 'm', 'amendment_sha256': 'a' * 64, 'salt': 's:', 'anchor_profile': 'v9-small', 'training': True}
    run.update(changes)
    return run


def test_protocol_guard_accepts_an_approved_matching_run():
    assert trainer.check_protocol(_protocol(), **_run()) == {'protocol_id': 'p', 'state': 'RUNS_APPROVED', 'candidate': 'fasterrcnn_resnet50_fpn_v2_small_anchors'}


@pytest.mark.parametrize('protocol, run, code', [
    (_protocol(state='PROPOSED_AWAITING_OWNER_APPROVAL', runs_approved=False), _run(), 'PROTOCOL_RUNS_NOT_APPROVED'),
    (_protocol(runs_approved=False), _run(), 'PROTOCOL_RUNS_NOT_APPROVED'),
    (_protocol(), _run(task_id='x'), 'PROTOCOL_TASK_OR_MODEL_MISMATCH'),
    (_protocol(), _run(model_id='x'), 'PROTOCOL_TASK_OR_MODEL_MISMATCH'),
    (_protocol(), _run(amendment_sha256=None), 'PROTOCOL_SPLIT_AMENDMENT_MISMATCH'),
    (_protocol(), _run(salt='other:'), 'PROTOCOL_VALIDATION_SALT_MISMATCH'),
    (_protocol(), _run(anchor_profile='default'), 'PROTOCOL_ANCHOR_PROFILE_MISMATCH'),
])
def test_protocol_guard_refuses_unapproved_or_mismatched_runs(protocol, run, code):
    with pytest.raises((PermissionError, ValueError), match=code):
        trainer.check_protocol(protocol, **run)


def test_protocol_guard_lets_an_unapproved_protocol_prepare_only():
    protocol = _protocol(state='PROPOSED_AWAITING_OWNER_APPROVAL', runs_approved=False)
    assert trainer.check_protocol(protocol, **_run(training=False))['state'] == 'PROPOSED_AWAITING_OWNER_APPROVAL'

def test_retinanet_arm_builds_trains_one_step_and_predicts():
    model = trainer.build_model(64, 96, arch='retinanet_v2')
    assert model.head.classification_head.num_classes == 2
    model.train()
    losses = model([torch.rand(3, 64, 80)], [{'boxes': torch.tensor([[10., 10., 30., 40.]]), 'labels': torch.tensor([1])}])
    assert set(losses) == {'classification', 'bbox_regression'} and all(torch.isfinite(v) for v in losses.values())
    model.eval()
    with torch.no_grad():
        assert set(model([torch.rand(3, 64, 80)])[0]) == {'boxes', 'labels', 'scores'}
    with pytest.raises(ValueError, match='DEFAULT_ANCHORS'):
        trainer.build_model(64, 96, 'v9-small', arch='retinanet_v2')


def test_retinanet_coco_initialisation_keeps_all_but_the_class_logits(tmp_path):
    from torchvision.models.detection import retinanet_resnet50_fpn_v2

    coco = retinanet_resnet50_fpn_v2(weights=None, weights_backbone=None, min_size=64, max_size=96)
    path = tmp_path / 'coco.pth'; torch.save(coco.state_dict(), path)
    model = trainer.build_model(64, 96, arch='retinanet_v2')
    trainer.load_coco_initialization(model, path, arch='retinanet_v2')
    state = model.state_dict()
    assert torch.equal(state['head.regression_head.bbox_reg.weight'], coco.state_dict()['head.regression_head.bbox_reg.weight'])
    assert state['head.classification_head.cls_logits.weight'].shape[0] == 2 * model.head.classification_head.num_anchors
    assert not model.backbone.body.layer1[0].conv1.weight.requires_grad and model.backbone.body.layer4[0].conv1.weight.requires_grad


def test_protocol_binds_each_arm_to_its_named_candidate():
    protocol = {'task_id': 't', 'model_id': 'm', 'state': 'RUNS_APPROVED', 'runs_approved': True,
                'training': {'detector_anchor_profile': 'v9-small',
                             'candidates': ['fasterrcnn_resnet50_fpn_v2_small_anchors', 'retinanet_resnet50_fpn_v2_focal']}}
    common = dict(task_id='t', model_id='m', amendment_sha256=None, salt=None, training=True)
    assert trainer.check_protocol(protocol, anchor_profile='v9-small', **common)['candidate'] == 'fasterrcnn_resnet50_fpn_v2_small_anchors'
    assert trainer.check_protocol(protocol, anchor_profile='default', arch='retinanet_v2', **common)['candidate'] == 'retinanet_resnet50_fpn_v2_focal'
    with pytest.raises(ValueError, match='CANDIDATE'):
        trainer.check_protocol(protocol, anchor_profile='default', **common)


def test_serving_refuses_detectors_it_cannot_rebuild(tmp_path):
    import sys
    sys.path.insert(0, str(trainer.ROOT / 'backend'))
    from app.services import model_inference

    for payload in ({'kind': 'object_detector', 'arch': 'retinanet_resnet50_fpn_v2', 'min_size': 64, 'max_size': 96},
                    {'kind': 'object_detector', 'arch': 'fasterrcnn_resnet50_fpn_v2', 'anchors': {'sizes': [8]}, 'min_size': 64, 'max_size': 96},
                    {'kind': 'image_classifier', 'arch': 'convnext_tiny', 'classes': ['a', 'b']}):
        path = tmp_path / 'payload.pt'; torch.save(payload, path)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        model_inference._load.cache_clear()
        with pytest.raises(model_inference.InferenceNotPermitted, match='UNSUPPORTED'):
            model_inference._load('x', str(path), digest)


def test_predict_keeps_only_target_label_boxes(tmp_path):
    """A sigmoid-head detector (RetinaNet) can return label 0; those boxes must not count as target predictions."""
    import torch
    from PIL import Image
    from ml_training import detect

    path = tmp_path / "x.png"; Image.new("RGB", (8, 8)).save(path)

    class Stub(torch.nn.Module):
        def forward(self, tensors):
            return [{"boxes": torch.tensor([[0., 0., 4., 4.], [1., 1., 5., 5.]]), "scores": torch.tensor([.9, .8]),
                     "labels": torch.tensor([0, 1])} for _ in tensors]

    predicted = detect.predict(Stub(), [{"path": path}], torch.device("cpu"))
    assert predicted == [[{"bbox": [1.0, 1.0, 5.0, 5.0], "score": pytest.approx(0.8)}]]
