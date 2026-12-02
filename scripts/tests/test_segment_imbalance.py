"""ml_training/segment_imbalance.py: protocol-bound class weights, class-aware sampling, validation partition and evaluation.

Synthetic masks except where marked: the reproduction tests read the real ARCADE manifest and train/validation masks
(never the test split) and skip when the dataset is absent.
"""
import copy
import csv
import json

import numpy as np
import pytest
import torch
from monai.losses import DiceCELoss, DiceLoss
from PIL import Image

from ml_training import segment_imbalance as si

PROTOCOL, PROTOCOL_SHA = si.load_protocol(si.DEFAULT_PROTOCOL)
DATASET = si.ROOT / "_derived/datasets/arcade-syntax-segmentation"
CLASSES = [str(name) for name in json.loads((si.ROOT / "docs/validation/models/angiography_syntax_segmenter.json").read_text(encoding="utf-8"))["classes"]]
real_data = pytest.mark.skipif(not (DATASET / "samples.csv").is_file() or not (DATASET / "masks").is_dir(), reason="ARCADE data not on this host")


def write_mask(path, array):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(np.asarray(array, dtype=np.uint8)).save(path)
    return str(path)


def small_protocol(names=("x", "10", "16c"), factors=(1.0, 3.0, 2.0), weights=(1.0, 4.0, 2.5)):
    protocol = copy.deepcopy(PROTOCOL)
    protocol["ce_class_weights"]["values"] = dict(zip(names, weights))
    protocol["image_sampling_factor"]["values"] = dict(zip(names, factors))
    return protocol


# ---- protocol --------------------------------------------------------------------------------------------------------
def test_the_registered_protocol_loads_with_four_arms_two_targets_and_its_recorded_run_approval():
    assert set(PROTOCOL["arms"]) == set(si.ARM_OPTIONS) and si.target_segments(PROTOCOL) == ["10", "16c"]
    assert len(PROTOCOL["ce_class_weights"]["values"]) == 25 and set(PROTOCOL["ce_class_weights"]["values"]) == set(CLASSES)
    assert PROTOCOL["state"] == si.RUNS_APPROVED_STATE and PROTOCOL["approvals"]["runs"].startswith("APPROVED by the owner")
    assert PROTOCOL["amendments"][0]["recorded_before_any_run"] is True and si.stopping_patience(PROTOCOL) == 10
    si.require_runs_approved(PROTOCOL)
    with pytest.raises(PermissionError, match="PROTOCOL_RUNS_NOT_APPROVED"):
        si.require_runs_approved({**PROTOCOL, "state": "DESIGN_APPROVED_RUN_NOT_APPROVED"})
    for bad in (0, -1, True, "10", None):
        with pytest.raises(ValueError, match="early_stopping_patience_epochs"):
            si.stopping_patience({"schedule": {"early_stopping_patience_epochs": bad}})


@pytest.mark.parametrize("mutate", [
    lambda p: p["ce_class_weights"]["values"].update({"10": 11.0}),
    lambda p: p["ce_class_weights"]["values"].update({"10": float("nan")}),
    lambda p: p["image_sampling_factor"]["values"].update({"16c": 0.5}),
    lambda p: p["image_sampling_factor"]["values"].pop("16c"),
    lambda p: p["arms"].pop("A2_class_aware_sampling"),
    lambda p: p.update(schema_version="other"),
    lambda p: p["data"]["validation_partition"]["confirm"].update(images="101"),
    lambda p: p["acceptance_criteria"].update(guards=[]),
])
def test_a_malformed_protocol_is_refused(tmp_path, mutate):
    protocol = copy.deepcopy(PROTOCOL)
    mutate(protocol)
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    with pytest.raises(ValueError, match="PROTOCOL_INVALID"):
        si.load_protocol(path)


def test_arms_resolve_by_short_or_full_name_and_unknown_arms_are_refused():
    assert [si.resolve_arm(arm) for arm in ("A0", "A1", "A2", "A3")] == list(si.ARM_OPTIONS)
    assert si.resolve_arm("A3_weighted_and_sampled") == "A3_weighted_and_sampled"
    assert si.ARM_OPTIONS["A0_baseline_retrain"] == {"weighted_ce": False, "class_aware_sampling": False}
    for bad in ("A4", "a1", "", "baseline"):
        with pytest.raises(ValueError, match="ARM_UNKNOWN"):
            si.resolve_arm(bad)


