"""ml_training/segment.py with --imbalance-protocol: all four arms on a synthetic COCO dataset, and the unchanged default path.

The fixture's confirm-half and test images have sentinel file names; the guarded Image.open fails the test if either is
ever opened. Nothing here touches real data or a GPU.
"""
import copy
import csv
import json

import numpy as np
import pytest
import torch
from monai.losses import DiceCELoss
from PIL import Image

from ml_training import development_run, segment
from ml_training import segment_imbalance as imbalance
from ml_training.common import ROOT, sha256_file

NAMES = ["x", "10", "16c"]
CATEGORIES = {1: "x", 2: "10", 3: "16c"}
SQUARES = {1: [4, 4, 28, 4, 28, 28, 4, 28], 2: [6, 6, 12, 6, 12, 12, 6, 12], 3: [18, 18, 26, 18, 26, 26, 18, 26]}


def fixture_protocol(tmp_path, groups, state=imbalance.RUNS_APPROVED_STATE, excluded=0):
    protocol = copy.deepcopy(imbalance.load_protocol(imbalance.DEFAULT_PROTOCOL)[0])
    protocol["state"] = state
    protocol["data"]["train_exclusion"]["rows"] = excluded
    protocol["ce_class_weights"]["values"] = {"x": 1.0, "10": 4.0, "16c": 2.5}
    protocol["image_sampling_factor"]["values"] = {"x": 1.0, "10": 3.0, "16c": 2.0}
    for half in imbalance.HALVES:
        members = [group for group in groups if imbalance.half_of(protocol["protocol_id"], group) == half]
        protocol["data"]["validation_partition"][half].update(images=len(members), groups=len(members))
    path = tmp_path / "imbalance-protocol.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    return path


def validation_groups(protocol_id, select=4, confirm=3):
    chosen, counts, index = [], {"select": 0, "confirm": 0}, 0
    wanted = {"select": select, "confirm": confirm}
    while counts != wanted:
        group, index = f"v{index}", index + 1
        half = imbalance.half_of(protocol_id, group)
        if counts[half] < wanted[half]:
            chosen.append((group, half))
            counts[half] += 1
    return chosen


def repository(tmp_path, monkeypatch, state=imbalance.RUNS_APPROVED_STATE, leak=False):
    monkeypatch.setattr(segment, "ROOT", tmp_path)
    monkeypatch.setattr(development_run, "ROOT", tmp_path)
    monkeypatch.setattr(development_run, "git_revision", lambda: {})
    (tmp_path / "dataset_registry").mkdir()
    (tmp_path / "model_registry").mkdir()
    (tmp_path / "model_registry/models.json").write_text(json.dumps({"models": []}))
    protocol_id = imbalance.load_protocol(imbalance.DEFAULT_PROTOCOL)[0]["protocol_id"]
    plan = [(f"t{i}", "train", "train") for i in range(6)] + [(group, "val", half) for group, half in validation_groups(protocol_id)]
    rows, annotations = [], []
    for index, (group, split, half) in enumerate(plan):
        name = f"CONFIRM_MUST_NOT_OPEN-{index}.png" if half == "confirm" else f"image-{index}.png"
        Image.fromarray(np.full((32, 32), 40 + 30 * (index % 5), dtype=np.uint8)).save(tmp_path / name)
        present = [1] + ([2] if index % 2 == 0 else []) + ([3] if index % 3 == 0 else [])
        annotations += [{"image_id": index, "category_id": c, "segmentation": [SQUARES[c]], "area": 600 - 100 * c} for c in present]
        rows.append({"entry": name, "path": str(tmp_path / name), "split": split, "group_id": group, "image_id": str(index),
                     "cross_split_duplicate": "0"})
    rows.append({"entry": "test", "path": str(tmp_path / "TEST_MUST_NOT_OPEN.png"), "split": "test", "group_id": "test", "image_id": "999",
                 "cross_split_duplicate": "0"})
    if leak:  # a flagged training near-duplicate of a confirm-half image; it must be excluded and never opened
        confirm_group = next(group for group, split, half in plan if half == "confirm")
        rows.append({"entry": "leak", "path": str(tmp_path / "LEAK_MUST_NOT_OPEN.png"), "split": "train", "group_id": confirm_group,
                     "image_id": "888", "cross_split_duplicate": "1"})
    annotation = tmp_path / "annotations.json"
    annotation.write_text(json.dumps({"categories": [{"id": k, "name": v} for k, v in CATEGORIES.items()], "annotations": annotations}))
    for row in rows:
        row["annotation_file"] = str(annotation)
    manifest = tmp_path / "samples.csv"
    with manifest.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    task = {"task_id": "fixture-syntax", "type": "SEGMENTATION", "training_eligible": True, "validation_ready": True, "flags": [],
            "target": "Synthetic software control", "preparation": {"sample_manifest": str(manifest), "dataset_version": "software-fixture"}}
    (tmp_path / "dataset_registry/tasks.json").write_text(json.dumps({"datasets": [{"id": "synthetic-software-control", "title": "Software only",
                                                                                   "license": {"name": "SOFTWARE_FIXTURE_ONLY"}, "tasks": [task]}]}))
    import ml_training.volumetric_manifest as licensing
    monkeypatch.setattr(licensing, "enforce_training_license", lambda *args: {"authorized": True, "scope": "SYNTHETIC_SOFTWARE_ONLY"})
    protocol = fixture_protocol(tmp_path, [group for group, split, _ in plan if split == "val"], state, excluded=1 if leak else 0)
    argv = ["--development-only", "--output", str(tmp_path / "artifacts/experiment"), "--task-id", task["task_id"], "--model-id", "fixture-model",
            "--display-name", "Software control", "--modality", "SYNTHETIC", "--anatomy", "fixture", "--size", "32", "--epochs", "2",
            "--batch-size", "2", "--threads", "1", "--bootstrap", "100"]
    return argv, protocol


