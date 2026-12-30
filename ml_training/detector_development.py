"""Isolated, offline detector development with strict references and epoch recovery."""
from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
from collections import defaultdict
import copy
import hashlib
import json
import math
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import DataLoader

from ml_training import detect
from ml_training.authorization import require_training_authorization
from ml_training.classification_development import source_weight_rights
from ml_training.common import ROOT, read_samples, seed_worker, set_seed, sha256_file
from ml_training.coronary_split_audit import load_amendment
from ml_training.development_run import DevelopmentRun
from ml_training.detector_data import audit_content, check_manifest, strict_targets, verify_content
from ml_training.volumetric_manifest import enforce_training_license


def threshold_sweep(items, predictions):
    """Greedy IoU matching once; evaluate only complete score ties, without rounding."""
    if len(items) != len(predictions): raise ValueError('ONE_PREDICTION_LIST_PER_REFERENCE_IMAGE_REQUIRED')
    events = defaultdict(lambda: [0, 0])
    for item, boxes in zip(items, predictions):
        for box in boxes:
            if (not math.isfinite(box['score']) or not 0 <= box['score'] <= 1 or len(box['bbox']) != 4
                    or not all(math.isfinite(v) for v in box['bbox'])): raise ValueError('FINITE_DETECTION_PREDICTIONS_REQUIRED')
            x1, y1, x2, y2 = box['bbox']
            if not (0 <= x1 < x2 <= item['width'] and 0 <= y1 < y2 <= item['height']): raise ValueError('IN_BOUNDS_DETECTION_PREDICTIONS_REQUIRED')
        unmatched = set(range(len(item['boxes'])))
        for box in sorted(boxes, key=lambda row: (-row['score'], tuple(row['bbox']))):
            best = max(sorted(unmatched), key=lambda index: detect.iou(box['bbox'], item['boxes'][index]), default=None)
            positive = best is not None and detect.iou(box['bbox'], item['boxes'][best]) >= .5
            if positive: unmatched.remove(best)
            events[float(box['score'])][0 if positive else 1] += 1
    tp = fp = 0; total = sum(len(item['boxes']) for item in items)
    def point(threshold):
        fn = total - tp
        return {'threshold': threshold, 'tp': tp, 'fp': fp, 'fn': fn, 'precision': tp / (tp + fp) if tp + fp else None,
                'recall': tp / total if total else None, 'f1': 2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None}
    candidates = [] if events else [point(1.)]
    for score in sorted(events, reverse=True):
        tp += events[score][0]; fp += events[score][1]; candidates.append(point(score))
    chosen = max(candidates, key=lambda row: (row['f1'] if row['f1'] is not None else -1, row['threshold']))
    return {'chosen': chosen, 'candidates': candidates, 'matching': 'IoU >= 0.5; descending score, then bbox coordinates; one-to-one',
            'criterion': 'maximum reused-validation F1, higher cutoff breaks equal F1', 'calibrated_probability': False}


def fixed_operating_point(items, predictions, threshold):
    """Counts at one cutoff chosen elsewhere: only boxes scoring at or above it, matched as in threshold_sweep."""
    kept = [[box for box in boxes if box['score'] >= threshold] for boxes in predictions]
    return {**threshold_sweep(items, kept)['candidates'][-1], 'threshold': threshold}


# Anchor profiles. 'v9-small' is the anchor set registered in
# docs/validation/protocols/arcade-stenosis-highres-v9.json (training.anchor_sizes_px, training.anchor_aspect_ratios).
ANCHOR_PROFILES = {'default': None,
                   'v9-small': {'sizes': (8, 16, 32, 64, 128), 'aspect_ratios': (0.25, 0.5, 1.0, 2.0, 4.0)}}
# RPN layers whose shape depends on the number of anchors per location; they cannot take COCO values when it changes.
ANCHOR_SHAPED_RPN = ('rpn.head.cls_logits.', 'rpn.head.bbox_pred.')
# Detector architectures; the checkpoint records the name, and serving refuses any it cannot rebuild.
ARCHS = {'fasterrcnn_v2': 'fasterrcnn_resnet50_fpn_v2', 'retinanet_v2': 'retinanet_resnet50_fpn_v2'}
# V9 protocol candidate each (architecture, anchor profile) runs as.
PROTOCOL_CANDIDATES = {('fasterrcnn_v2', 'v9-small'): 'fasterrcnn_resnet50_fpn_v2_small_anchors',
                       ('retinanet_v2', 'default'): 'retinanet_resnet50_fpn_v2_focal'}