# ---- class weights and loss ------------------------------------------------------------------------------------------
def test_class_weights_follow_the_model_class_order_with_background_first():
    vector = si.class_weight_vector(PROTOCOL, CLASSES)
    assert len(vector) == 26 and vector[0] == 1.0
    assert vector[CLASSES.index("10") + 1] == 3.7691 and vector[CLASSES.index("16c") + 1] == 3.0231 and vector[CLASSES.index("10a") + 1] == 10.0
    shuffled = list(reversed(CLASSES))
    assert si.class_weight_vector(PROTOCOL, shuffled)[1] == PROTOCOL["ce_class_weights"]["values"][shuffled[0]]
    for names in (CLASSES[:-1], CLASSES + ["99"], CLASSES[:-1] + [CLASSES[0]]):
        with pytest.raises(ValueError, match="LABEL_SET_DOES_NOT_MATCH_PROTOCOL"):
            si.class_weight_vector(PROTOCOL, names)


def test_the_weighted_loss_is_monai_dice_ce_without_weights_and_weights_only_the_cross_entropy():
    torch.manual_seed(0)
    logits, target = torch.randn(2, 26, 16, 16), torch.randint(0, 26, (2, 1, 16, 16))
    baseline = DiceCELoss(to_onehot_y=True, softmax=True)(logits, target)
    assert torch.allclose(si.CEWeightedDiceCELoss([1.0] * 26)(logits, target), baseline, atol=1e-6)
    weights = si.class_weight_vector(PROTOCOL, CLASSES)
    expected = DiceLoss(to_onehot_y=True, softmax=True)(logits, target) + torch.nn.CrossEntropyLoss(weight=torch.tensor(weights))(logits, target.squeeze(1))
    weighted = si.CEWeightedDiceCELoss(weights)(logits, target)
    assert torch.allclose(weighted, expected, atol=1e-6)
    # MONAI's own weight argument also weights the Dice term, which the protocol excludes
    assert not torch.allclose(weighted, DiceCELoss(to_onehot_y=True, softmax=True, weight=torch.tensor(weights))(logits, target), atol=1e-4)
    assert isinstance(si.build_criterion(None), DiceCELoss) and isinstance(si.build_criterion(weights), si.CEWeightedDiceCELoss)
    with pytest.raises(ValueError, match="CE_WEIGHTS_DO_NOT_MATCH_OUTPUT_CHANNELS"):
        si.CEWeightedDiceCELoss([1.0] * 3)(logits, target)
    for bad in ([1.0, 0.0], [1.0, float("inf")], [[1.0]]):
        with pytest.raises(ValueError, match="CE_WEIGHTS_INVALID"):
            si.CEWeightedDiceCELoss(bad)


# ---- sampling --------------------------------------------------------------------------------------------------------
def synthetic_train(tmp_path, n=40):
    items = []
    for index in range(n):
        mask = np.zeros((8, 8), dtype=np.uint8)
        mask[0, 0] = 1  # "x" everywhere
        if index % 10 == 0:
            mask[1, 1] = 2  # "10" in 4 images
        if index % 4 == 0:
            mask[2, 2] = 3  # "16c" in 10 images
        items.append({"split": "train", "image_id": str(index), "mask_path": write_mask(tmp_path / f"train_{index}.png", mask)})
    return items


def test_sampling_weights_take_the_largest_factor_and_raise_rare_class_coverage(tmp_path):
    protocol, items = small_protocol(), synthetic_train(tmp_path)
    weights, report = si.image_sampling_weights(items, ["x", "10", "16c"], protocol)
    assert weights[0] == 3.0 and weights[4] == 2.0 and weights[1] == 1.0 and weights[20] == 3.0  # image 20 has both: the larger factor
    assert report["draws_per_epoch"] == 40 and report["weight_min"] == 1.0 and report["weight_max"] == 3.0
    for label in ("10", "16c"):
        coverage = report["coverage"][label]
        assert coverage["class_aware_share_of_draws"] > coverage["uniform_share_of_draws"]
    assert report["coverage"]["10"]["uniform_share_of_draws"] == 0.1
    assert report["coverage"]["10"]["class_aware_share_of_draws"] == pytest.approx(12 / weights.sum(), abs=1e-6)