class Tiny(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.layer = torch.nn.Conv2d(1, 4, 1)

    def forward(self, images):
        return self.layer(images)


def guard_opens(monkeypatch):
    actual = Image.open

    def guarded(path, *args, **kwargs):
        assert not any(sentinel in str(path) for sentinel in ("TEST_MUST_NOT_OPEN", "CONFIRM_MUST_NOT_OPEN", "LEAK_MUST_NOT_OPEN"))
        return actual(path, *args, **kwargs)

    monkeypatch.setattr(Image, "open", guarded)


@pytest.mark.parametrize("arm, weighted, sampled", [("A0", False, False), ("A1", True, False), ("A2", False, True), ("A3", True, True)])
def test_each_arm_trains_on_train_selects_on_the_select_half_and_never_opens_confirm_or_test(tmp_path, monkeypatch, arm, weighted, sampled):
    argv, protocol = repository(tmp_path, monkeypatch)
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: Tiny())
    guard_opens(monkeypatch)
    seen = {"criterion": [], "sampler": []}
    real_criterion, real_sampler = imbalance.build_criterion, imbalance.class_aware_sampler
    monkeypatch.setattr(imbalance, "build_criterion", lambda weights=None: seen["criterion"].append(weights) or real_criterion(weights))
    monkeypatch.setattr(imbalance, "class_aware_sampler", lambda weights, seed: seen["sampler"].append(list(weights)) or real_sampler(weights, seed))
    assert segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", arm]) == 0
    folder = tmp_path / "artifacts/experiment"
    report = json.loads((folder / "report.json").read_text())
    assert report["validation"]["n_images"] == 4 and report["held_out_test"] == {"status": "NOT_EVALUATED"}
    assert report["imbalance"]["arm"] == imbalance.resolve_arm(arm) and report["imbalance"]["confirm_half"] == "NOT_OPENED"
    assert report["imbalance"]["protocol_sha256"] == sha256_file(protocol)
    assert report["selection"]["criterion"].startswith("select-half protocol primary")
    assert all("selection_primary" in record for record in report["history"]) and report["history"][0]["training_images"] == 6
    assert seen["criterion"] == [[1.0, 1.0, 4.0, 2.5] if weighted else None]
    assert (seen["sampler"] == [[3.0, 1.0, 3.0, 2.0, 3.0, 1.0]]) if sampled else seen["sampler"] == []
    config = json.loads((folder / "config.json").read_text())["config"]
    assert config["imbalance_arm"] == arm and config["imbalance_protocol"] == str(protocol)


@pytest.mark.parametrize("keys, patience, best, stopped", [
    ([(0.0, 0.30), (0.0, 0.50), (0.0, 0.40), (0.0, 0.40), (0.0, 0.40), (0.0, 0.40)], 2, 2, 4),  # equal primary: higher foreground Dice wins
    ([(0.0, 0.50), (0.1, 0.20), (0.1, 0.20), (0.1, 0.20), (0.1, 0.20), (0.1, 0.20)], 3, 2, 5),  # a higher primary beats a higher foreground Dice
    ([(0.0, 0.10), (0.0, 0.20), (0.0, 0.30), (0.0, 0.40), (0.0, 0.50), (0.0, 0.60)], 2, 6, None),  # foreground gains keep a 0.000 run going
])
def test_the_selection_key_breaks_ties_and_the_stopping_rule_counts_epochs_since_it_improved(tmp_path, monkeypatch, keys, patience, best, stopped):
    argv, protocol = repository(tmp_path, monkeypatch)
    data = json.loads(protocol.read_text(encoding="utf-8"))
    data["schedule"]["early_stopping_patience_epochs"] = patience
    protocol.write_text(json.dumps(data), encoding="utf-8")
    argv[argv.index("--epochs") + 1] = "6"
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: Tiny())
    scripted = iter(keys)  # one key per trained epoch; an extra call would raise StopIteration
    monkeypatch.setattr(imbalance, "selection_key", lambda metrics, resolution: next(scripted))
    assert segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A0"]) == 0
    report = json.loads((tmp_path / "artifacts/experiment/report.json").read_text())
    assert report["selection"]["best_epoch"] == best and len(report["history"]) == (stopped or 6)
    assert report["imbalance"]["early_stopping"] == {"patience_epochs": patience, "stopped_after_epoch": stopped, "best_epoch": best}
    assert report["imbalance"]["selection_key_at_best_epoch"] == list(keys[best - 1])