RETINANET_CLASS_LOGITS = ('head.classification_head.cls_logits.',)


def build_retinanet(min_size, max_size):
    """torchvision RetinaNet v2 (focal loss built in) with a background + target classification output."""
    from functools import partial

    from torchvision.models.detection import retinanet_resnet50_fpn_v2
    from torchvision.models.detection.retinanet import RetinaNetClassificationHead

    model = retinanet_resnet50_fpn_v2(weights=None, weights_backbone=None, min_size=min_size, max_size=max_size)
    anchors = model.head.classification_head.num_anchors
    model.head.classification_head = RetinaNetClassificationHead(model.backbone.out_channels, anchors, 2,
                                                                 norm_layer=partial(torch.nn.GroupNorm, 32))
    return model


def build_model(min_size, max_size, anchor_profile='default', arch='fasterrcnn_v2'):
    if anchor_profile not in ANCHOR_PROFILES: raise ValueError('UNKNOWN_ANCHOR_PROFILE')
    if arch not in ARCHS: raise ValueError('UNKNOWN_DETECTOR_ARCH')
    if arch == 'retinanet_v2':
        if anchor_profile != 'default': raise ValueError('RETINANET_USES_DEFAULT_ANCHORS')
        return build_retinanet(min_size, max_size)
    model = detect.fasterrcnn_resnet50_fpn_v2(weights=None, weights_backbone=None, min_size=min_size, max_size=max_size)
    model.roi_heads.box_predictor = detect.FastRCNNPredictor(model.roi_heads.box_predictor.cls_score.in_features, 2)
    anchors = ANCHOR_PROFILES[anchor_profile]
    if anchors:
        from torchvision.models.detection.anchor_utils import AnchorGenerator
        from torchvision.models.detection.rpn import RPNHead
        model.rpn.anchor_generator = AnchorGenerator(tuple((size,) for size in anchors['sizes']),
                                                     (anchors['aspect_ratios'],) * len(anchors['sizes']))
        # torchvision's v2 RPN head uses two 3x3 convolutions; only the anchor count changes.
        model.rpn.head = RPNHead(model.backbone.out_channels, len(anchors['aspect_ratios']), conv_depth=2)
    return model


def validation_halves(rows, salt, *, group_field='group_id'):
    """Use the frozen hash rule and refuse leakage across any known duplicate component."""
    if group_field not in {'group_id', 'audit_component'}:
        raise ValueError('INVALID_VALIDATION_GROUP_FIELD')
    select, confirm = [], []
    sides = {}
    has_components = any('audit_component' in row for row in rows if row['split'] == 'val')
    for row in rows:
        if row['split'] != 'val': continue
        group = str(row.get(group_field) or '').strip()
        if not group: raise ValueError('VALIDATION_GROUP_REQUIRED')
        even = int(hashlib.sha256(f'{salt}{group}'.encode()).hexdigest(), 16) % 2 == 0
        for key in (('group_id', 'audit_component') if has_components else ('group_id',)):
            identity = str(row.get(key) or '').strip()
            if not identity:
                raise ValueError('COMPLETE_VALIDATION_GROUP_IDENTITIES_REQUIRED')
            if sides.setdefault((key, identity), even) != even:
                raise ValueError(f'SELECT_CONFIRM_IDENTITY_OVERLAP:{key}')
        (select if even else confirm).append(row)
    return select, confirm


COCO_TRAINABLE_BACKBONE = ('layer2', 'layer3', 'layer4')  # torchvision's default for pretrained weights (3 trainable layers)


def cached_coco_detector_weights(arch='fasterrcnn_v2'):
    """torchvision's COCO-pretrained detector (Faster R-CNN v2 or RetinaNet v2) from the local torch cache only, never
    downloaded here; the file name carries the first eight hex digits of its SHA-256, as torch.hub checks it."""
    if arch == 'retinanet_v2':
        from torchvision.models.detection import RetinaNet_ResNet50_FPN_V2_Weights as weights
        label, replaced = 'torchvision RetinaNet_ResNet50_FPN_V2_Weights.COCO_V1', 'head.classification_head.cls_logits (91 COCO classes -> background + target)'
    else:
        weights = detect.FasterRCNN_ResNet50_FPN_V2_Weights
        label, replaced = 'torchvision FasterRCNN_ResNet50_FPN_V2_Weights.COCO_V1', 'roi_heads.box_predictor (91 COCO classes -> background + target)'
    name = Path(weights.COCO_V1.url).name
    path = Path(torch.hub.get_dir()) / 'checkpoints' / name
    if not path.is_file(): raise FileNotFoundError('COCO_DETECTOR_WEIGHTS_NOT_IN_LOCAL_CACHE')
    digest = sha256_file(path)
    if not digest.startswith(name.rsplit('-', 1)[1].split('.')[0]): raise ValueError('COCO_DETECTOR_WEIGHTS_HASH_MISMATCH')
    return {'weights': label, 'path': str(path), 'sha256': digest, 'downloads': False, 'replaced': replaced,
            'trainable_backbone_layers': list(COCO_TRAINABLE_BACKBONE)}