def test_sampling_refuses_validation_or_test_items_and_out_of_range_labels(tmp_path):
    protocol, items = small_protocol(), synthetic_train(tmp_path, 4)
    with pytest.raises(ValueError, match="TRAINING_ITEMS_ONLY"):
        si.image_sampling_weights(items + [{**items[0], "split": "val"}], ["x", "10", "16c"], protocol)
    with pytest.raises(PermissionError, match="TEST_ROWS_REFUSED"):
        si.image_sampling_weights(items + [{**items[0], "split": "test"}], ["x", "10", "16c"], protocol)
    bad = {"split": "train", "image_id": "bad", "mask_path": write_mask(tmp_path / "bad.png", np.full((4, 4), 9))}
    with pytest.raises(ValueError, match="LABEL_INDEX_OUT_OF_RANGE"):
        si.image_sampling_weights(items + [bad], ["x", "10", "16c"], protocol)


def test_the_sampler_is_seeded_draws_one_sample_per_image_and_follows_the_weights():
    weights = np.array([1.0, 1.0, 2.0, 4.0])
    first, again = list(si.class_aware_sampler(weights, 20261122)), list(si.class_aware_sampler(weights, 20261122))
    assert first == again and len(first) == 4
    assert len({tuple(si.class_aware_sampler(weights, seed)) for seed in range(20)}) > 1  # the seed matters
    sampler = si.class_aware_sampler(weights, 7)  # one generator across epochs, as in a DataLoader
    draws = np.array([index for _ in range(2000) for index in sampler])
    frequencies = np.bincount(draws, minlength=4) / len(draws)
    assert np.allclose(frequencies, weights / weights.sum(), atol=0.02)


# ---- partition -------------------------------------------------------------------------------------------------------
def manifest_rows():
    with (DATASET / "samples.csv").open(encoding="utf-8") as handle:
        return [row for row in csv.DictReader(handle) if row["split"] in ("train", "val")]


@real_data
def test_the_partition_reproduces_the_registered_99_101_split_with_no_shared_group():
    rows = manifest_rows()
    partition = si.validation_partition(rows, PROTOCOL)
    assert partition == si.validation_partition(list(reversed(rows)), PROTOCOL)
    halves = {half: [row for row in rows if row["split"] == "val" and partition[row["image_id"]] == half] for half in si.HALVES}
    assert {half: len(halves[half]) for half in si.HALVES} == {"select": 99, "confirm": 101}
    assert not {row["group_id"] for row in halves["select"]} & {row["group_id"] for row in halves["confirm"]}
    with pytest.raises(PermissionError, match="TEST_ROWS_REFUSED"):
        si.validation_partition(rows + [{**rows[-1], "split": "test"}], PROTOCOL)
    with pytest.raises(ValueError, match="PARTITION_DOES_NOT_MATCH_PROTOCOL"):
        si.validation_partition([row for row in rows if row is not halves["confirm"][0]], PROTOCOL)