@pytest.mark.parametrize("protocol_run, validation_workers", [(True, 0), (False, 2)])
def test_protocol_runs_validate_in_process_and_the_default_path_keeps_its_worker_count(tmp_path, monkeypatch, protocol_run, validation_workers):
    argv, protocol = repository(tmp_path, monkeypatch)
    argv[argv.index("--threads") + 1] = "2"
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: Tiny())
    requested, loads, real_loader, real_item = [], [], segment.DataLoader, segment.SegmentationSet.__getitem__

    def recording_loader(dataset, **kwargs):
        requested.append(("train" if dataset.train else "validation", kwargs.get("num_workers", 0)))
        return real_loader(dataset, **{**kwargs, "num_workers": 0, "persistent_workers": False})  # no worker processes in a unit test

    def recording_item(self, position):
        loads.append(("train" if self.train else "validation", torch.get_num_threads()))
        return real_item(self, position)

    monkeypatch.setattr(segment, "DataLoader", recording_loader)
    monkeypatch.setattr(segment.SegmentationSet, "__getitem__", recording_item)
    extra = ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A0"] if protocol_run else []
    assert segment.main(argv + ["--workers", "2"] + extra) == 0
    assert sorted(set(requested)) == [("train", 2), ("validation", validation_workers)]  # training keeps its persistent workers
    validation_loads = [threads for split, threads in loads if split == "validation"]
    report = json.loads((tmp_path / "artifacts/experiment/report.json").read_text())
    if protocol_run:  # 4 select images, loaded once with one thread although the run uses 2; training is back on 2
        assert validation_loads == [1, 1, 1, 1] and {threads for split, threads in loads if split == "train"} == {2}
        assert report["imbalance"]["validation_loader_workers"] == 0
        assert report["imbalance"]["validation_batches"] == "BUILT_ONCE_IN_PROCESS_WITH_ONE_INTRA_OP_THREAD"
    else:  # 7 validation images, loaded for each of 2 epochs and the final prediction, on the run's threads
        assert validation_loads == [2] * 21 and "imbalance" not in report


def test_single_thread_batches_restore_the_thread_count_even_on_failure():
    torch.set_num_threads(2)

    def failing():
        assert torch.get_num_threads() == 1
        yield torch.zeros(1), torch.zeros(1)
        raise OSError("unreadable image")

    with pytest.raises(OSError):
        segment.single_thread_batches(failing())
    assert torch.get_num_threads() == 2


def test_single_thread_batches_reproduce_a_dataloader_worker_bit_for_bit(tmp_path):
    """The property amendment 3 relies on. Images large enough (256 by 256) for multi-threaded reductions to round
    differently; the comparison is with a real worker process."""
    items = []
    for index in range(3):
        values = np.random.default_rng(index).integers(0, 256, (256, 256), dtype=np.uint8)
        Image.fromarray(values).save(tmp_path / f"image-{index}.png")
        Image.fromarray((values > 128).astype(np.uint8)).save(tmp_path / f"mask-{index}.png")
        items.append({"path": str(tmp_path / f"image-{index}.png"), "mask_path": str(tmp_path / f"mask-{index}.png")})
    dataset = segment.SegmentationSet(items, 256, train=False)
    # Use the same worker start method on Windows and Linux. Fork can inherit the
    # OpenMP thread pools initialized by earlier tests and stall before loading a batch.
    loader = torch.utils.data.DataLoader(dataset, batch_size=2, num_workers=1, multiprocessing_context="spawn", timeout=60)
    worker = [(i.clone(), m.clone()) for i, m in loader]
    torch.set_num_threads(2)
    built = segment.single_thread_batches(torch.utils.data.DataLoader(dataset, batch_size=2, num_workers=0))
    assert torch.get_num_threads() == 2 and len(built) == len(worker) == 2
    assert all(torch.equal(a[0], b[0]) and torch.equal(a[1], b[1]) for a, b in zip(built, worker))