def load_coco_initialization(model, path, anchor_profile='default', arch='fasterrcnn_v2'):
    """Every COCO tensor except the class-specific output layer (Faster R-CNN box predictor, RetinaNet class logits),
    which stays newly initialised; with a non-default anchor profile the anchor-shaped RPN output layers stay newly
    initialised too. Then torchvision's fine-tuning default: the backbone stem and layer1 do not train."""
    if arch == 'retinanet_v2': fresh = RETINANET_CLASS_LOGITS
    else: fresh = ('roi_heads.box_predictor.',) + (ANCHOR_SHAPED_RPN if ANCHOR_PROFILES.get(anchor_profile) else ())
    state = {key: value for key, value in torch.load(path, map_location='cpu', weights_only=True).items()
             if not key.startswith(fresh)}
    try: result = model.load_state_dict(state, strict=False)
    except RuntimeError as error: raise ValueError('COCO_DETECTOR_INITIALIZATION_KEY_MISMATCH') from error
    head = {key for key in model.state_dict() if key.startswith(fresh)}
    if result.unexpected_keys or set(result.missing_keys) != head: raise ValueError('COCO_DETECTOR_INITIALIZATION_KEY_MISMATCH')
    trainable = tuple(f'backbone.body.{layer}.' for layer in COCO_TRAINABLE_BACKBONE)
    for name, parameter in model.named_parameters():
        if name.startswith('backbone.body.') and not name.startswith(trainable): parameter.requires_grad_(False)