@real_data
def test_the_registered_train_exclusion_removes_exactly_the_cross_split_near_duplicates():
    with (DATASET / "samples.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))  # metadata only; no image or mask is opened
    kept, excluded = si.exclude_flagged_train_rows(rows, PROTOCOL)
    assert excluded == 3 and all(row["split"] != "train" or row["cross_split_duplicate"] != "1" for row in kept)
    splits = {}
    for row in kept:
        splits.setdefault(row["group_id"], set()).add(row["split"])
    assert all(len(found) == 1 for found in splits.values())  # no near-duplicate group spans two splits any more
    assert {split: sum(row["split"] == split for row in kept) for split in ("train", "val", "test")} == {"train": 997, "val": 200, "test": 300}
    with pytest.raises(ValueError, match="TRAIN_EXCLUSION_DOES_NOT_MATCH_PROTOCOL"):
        si.exclude_flagged_train_rows(rows, {"data": {"train_exclusion": {"flag_column": "cross_split_duplicate", "rows": 2}}})
    assert si.exclude_flagged_train_rows(rows, {"data": {}}) == (rows, 0)


@real_data
def test_the_registered_weights_factors_and_partition_support_are_reproduced_from_training_and_validation_masks():
    items = [{**row, "mask_path": str(DATASET / "masks" / f"{row['split']}_{row['image_id']}.png")} for row in manifest_rows()]
    weights, factors = si.recomputed_weights_and_factors([item for item in items if item["split"] == "train"], CLASSES)
    assert weights == pytest.approx(PROTOCOL["ce_class_weights"]["values"], abs=1e-4)
    assert factors == pytest.approx(PROTOCOL["image_sampling_factor"]["values"], abs=1e-4)
    partition = si.validation_partition(items, PROTOCOL)
    support = si.check_partition_support([item for item in items if item["split"] == "val"], CLASSES, partition, PROTOCOL)
    assert support == {"select": {"segment_10_images": 11, "segment_16c_images": 7}, "confirm": {"segment_10_images": 10, "segment_16c_images": 9}}


# ---- evaluation ------------------------------------------------------------------------------------------------------
def test_dice_by_class_matches_the_trainers_per_image_scores():
    from ml_training.segment import per_image_scores

    rng = np.random.default_rng(3)
    for _ in range(20):
        prediction, reference = rng.integers(0, 4, (12, 12)), rng.integers(0, 4, (12, 12))
        prediction[prediction == 3] = 0  # leave class 3 absent from the prediction sometimes
        assert si.dice_by_class(prediction, reference, 3) == pytest.approx(per_image_scores(prediction, reference, 3)["dice"])


def masks(*cells):
    array = np.zeros((4, 4), dtype=np.uint8)
    for (row, column), value in cells:
        array[row, column] = value
    return array


def test_evaluate_half_counts_detections_false_positives_and_scores():
    names, targets = ["x", "10", "16c"], ["10", "16c"]
    references = {"a": masks(((0, 0), 1), ((1, 1), 2)), "b": masks(((0, 0), 1), ((2, 2), 3)), "c": masks(((0, 0), 1))}
    predictions = {"a": masks(((0, 0), 1), ((1, 1), 2)), "b": masks(((0, 0), 1)), "c": masks(((0, 0), 1), ((3, 3), 2))}
    metrics = si.evaluate_half(predictions, references, names, targets)
    ten, rare = metrics["targets"]["10"], metrics["targets"]["16c"]
    assert (ten["images_with_reference"], ten["predicted_on_reference_images"], ten["false_positive_images"]) == (1, 1, 1)
    assert ten["false_positive_share"] == 0.5 and ten["mean_dice"] == 0.5 and ten["dice_on_reference_images"] == {"a": 1.0}
    assert (rare["predicted_on_reference_images"], rare["mean_dice"], rare["dice_on_reference_images"]) == (0, 0.0, {"b": 0.0})
    assert si.selection_primary(metrics) == 0.25
    with pytest.raises(ValueError, match="PREDICTIONS_DO_NOT_MATCH_REFERENCES"):
        si.evaluate_half({"a": predictions["a"]}, references, names, targets)
    with pytest.raises(ValueError, match="LABEL_INDEX_OUT_OF_RANGE"):
        si.evaluate_half({**predictions, "a": masks(((0, 0), 7))}, references, names, targets)


def confirm_metrics(predicted_on=(10, 9), dice=0.5, fp_share=0.0, foreground=0.80, top_dice=0.9):
    targets = {}
    for label, n, hit in (("10", 10, predicted_on[0]), ("16c", 9, predicted_on[1])):
        targets[label] = {"images_with_reference": n, "predicted_on_reference_images": hit, "mean_dice": dice,
                          "false_positive_share": fp_share, "dice_on_reference_images": {f"{label}-{i}": dice for i in range(n)}}
    return {"image_ids": ["same"], "targets": targets, "mean_foreground_dice_per_image": foreground,
            "per_segment": {str(k): {"mean_dice": top_dice} for k in range(10)}}


def baseline_metrics():
    base = confirm_metrics(predicted_on=(0, 0), dice=0.0, foreground=0.80)
    return base


GROUPS = {f"{label}-{i}": f"g-{label}-{i}" for label, n in (("10", 10), ("16c", 9)) for i in range(n)}
TOP = [str(k) for k in range(10)]


@pytest.mark.parametrize("candidate, failing", [
    (confirm_metrics(), set()),
    (confirm_metrics(predicted_on=(4, 9)), {'segment "10": confirm images containing it where it is predicted'}),
    (confirm_metrics(dice=0.19), {'segment "10" mean per-image Dice', 'segment "16c" mean per-image Dice'}),
    (confirm_metrics(fp_share=0.11), {'segment "10" predicted on confirm images not containing it',
                                      'segment "16c" predicted on confirm images not containing it'}),
    (confirm_metrics(foreground=0.785), {"mean foreground Dice per image, all segments"}),       # 0.015 below the baseline
    (confirm_metrics(top_dice=0.84), {"per-segment Dice of each of the 10 most frequent segments"}),  # a drop of 0.06
])
def test_acceptance_passes_only_when_every_registered_rule_and_guard_holds(candidate, failing):
    result = si.acceptance(PROTOCOL, candidate, baseline_metrics(), GROUPS, TOP)
    assert result["status"] == ("FAILED_DECLARED_TARGET" if failing else "PASSED_DECLARED_TARGET")
    assert {item["rule"] for item in result["primary"] + result["guards"] if not item["passed"]} == failing  # exactly the intended rules
    assert len(result["primary"]) == 4 and len(result["guards"]) == 4 and result["target_98_percent"] == "NOT_COMPARABLE_TO_98_PERCENT"
    assert {item["minimum"] for item in result["primary"]} == {5, 0.2}  # read from the protocol file, not restated


@pytest.mark.parametrize("ten, rare, floored", [
    (0.000166, 0.0, 0.0),     # epoch-1 noise (primary 0.000083) floors to zero
    (0.019, 0.0, 0.0),        # primary 0.0095 is still below the 0.01 resolution
    (0.03, 0.0, 0.01),        # primary 0.015 floors to 0.01
    (0.40, 0.21, 0.30),       # primary 0.305 floors to 0.30
])
def test_the_selection_key_floors_noise_level_primaries_before_the_foreground_tie_rule(ten, rare, floored):
    metrics = {"targets": {"10": {"mean_dice": ten}, "16c": {"mean_dice": rare}}, "mean_foreground_dice_per_image": 0.33}
    assert si.selection_key(metrics, si.selection_resolution(PROTOCOL)) == (pytest.approx(floored), 0.33)
    noisy = si.selection_key({"targets": {"10": {"mean_dice": 0.000166}, "16c": {"mean_dice": 0.0}}, "mean_foreground_dice_per_image": 0.001}, 0.01)
    trained = si.selection_key({"targets": {"10": {"mean_dice": 0.0}, "16c": {"mean_dice": 0.0}}, "mean_foreground_dice_per_image": 0.35}, 0.01)
    assert trained > noisy  # a trained epoch with no rare-segment hits now outranks epoch-1 noise
    for bad in (0, 1, -0.01, True, "0.01", None):
        with pytest.raises(ValueError, match="selection_primary_resolution"):
            si.selection_resolution({"schedule": {"selection_primary_resolution": bad}})


def test_acceptance_refuses_a_confirm_half_whose_support_differs_from_the_protocol():
    candidate = confirm_metrics()
    candidate["targets"]["10"]["images_with_reference"] = 9
    with pytest.raises(ValueError, match="CONFIRM_SUPPORT_MISMATCH"):
        si.acceptance(PROTOCOL, candidate, baseline_metrics(), GROUPS, TOP)
    with pytest.raises(ValueError, match="TOP_SEGMENT_COUNT_DOES_NOT_MATCH_PROTOCOL"):
        si.acceptance(PROTOCOL, confirm_metrics(), baseline_metrics(), GROUPS, TOP[:9])


def test_the_paired_bound_uses_the_trainers_group_bootstrap_and_is_deterministic():
    candidate = {f"i{k}": 0.3 + 0.01 * k for k in range(12)}
    baseline = {f"i{k}": 0.0 for k in range(12)}
    groups = {f"i{k}": f"g{k // 2}" for k in range(12)}
    first = si.paired_lower_bound(candidate, baseline, groups, resamples=2000, seed=20261122)
    assert first == si.paired_lower_bound(candidate, baseline, groups, resamples=2000, seed=20261122)
    assert first["status"] == "COMPUTED" and first["low"] > 0 and first["images"] == 12 and first["unit"] == "validation near-duplicate group"
    with pytest.raises(ValueError, match="PAIRED_IMAGES_DIFFER"):
        si.paired_lower_bound(candidate, {"other": 0.0}, groups, resamples=2000, seed=1)


# ---- frozen-checkpoint prediction --------------------------------------------------------------------------------------
def tiny_checkpoint(tmp_path, classes=("x", "10", "16c")):
    from monai.networks.nets import UNet

    params = {"spatial_dims": 2, "in_channels": 1, "out_channels": len(classes) + 1, "channels": [4, 8], "strides": [2],
              "num_res_units": 0, "norm": "batch"}
    torch.manual_seed(0)
    model = UNet(**{**params, "channels": tuple(params["channels"]), "strides": tuple(params["strides"])})
    path = tmp_path / "frozen.pt"
    torch.save({"kind": "semantic_segmenter", "arch": "monai.networks.nets.UNet", "arch_params": params, "state_dict": model.state_dict(),
                "classes": list(classes), "input_size": 32, "color": "gray"}, path)
    return path, __import__("hashlib").sha256(path.read_bytes()).hexdigest()


def validation_items(tmp_path, n=6):
    items, partition = [], {}
    for index in range(n):
        image = tmp_path / f"val_{index}.png"
        write_mask(image, np.full((32, 32), 30 * index % 250))
        items.append({"split": "val", "image_id": str(index), "path": str(image),
                      "mask_path": write_mask(tmp_path / "masks" / f"val_{index}.png", np.zeros((32, 32)))})
        partition[str(index)] = "confirm" if index % 2 else "select"
    return items, partition


def test_predict_writes_one_half_once_from_the_exact_frozen_checkpoint(tmp_path):
    checkpoint, sha = tiny_checkpoint(tmp_path)
    items, partition = validation_items(tmp_path)
    record = si.predict_half(small_protocol(), checkpoint, sha, items, "confirm", partition, ["x", "10", "16c"], tmp_path / "confirm-preds")
    written = sorted(p.name for p in (tmp_path / "confirm-preds").glob("*.png"))
    assert record["images"] == 3 and written == ["1.png", "3.png", "5.png"] and record["test_time_augmentation"] is None
    mask = np.asarray(Image.open(tmp_path / "confirm-preds" / "1.png"))
    assert mask.shape == (32, 32) and mask.max() <= 3
    with pytest.raises(PermissionError, match="PREDICTION_FOLDER_EXISTS"):
        si.predict_half(small_protocol(), checkpoint, sha, items, "confirm", partition, ["x", "10", "16c"], tmp_path / "confirm-preds")
    with pytest.raises(ValueError, match="CHECKPOINT_SHA256_MISMATCH"):
        si.predict_half(small_protocol(), checkpoint, "0" * 64, items, "confirm", partition, ["x", "10", "16c"], tmp_path / "other")
    with pytest.raises(ValueError, match="CHECKPOINT_CLASS_ORDER_DIFFERS"):
        si.predict_half(small_protocol(), checkpoint, sha, items, "confirm", partition, ["10", "x", "16c"], tmp_path / "other2")
    with pytest.raises(PermissionError, match="TEST_ROWS_REFUSED"):
        si.predict_half(small_protocol(), checkpoint, sha, items + [{**items[0], "split": "test"}], "confirm", partition,
                        ["x", "10", "16c"], tmp_path / "other3")
    assert not any((tmp_path / name).exists() for name in ("other", "other2", "other3"))


# ---- command line on a synthetic dataset -----------------------------------------------------------------------------
def synthetic_dataset(tmp_path):
    """A tiny dataset with its own protocol, so the command line never touches the real confirm half."""
    names = ["x", "10", "16c"]
    protocol = small_protocol()
    rows, references = [], {}
    for index in range(60):
        split = "train" if index < 20 else "val"
        mask = masks(((0, 0), 1), *([((1, 1), 2)] if index % 3 == 0 else []), *([((2, 2), 3)] if index % 4 == 0 else []))
        write_mask(tmp_path / "masks" / f"{split}_{index}.png", mask)
        rows.append({"split": split, "image_id": str(index), "group_id": f"group-{index}", "path": f"unused/{index}.png"})
        if split == "val":
            references[str(index)] = mask
    rows.append({"split": "test", "image_id": "999", "group_id": "group-999", "path": "never/opened.png"})  # no mask file exists for it
    halves = {str(row["image_id"]): si.half_of(protocol["protocol_id"], row["group_id"]) for row in rows if row["split"] == "val"}
    partition = protocol["data"]["validation_partition"]
    for half in si.HALVES:
        ids = [image_id for image_id, value in halves.items() if value == half]
        partition[half] = {"images": len(ids), "groups": len(ids),
                           **{f"segment_{label}_images": sum(int(np.any(references[i] == k)) for i in ids) for label, k in (("10", 2), ("16c", 3))}}
    confirm = [image_id for image_id, value in halves.items() if value == "confirm"]
    for rule in protocol["acceptance_criteria"]["primary"]:
        if "of" in rule:
            label = si._SEGMENT.search(rule["metric"]).group(1)
            rule["of"], rule["minimum"] = partition["confirm"][f"segment_{label}_images"], 1
    for rule in protocol["acceptance_criteria"]["guards"]:
        rule["metric"] = rule["metric"].replace("each of the 10 most frequent", "each of the 3 most frequent")
    (tmp_path / "protocol.json").write_text(json.dumps(protocol), encoding="utf-8")
    with (tmp_path / "samples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (tmp_path / "classes.json").write_text(json.dumps({"classes": names}), encoding="utf-8")
    for folder, transform in (("perfect", lambda m: m), ("background", lambda m: np.zeros_like(m))):
        for image_id in confirm + [i for i, v in halves.items() if v == "select"]:
            write_mask(tmp_path / folder / f"{image_id}.png", transform(references[image_id]))
    return ["--protocol", str(tmp_path / "protocol.json"), "--manifest", str(tmp_path / "samples.csv"), "--masks", str(tmp_path / "masks"),
            "--classes", str(tmp_path / "classes.json")]


def test_the_command_line_evaluates_a_half_and_writes_the_confirm_record_once(tmp_path, capsys):
    common = synthetic_dataset(tmp_path)
    assert si.main(["evaluate", *common, "--half", "select", "--candidate", str(tmp_path / "perfect"), "--baseline", str(tmp_path / "background")]) == 0
    select = json.loads(capsys.readouterr().out)
    assert select["candidate"]["selection_primary"] == 1.0 and select["baseline"]["selection_primary"] == 0.0 and "acceptance" not in select
    record = tmp_path / "records" / "confirm.json"
    arguments = ["evaluate", *common, "--half", "confirm", "--candidate", str(tmp_path / "perfect"), "--baseline", str(tmp_path / "background"),
                 "--record", str(record)]
    assert si.main(arguments) == 0
    stored = json.loads(record.read_text(encoding="utf-8"))
    assert stored["acceptance"]["status"] == "PASSED_DECLARED_TARGET" and stored["half"] == "confirm"
    capsys.readouterr()
    with pytest.raises(PermissionError, match="CONFIRM_RECORD_REQUIRED_AND_WRITE_ONCE"):
        si.main(arguments)
    with pytest.raises(PermissionError, match="CONFIRM_RECORD_REQUIRED_AND_WRITE_ONCE"):
        si.main(arguments[:-2])