def test_a_flagged_training_near_duplicate_is_excluded_by_the_protocol_and_never_opened(tmp_path, monkeypatch):
    argv, protocol = repository(tmp_path, monkeypatch, leak=True)
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: Tiny())
    guard_opens(monkeypatch)
    assert segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A0"]) == 0
    snapshot = json.loads((tmp_path / "artifacts/experiment/source-snapshot.json").read_text())
    assert snapshot["imbalance"]["train_rows_excluded_as_cross_split_duplicates"] == 1
    assert snapshot["manifest_roles"] == {"train": 6, "val": 4} and snapshot["imbalance"]["partition"] == {"select": 4, "confirm": 3}


def test_without_the_declared_exclusion_the_trainer_still_refuses_the_leak(tmp_path, monkeypatch):
    argv, protocol = repository(tmp_path, monkeypatch, leak=True)
    data = json.loads(protocol.read_text(encoding="utf-8"))
    data["data"].pop("train_exclusion")
    protocol.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: pytest.fail("model constructed despite leakage"))
    with pytest.raises(ValueError, match="CROSS_SPLIT_GROUP_LEAKAGE"):
        segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A0"])
    data["data"]["train_exclusion"] = {"flag_column": "cross_split_duplicate", "rows": 2, "reason": "wrong count"}
    protocol.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="TRAIN_EXCLUSION_DOES_NOT_MATCH_PROTOCOL"):
        segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A0"])


def test_a_protocol_whose_runs_are_not_approved_refuses_before_any_output_but_may_prepare(tmp_path, monkeypatch):
    argv, protocol = repository(tmp_path, monkeypatch, state="DESIGN_APPROVED_RUN_NOT_APPROVED")
    monkeypatch.setattr(segment, "UNet", lambda **kwargs: pytest.fail("model constructed without run approval"))
    with pytest.raises(PermissionError, match="PROTOCOL_RUNS_NOT_APPROVED"):
        segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A1"])
    assert not (tmp_path / "artifacts/experiment").exists()
    monkeypatch.setattr(Image, "open", lambda *args, **kwargs: pytest.fail("image opened while preparing"))
    assert segment.main(argv + ["--imbalance-protocol", str(protocol), "--imbalance-arm", "A1", "--prepare-only"]) == 0
    snapshot = json.loads((tmp_path / "artifacts/experiment/source-snapshot.json").read_text())
    assert snapshot["imbalance"]["partition"] == {"select": 4, "confirm": 3} and snapshot["manifest_roles"] == {"train": 6, "val": 4}


@pytest.mark.parametrize("extra", [["--imbalance-arm", "A1"], ["--imbalance-protocol", "p.json"],
                                   ["--imbalance-protocol", "p.json", "--imbalance-arm", "A1", "--final-test", "--protocol", "q.json"],
                                   ["--imbalance-protocol", "p.json", "--imbalance-arm", "A9"]])
def test_inconsistent_imbalance_options_are_refused_before_anything_is_read(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(segment, "ROOT", tmp_path)
    with pytest.raises(SystemExit):
        segment.main(["--development-only", "--output", str(tmp_path / "out"), "--task-id", "t", "--model-id", "m", "--display-name", "d",
                      "--modality", "m", "--anatomy", "a", *extra])
    assert list(tmp_path.iterdir()) == []


def recorded_argv(config):
    argv = []
    for key, value in config.items():
        flag = "--" + key.replace("_", "-")
        if value is True:
            argv.append(flag)
        elif value not in (False, None):
            argv += [flag, str(value)]
    return argv


@pytest.mark.parametrize("run", ["artifacts/development/kvasir-seg-resnet18-unet-gpu-v2-rerun2/run/config.json"])
def test_a_recorded_default_run_reproduces_its_configuration_and_identity_keys_exactly(run):
    path = ROOT / run
    if not path.is_file():
        pytest.skip("recorded run not on this host")
    recorded = json.loads(path.read_text(encoding="utf-8"))["config"]
    args = segment.build_parser().parse_args(recorded_argv(recorded))
    assert json.loads(json.dumps(segment.run_config(args), default=str)) == recorded  # no new keys in a default configuration
    identity = segment.run_identity(segment.run_config(args), protocol_sha=None, manifest_sha="0" * 64, imbalance_sha=None)
    assert set(identity) == {"config", "protocol_sha256", "split_manifest_sha256", "trainer_sha256"}


def test_the_default_loss_and_shuffle_are_the_baseline_ones():
    assert isinstance(imbalance.build_criterion(None), DiceCELoss)
    args = segment.build_parser().parse_args(["--development-only", "--output", "o", "--task-id", "t", "--model-id", "m", "--display-name", "d",
                                              "--modality", "m", "--anatomy", "a"])
    assert args.imbalance_protocol is None and args.imbalance_arm is None
    assert "imbalance_protocol" not in segment.run_config(args) and "imbalance_arm" not in segment.run_config(args)