def check_protocol(protocol, *, task_id, model_id, amendment_sha256, salt, anchor_profile, training, arch='fasterrcnn_v2'):
    """A run under a registered protocol must match it; training also needs the owner's run approval recorded in it.
    The registered anchor profile binds the Faster R-CNN arm; a protocol that names candidates must name this arm's."""
    if protocol.get('task_id') != task_id or protocol.get('model_id') != model_id: raise ValueError('PROTOCOL_TASK_OR_MODEL_MISMATCH')
    candidates = protocol.get('training', {}).get('candidates')
    candidate = PROTOCOL_CANDIDATES.get((arch, anchor_profile))
    if candidates is not None and candidate not in candidates: raise ValueError('PROTOCOL_CANDIDATE_MISMATCH')
    split = protocol.get('data', {}).get('corrected_split')
    if split:
        if amendment_sha256 != split.get('amendment_record_sha256'): raise ValueError('PROTOCOL_SPLIT_AMENDMENT_MISMATCH')
        if salt != split.get('validation_select_salt'): raise ValueError('PROTOCOL_VALIDATION_SALT_MISMATCH')
    if arch == 'fasterrcnn_v2' and anchor_profile != protocol.get('training', {}).get('detector_anchor_profile', anchor_profile):
        raise ValueError('PROTOCOL_ANCHOR_PROFILE_MISMATCH')
    if training and (protocol.get('state') != 'RUNS_APPROVED' or protocol.get('runs_approved') is not True):
        raise PermissionError(f"PROTOCOL_RUNS_NOT_APPROVED: state is {protocol.get('state')!r}; use --prepare-only to check the setup")
    return {'protocol_id': protocol.get('protocol_id'), 'state': protocol.get('state'), 'candidate': candidate}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('task-id', 'model-id', 'display-name', 'modality', 'anatomy'): parser.add_argument('--' + name, required=True)
    parser.add_argument('--development-only', action='store_true', required=True)
    parser.add_argument('--output', type=Path, required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--prepare-only', action='store_true')
    mode.add_argument('--audit-only', action='store_true')
    parser.add_argument('--content-audit', type=Path)
    parser.add_argument('--split-amendment', type=Path, help='PASSED record from ml_training.coronary_split_audit; the canonical manifest is never edited')
    parser.add_argument('--initialization', choices=('registered', 'random', 'coco'), default='registered',
                        help='coco: torchvision COCO-pretrained weights from the local cache only (never downloaded)')
    parser.add_argument('--category')
    parser.add_argument('--yolo-classes')
    parser.add_argument('--class-name')
    parser.add_argument('--allow-flip', action='store_true')
    parser.add_argument('--epochs', type=int, default=20)
    parser.add_argument('--batch-size', type=int, default=1)
    parser.add_argument('--lr', type=float, default=.001)
    parser.add_argument('--min-size', type=int, default=512)
    parser.add_argument('--max-size', type=int, default=1024)
    parser.add_argument('--workers', type=int, default=0)
    parser.add_argument('--threads', type=int, default=2)
    parser.add_argument('--device', choices=('cpu', 'cuda'), default='cpu')
    parser.add_argument('--seed', type=int, default=20261024)
    parser.add_argument('--exploratory', action='store_true')
    parser.add_argument('--max-train-samples', type=int, default=0)
    parser.add_argument('--max-val-samples', type=int, default=0)
    parser.add_argument('--resume-from', type=Path, help='Read an isolated prior epoch state; never overwrite it')
    parser.add_argument('--stop-after-epoch', type=int, help='Controlled interruption; planned epochs remain unchanged')
    parser.add_argument('--anchor-profile', choices=tuple(ANCHOR_PROFILES), default='default')
    parser.add_argument('--arch', choices=tuple(ARCHS), default='fasterrcnn_v2',
                        help='retinanet_v2: torchvision RetinaNet v2 (focal loss, default anchors); needs --initialization coco or random')
    parser.add_argument('--validation-select-salt', help="Select on the validation half where sha256(salt + group_id) "
                        "is even; score the other half once, at the cutoff chosen on the select half")
    parser.add_argument('--protocol', type=Path, help='Registered training protocol JSON; training needs its recorded run approval')
    args = parser.parse_args(argv)
    if args.anchor_profile != 'default' and args.initialization == 'registered':
        parser.error('A registered checkpoint uses the default anchors; use --initialization coco or random')
    if args.arch != 'fasterrcnn_v2' and args.initialization == 'registered':
        parser.error('The registered checkpoint is a Faster R-CNN; use --initialization coco or random')
    if args.arch == 'retinanet_v2' and args.anchor_profile != 'default':
        parser.error('RetinaNet uses its default anchors')
    if (min(args.epochs, args.batch_size, args.min_size, args.max_size, args.threads) < 1 or args.min_size > args.max_size
            or min(args.workers, args.max_train_samples, args.max_val_samples) < 0 or not math.isfinite(args.lr) or args.lr <= 0
            or args.stop_after_epoch is not None and not 1 <= args.stop_after_epoch <= args.epochs): parser.error('Valid positive detector settings and nonnegative sample caps required')
    require_training_authorization(args.model_id, args.task_id)
    tasks_path, registry_path = ROOT / 'dataset_registry/tasks.json', ROOT / 'model_registry/models.json'
    tasks = json.loads(tasks_path.read_text(encoding='utf-8'))
    matches = [(d, t) for d in tasks['datasets'] for t in d['tasks'] if t['task_id'] == args.task_id]
    if len(matches) != 1: raise ValueError('EXACT_CANONICAL_DETECTOR_TASK_REQUIRED')
    dataset, task = matches[0]
    require_training_authorization(args.model_id, dataset['id'])
    if task.get('type') != 'DETECTION' or dataset.get('labels') not in {'COCO', 'YOLO'}: raise ValueError('SUPPORTED_DETECTOR_TASK_REQUIRED')
    if task.get('training_eligible') is not True: raise PermissionError('DETECTOR_DATASET_NOT_TRAINING_ELIGIBLE')
    rights = enforce_training_license({'dataset_id': dataset['id']}, tasks_path)
    if task.get('validation_ready') is not True and not args.exploratory: raise PermissionError('EXPLORATORY_DETECTOR_OPT_IN_REQUIRED')
    prep = task['preparation']; manifest = Path(prep['sample_manifest'])
    canonical_manifest, amendment = manifest, None
    if args.split_amendment:
        manifest, _, amendment = load_amendment(args.split_amendment, canonical_manifest)
        if amendment.get('kind') == 'REBUILD' and args.initialization == 'registered':
            raise ValueError('REGISTERED_INITIALIZATION_INCOMPATIBLE_WITH_REBUILT_SPLIT')
    originals = {str(path): sha256_file(path) for path in (tasks_path, registry_path, manifest)}
    if amendment:
        originals[str(canonical_manifest)] = sha256_file(canonical_manifest); originals[amendment['record']] = amendment['record_sha256']
    protocol_record = None
    if (args.arch != 'fasterrcnn_v2' or args.anchor_profile != 'default') and not args.protocol and not args.prepare_only and not args.audit_only:
        raise ValueError('V9_ARM_REQUIRES_APPROVED_PROTOCOL: --arch/--anchor-profile other than the default need --protocol')
    if args.protocol:
        protocol = json.loads(args.protocol.read_text(encoding='utf-8'))
        protocol_record = {**check_protocol(protocol, task_id=args.task_id, model_id=args.model_id,
            amendment_sha256=amendment and amendment['record_sha256'], salt=args.validation_select_salt,
            anchor_profile=args.anchor_profile, training=not args.prepare_only and not args.audit_only, arch=args.arch),
            'path': str(args.protocol), 'sha256': sha256_file(args.protocol)}
    all_rows = read_samples(manifest); check_manifest(all_rows)
    rows = detect.development_rows(all_rows, enabled=True, seed=args.seed, max_train=args.max_train_samples, max_val=args.max_val_samples)
    if not all(any(row['split'] == split for row in rows) for split in ('train', 'val')): raise ValueError('NONEMPTY_DETECTOR_DEVELOPMENT_PARTITIONS_REQUIRED')
    confirm_entries = set()
    if args.validation_select_salt:
        split_rule = protocol.get('data', {}).get('corrected_split', {}) if args.protocol else {}
        _, confirm_rows = validation_halves(all_rows, args.validation_select_salt,
                                           group_field=split_rule.get('validation_group_field', 'group_id'))
        validation_entries = {row['entry'] for row in rows if row['split'] == 'val'}
        confirm_entries = validation_entries.intersection(row['entry'] for row in confirm_rows)
        if not confirm_entries or confirm_entries == validation_entries:
            raise ValueError('NONEMPTY_SELECT_AND_CONFIRM_HALVES_REQUIRED')
    registry = json.loads(registry_path.read_text(encoding='utf-8'))
    existing = next((row for row in registry['models'] if row['model_id'] == args.model_id), None)
    bundle = existing.get('artifact_bundle', {}) if existing else {}
    definition = bundle.get('label_definition', {})
    category = args.category if args.category is not None else definition.get('category')
    if category == 'all': category = None
    if args.yolo_classes:
        try: yolo_classes = {int(value) for value in args.yolo_classes.split(',')}
        except ValueError: parser.error('Integer YOLO class ids required')
        if min(yolo_classes) < 0: parser.error('Nonnegative YOLO class ids required')
    else: yolo_classes = set(definition['yolo_classes_kept']) if definition.get('yolo_classes_kept') else None
    class_name = args.class_name
    if class_name is None and existing: class_name = (existing.get('supported_classes') or [None])[0]
    class_name = class_name or category or 'target'
    source = {'method': args.initialization, 'network_downloads': False}; source_checkpoint = None
    if args.initialization == 'coco': source['coco_weights'] = cached_coco_detector_weights(args.arch)
    blockers = []
    if existing:
        for key in ('checkpoint_path', 'evaluation_report_path', 'model_card_path'):
            name = bundle.get(key)
            if name and (ROOT / name).is_file(): originals[str((ROOT / name).resolve())] = sha256_file(ROOT / name)
    if args.initialization == 'registered':
        if not existing or not bundle.get('checkpoint_path') or not bundle.get('checkpoint_sha256'): raise ValueError('REGISTERED_DETECTOR_SOURCE_REQUIRED')
        source_checkpoint = (ROOT / bundle['checkpoint_path']).resolve()
        if sha256_file(source_checkpoint) != bundle['checkpoint_sha256']: raise ValueError('REGISTERED_DETECTOR_SOURCE_CHANGED')
        weight_rights = source_weight_rights(args.model_id, bundle['checkpoint_sha256'])
        source.update(path=str(source_checkpoint), sha256=bundle['checkpoint_sha256'], rights=weight_rights)
        if not weight_rights['allowed']: blockers.extend(weight_rights['blockers'])
        registered_category = definition.get('category'); registered_category = None if registered_category == 'all' else registered_category
        registered_yolo = set(definition['yolo_classes_kept']) if definition.get('yolo_classes_kept') else None
        if (existing.get('supported_classes') != [class_name]
                or dataset['labels'] == 'COCO' and category != registered_category or yolo_classes != registered_yolo):
            raise ValueError('REGISTERED_DETECTOR_TARGET_ONTOLOGY_MISMATCH')
    if args.content_audit:
        content = verify_content(args.content_audit, all_rows, manifest, current_bytes=not args.prepare_only and not args.audit_only)
    else:
        content = {'status': 'FULL_DETECTOR_CONTENT_AUDIT_REQUIRED'}; blockers.append('FULL_DETECTOR_CONTENT_AUDIT_REQUIRED')
    rights_path = ROOT / 'rights_registry/resources.json'
    if rights_path.is_file(): originals[str(rights_path)] = sha256_file(rights_path)
    if not args.prepare_only and not args.audit_only and blockers: raise PermissionError(';'.join(sorted(set(blockers))))
    label_definition = {'format': dataset['labels'], 'category': category if dataset['labels'] == 'COCO' else None,
                        'yolo_classes': sorted(yolo_classes) if yolo_classes is not None else None, 'class_name': class_name}
    run = DevelopmentRun(args.model_id, args.task_id, vars(args), args.output)
    run.copy_file('split-manifest.csv', manifest)
    snapshot = {'originals': originals, 'rights': rights, 'initialization': source, 'content_audit': content,
        'dataset_id': dataset['id'], 'dataset_version': prep['dataset_version'], 'label_definition': label_definition,
        'split_counts_used': {split: sum(row['split'] == split for row in rows) for split in ('train', 'val')},
        'validation_confirm_half_images': len(confirm_entries), 'anchor_profile': args.anchor_profile, 'arch': ARCHS[args.arch], 'protocol': protocol_record,
        'protected_test_rows': sum(row['split'] == 'test' for row in all_rows), 'fit_blockers': sorted(set(blockers)),
        'split_amendment': amendment, 'canonical_manifest_sha256': sha256_file(canonical_manifest),
        'source_code_sha256': sha256_file(Path(__file__)), 'data_code_sha256': sha256_file(Path(__import__('ml_training.detector_data', fromlist=['x']).__file__)),
        'compatibility_helpers_sha256': sha256_file(Path(detect.__file__))}
    run.write_json('source-snapshot.json', snapshot)
    if args.prepare_only:
        run.write_json('preparation.json', {'status': 'PREPARED_NOT_TRAINED', 'fit_blockers': snapshot['fit_blockers'],
            'source_images_opened': 0, 'annotation_semantics_parsed': False, 'model_constructed': False, 'models_promoted': 0})
        return 0
    if args.audit_only:
        audit_content(all_rows, manifest, run.child('source-content-audit'))
        return 0
    items = strict_targets(rows, dataset['labels'], category, yolo_classes)
    splits = {split: [item for item in items if item['split'] == split and item['entry'] not in confirm_entries] for split in ('train', 'val')}
    confirm = [item for item in items if item['entry'] in confirm_entries]
    if not all(any(item['boxes'] for item in values) for values in splits.values()): raise ValueError('TARGET_BOX_SUPPORT_REQUIRED_IN_TRAIN_AND_VALIDATION')
    if confirm_entries and not any(item['boxes'] for item in confirm): raise ValueError('TARGET_BOX_SUPPORT_REQUIRED_IN_CONFIRM_HALF')
    torch.set_num_threads(args.threads); set_seed(args.seed)
    if args.device == 'cuda' and (not torch.cuda.is_available() or not torch.cuda.device_count()): raise RuntimeError('EXPLICIT_DETECTOR_CUDA_UNAVAILABLE')
    dev = torch.device(args.device)
    model = build_model(args.min_size, args.max_size, args.anchor_profile, args.arch).to(dev)
    if source_checkpoint:
        checkpoint = torch.load(source_checkpoint, map_location='cpu', weights_only=True)
        if (checkpoint.get('kind') != 'object_detector' or checkpoint.get('classes') != [class_name]
                or checkpoint.get('task_id') != args.task_id or checkpoint.get('dataset_version') != prep['dataset_version']):
            raise ValueError('REGISTERED_DETECTOR_SOURCE_SEMANTICS_MISMATCH')
        model.load_state_dict(checkpoint['state_dict'], strict=True)
    if args.initialization == 'coco': load_coco_initialization(model, Path(source['coco_weights']['path']), args.anchor_profile, args.arch)
    parameters = [parameter for parameter in model.parameters() if parameter.requires_grad]
    optimizer = torch.optim.SGD(parameters, lr=args.lr, momentum=.9, weight_decay=1e-4)
    batches = math.ceil(len(splits['train']) / args.batch_size); steps = args.epochs * batches
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=steps, pct_start=.1) if steps > 10 else None
    # Paths are stored as text: the identity is saved in resume states, which torch.load(weights_only=True) must read.
    identity = {'config': {key: str(value) if isinstance(value, Path) else value for key, value in vars(args).items()
                           if key not in {'output', 'resume_from', 'stop_after_epoch', 'prepare_only', 'audit_only', 'content_audit'}},
                'source_code_sha256': snapshot['source_code_sha256'], 'data_code_sha256': snapshot['data_code_sha256'],
                'manifest_sha256': sha256_file(manifest), 'content_audit_sha256': content['sha256'], 'initialization': source, 'label_definition': label_definition}
    best_state, best_ap, best_epoch, start, history = None, -1., -1, 1, []
    if args.resume_from:
        resume_path = args.resume_from.resolve()
        if not resume_path.is_relative_to((ROOT / 'artifacts').resolve()) or resume_path.is_relative_to((ROOT / 'artifacts/training').resolve()): raise ValueError('ISOLATED_DETECTOR_RESUME_SOURCE_REQUIRED')
        resumed = torch.load(resume_path, map_location='cpu', weights_only=True)
        if resumed.get('identity') != identity or not 0 < resumed['epoch'] < args.epochs: raise ValueError('DETECTOR_RESUME_IDENTITY_OR_EPOCH_MISMATCH')
        model.load_state_dict(resumed['model']); optimizer.load_state_dict(resumed['optimizer'])
        if scheduler: scheduler.load_state_dict(resumed['scheduler'])
        best_state, best_ap, best_epoch = resumed['best_state'], resumed['best_ap'], resumed['best_epoch']
        start, history = resumed['epoch'] + 1, resumed['history']
        originals[str(resume_path)] = sha256_file(resume_path)
    for epoch in range(start, args.epochs + 1):
        # Every epoch starts from a recorded seed, including augmentation workers.
        # A resumed run therefore uses the same future orders and random draws.
        set_seed(args.seed + epoch)
        loader = DataLoader(detect.DetectionSet(splits['train'], train=True, allow_flip=args.allow_flip), batch_size=args.batch_size,
            shuffle=True, num_workers=args.workers, collate_fn=detect.collate, worker_init_fn=seed_worker,
            generator=torch.Generator().manual_seed(args.seed + epoch), drop_last=False, persistent_workers=False)
        model.train(); loss_total, seen = 0., 0
        for images, targets in loader:
            images = [image.to(dev) for image in images]
            targets = [{key: value.to(dev) for key, value in target.items()} for target in targets]
            optimizer.zero_grad(set_to_none=True)
            loss = sum(model(images, targets).values())
            if not torch.isfinite(loss): raise ValueError('NONFINITE_DETECTOR_LOSS')
            loss.backward(); torch.nn.utils.clip_grad_norm_(parameters, 10., error_if_nonfinite=True); optimizer.step()
            if scheduler: scheduler.step()
            loss_total += float(loss.detach()) * len(images); seen += len(images)
        predicted = detect.predict(model, splits['val'], dev, batch_size=args.batch_size)
        validation = detect.score(splits['val'], predicted)
        ap = validation['metrics'].get('ap_50')
        if ap is None or not math.isfinite(ap): raise ValueError('FINITE_VALIDATION_AP50_REQUIRED')
        if ap > best_ap: best_state, best_ap, best_epoch = copy.deepcopy({name: value.cpu() for name, value in model.state_dict().items()}), ap, epoch
        record = {'epoch': epoch, 'training_images': seen, 'training_loss': loss_total / seen, 'validation_ap50': ap}
        history.append(record); run.log(**record)
        state_path = run.child(f'resume-epoch-{epoch:04d}.pt')
        with state_path.open('xb') as handle: torch.save({'identity': identity, 'epoch': epoch,
            'model': {name: value.cpu() for name, value in model.state_dict().items()}, 'optimizer': optimizer.state_dict(),
            'scheduler': scheduler.state_dict() if scheduler else None, 'best_state': best_state, 'best_ap': best_ap, 'best_epoch': best_epoch, 'history': history}, handle)
        if args.stop_after_epoch == epoch and epoch < args.epochs:
            run.write_json('interrupted.json', {'status': 'CONTROLLED_EPOCH_INTERRUPTION', 'epoch': epoch, 'resume_path': str(state_path), 'candidate_created': False})
            return 0
    model.load_state_dict(best_state)
    predicted = detect.predict(model, splits['val'], dev, batch_size=args.batch_size)
    sweep = threshold_sweep(splits['val'], predicted); validation = detect.score(splits['val'], predicted)
    confirmation = {'status': 'NOT_PARTITIONED'}
    if confirm:
        # Scored once, after epoch and cutoff selection on the select half; nothing here feeds back into selection.
        confirm_predicted = detect.predict(model, confirm, dev, batch_size=args.batch_size)
        confirmation = {'status': 'SCORED_ONCE_AFTER_SELECTION', 'salt': args.validation_select_salt, 'images': len(confirm),
                        'metrics': detect.score(confirm, confirm_predicted)['metrics'],
                        'operating_point': fixed_operating_point(confirm, confirm_predicted, sweep['chosen']['threshold'])}
    weights, weight_sha = run.save_checkpoint({'kind': 'object_detector', 'arch': ARCHS[args.arch],
        'anchor_profile': args.anchor_profile, 'anchors': ANCHOR_PROFILES[args.anchor_profile], 'state_dict': best_state,
        'classes': [class_name], 'min_size': args.min_size, 'max_size': args.max_size, 'score_threshold': sweep['chosen']['threshold'],
        'task_id': args.task_id, 'dataset_version': prep['dataset_version'], 'development_only': True, 'evaluation_device': dev.type,
        'label_definition': label_definition, 'preprocessing': 'RGB tensor [0,1]; internal resize; source-pixel boxes'})
    predictions_path = run.write_json('predictions-validation.json', [{'entry': item['entry'], 'boxes': boxes} for item, boxes in zip(splits['val'], predicted)])
    report = run.write_json('report.json', {'model_id': args.model_id, 'run_id': run.run_id, **snapshot,
        'validation': validation, 'validation_operating_point': sweep['chosen'], 'selection': {'criterion': 'reused validation AP50', 'best_epoch': best_epoch},
        'validation_confirm_half': confirmation,
        'history': history, 'checkpoint_sha256': weight_sha, 'validation_predictions': str(predictions_path),
        'confidence_intervals_95': {'status': 'WITHHELD_REUSED_MODEL_AND_THRESHOLD_SELECTION_VALIDATION'},
        'not_applicable': {'accuracy_specificity_auroc': 'No image-level binary endpoint/negative denominator defined; object detection uses AP, precision and recall at stated IoU.',
                           'dice': 'Bounding boxes, not lesion segmentation masks.'},
        'held_out_test': {'status': 'NOT_EVALUATED'}, 'model_registry_mutation': False, 'clinical_validation': False, 'target_98_percent_qualified': False,
        'scheduler': 'one_cycle' if scheduler else 'constant_for_at_most_ten_steps', 'resume_protocol': 'same planned schedule and deterministic per-epoch seeds'})
    preprocessing = run.write_json('preprocessing.json', {'input': 'RGB tensor [0,1]', 'min_size': args.min_size, 'max_size': args.max_size, 'output_boxes': 'native image pixels'})
    labels = run.write_json('labels.json', label_definition)
    thresholds = run.write_json('thresholds.json', sweep)
    calibration = run.write_json('calibration.json', {'method': 'NONE', 'score_is_clinical_probability': False})
    card = run.write_text('model-card.md', f'# Development candidate: {args.display_name}\n\n'
        f'Model `{args.model_id}`; class `{class_name}`; best reused-validation AP50 {best_ap:.6f} at epoch {best_epoch}.\n\n'
        'Validation is reused for epoch and score-cutoff selection. No test image was fitted or predicted. No clinical qualification, publication approval or registry promotion.\n')
    verify_content(args.content_audit, all_rows, manifest, current_bytes=True)
    if any(sha256_file(Path(path)) != value for path, value in originals.items()): raise ValueError('ORIGINAL_DETECTOR_SOURCE_OR_REGISTRY_CHANGED')
    run.candidate({'weights': weights, 'preprocessing': preprocessing, 'labels': labels, 'thresholds': thresholds,
        'calibration': calibration, 'evaluation': report, 'split_manifest': run.child('split-manifest.csv'), 'model_card': card})
    run.log(event='development_complete', test_images_fitted_or_predicted=0, registry_promoted=False)
    return 0


if __name__ == '__main__': raise SystemExit(main())
