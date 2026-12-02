"""The secondary SYNTAX analysis counts images per segment from saved masks only (synthetic masks, no medical data)."""
import json

import numpy as np
import pytest
from PIL import Image

from scripts import syntax_stage1_secondary as secondary


def _arm(root, arm, refs, preds, select=None):
    run = root / f"{arm}-s{secondary.SEED}" / "run"
    (run / "validation-masks").mkdir(parents=True)
    (run / "mask-cache").mkdir()
    for image_id, mask in refs.items():  # references at native size, predictions at model size, as the trainer stores them
        Image.fromarray(np.kron(mask, np.ones((2, 2), dtype=np.uint8))).save(run / "mask-cache" / f"val_{image_id}.png")
    for image_id, mask in preds.items():
        Image.fromarray(mask).save(run / "validation-masks" / f"{image_id}.png")
    (run / "model.pt").write_bytes(b"weights")
    report = {"classes": ["10", "16c"], "checkpoint_sha256": "x", "selection": {"best_epoch": 2},
              "validation": {"vessel_dice": 0.5, "mean_foreground_dice_per_image": 0.4, "macro_segment_dice": 0.3,
                             "per_segment": [{"segment": "10", "mean_dice": 0.1}]},
              "imbalance": {"partition": {"select": select if select is not None else len(preds)},
                            "selection_key_at_best_epoch": [0.1, 0.4], "early_stopping": {"stopped_after_epoch": None}}}
    (run / "report.json").write_text(json.dumps(report), encoding="utf-8")
    (run / "events.jsonl").write_text('{"epoch": 1}\n{"epoch": 2}\n{"event": "done"}\n', encoding="utf-8")


def test_image_level_counts_precision_and_recall(tmp_path, monkeypatch):
    monkeypatch.setattr(secondary, "ARMS_ROOT", tmp_path)
    blank = np.zeros((4, 4), dtype=np.uint8)
    seg10 = blank.copy(); seg10[0, 0] = 1
    seg16c = blank.copy(); seg16c[1, 1] = 2
    _arm(tmp_path, "A1", refs={"a": seg10, "b": blank, "c": seg16c}, preds={"a": seg10, "b": seg10, "c": blank})
    summary = secondary.arm_summary("A1")
    ten, sixteen = summary["targets"]["10"], summary["targets"]["16c"]
    assert (ten["reference_images"], ten["predicted_images"], ten["tp_images"], ten["fp_images"], ten["fn_images"]) == (1, 2, 1, 1, 0)
    assert ten["image_precision"] == 0.5 and ten["image_recall"] == 1.0 and ten["mean_dice_registered_report"] == 0.1
    assert (sixteen["tp_images"], sixteen["fn_images"], sixteen["image_precision"], sixteen["image_recall"]) == (0, 1, None, 0.0)
    assert summary["epochs_completed"] == 2 and summary["registered_key"] == [0.1, 0.4]
    table = secondary.render_markdown([summary], {"A1": 21.6})
    assert "| A1 | (0.10, 0.400) |" in table and "completed 2 epochs" in table and "| 21.6 |" in table
    assert "| A1 | 10 | 1 | 2 | 1 | 1 | 0 | 0.500 | 1.000 | 0.100 |" in table
    assert "| 16c | 1 | 0 (0/0/1) | n/a |" in table  # no registered Dice for 16c in this synthetic report


def test_refuses_mismatched_image_sets_or_a_count_that_is_not_the_select_half(tmp_path, monkeypatch):
    monkeypatch.setattr(secondary, "ARMS_ROOT", tmp_path)
    blank = np.zeros((4, 4), dtype=np.uint8)
    _arm(tmp_path, "A1", refs={"a": blank}, preds={"a": blank, "b": blank})
    with pytest.raises(SystemExit, match="differ"):
        secondary.arm_summary("A1")
    _arm(tmp_path, "A2", refs={"a": blank}, preds={"a": blank}, select=99)
    with pytest.raises(SystemExit, match="select half"):
        secondary.arm_summary("A2")
