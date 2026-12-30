"""ARCADE partition routing through the actual detector and segmentation loaders."""
import hashlib
import json

import numpy as np
from PIL import Image
import pytest

from ml_training import detector_development, segment


def test_hash_partition_preserves_both_component_and_manifest_groups():
    salt = "arcade-stenosis-v9:"
    groups = {}
    for i in range(100):
        group = str(i)
        parity = int(hashlib.sha256((salt + group).encode()).hexdigest(), 16) % 2
        groups.setdefault(parity, group)
    rows = [{"split": "val", "group_id": group, "audit_component": "linked-cine-frames"} for group in groups.values()]
    with pytest.raises(ValueError, match="SELECT_CONFIRM_IDENTITY_OVERLAP:audit_component"):
        detector_development.validation_halves(rows, salt)
    a, b = detector_development.validation_halves(rows, salt, group_field="audit_component")
    assert sorted(map(len, (a, b))) == [0, 2]
    for row, component in zip(rows, groups.values()):
        row.update(group_id="one-group", audit_component=component)
    with pytest.raises(ValueError, match="SELECT_CONFIRM_IDENTITY_OVERLAP:group_id"):
        detector_development.validation_halves(rows, salt, group_field="audit_component")


def test_syntax_mask_loader_uses_protocol_channels_and_only_selected_annotations(tmp_path):
    image = tmp_path / "permitted.png"
    Image.fromarray(np.zeros((8, 8), dtype=np.uint8)).save(image)
    annotations = tmp_path / "shared-val.json"
    document = {"categories": [{"id": 4, "name": "rare"}, {"id": 8, "name": "common"}],
                "annotations": [{"image_id": 7, "category_id": 8, "area": 25, "segmentation": [[1,1,6,1,6,6,1,6]]},
                                {"image_id": 9, "never_interpret_confirm_fields": True}]}
    annotations.write_text(json.dumps(document), encoding="utf-8")
    selected = [{"image_id": "7", "split": "val", "annotation_file": str(annotations), "path": str(image)}]
    classes, items = segment.build_masks(selected, tmp_path / "cache", frozen_labels={"rare", "common"})
    assert classes == ["rare", "common"] and len(items) == 1
    with Image.open(items[0]["mask_path"]) as mask:
        assert set(np.unique(mask)) == {0, 2}
    with pytest.raises(ValueError, match="COCO_CATEGORIES_DO_NOT_MATCH_FROZEN_LABELS"):
        segment.build_masks(selected, tmp_path / "other-cache", frozen_labels={"rare"})
