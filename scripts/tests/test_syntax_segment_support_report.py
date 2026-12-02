"""scripts/syntax_segment_support_report.py never touches the held-out split and keeps segment labels as text."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import syntax_segment_support_report as report  # noqa: E402


def test_only_training_and_validation_rows_are_used(tmp_path):
    manifest = tmp_path / "samples.csv"
    manifest.write_text("entry,path,split,image_id\na,a.png,train,1\nb,b.png,val,2\nc,c.png,test,3\n", encoding="utf-8")
    assert [row["split"] for row in report.allowed_rows(manifest)] == ["train", "val"]


def test_a_held_out_mask_path_is_refused():
    with pytest.raises(PermissionError, match="HELD_OUT_SPLIT_REFUSED"):
        report.mask_file({"split": "test", "image_id": "1"})
    assert report.mask_file({"split": "val", "image_id": "7"}).name == "val_7.png"


def test_segment_labels_are_text_and_10_is_not_10a():
    classes = ["1", "9a", "10", "10a", "16c"]
    assert report.class_index(classes, "10") == 3 and report.class_index(classes, "10a") == 4 and report.class_index(classes, "16c") == 5
    with pytest.raises(KeyError, match="SEGMENT_NOT_IN_MODEL"):
        report.class_index(classes, "99")
