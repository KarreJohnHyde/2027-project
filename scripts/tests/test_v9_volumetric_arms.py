"""Generated software controls for the V9 volumetric arms (SegResNetDS, sealed test, protocol binding);
never medical performance evidence."""
from pathlib import Path
import json
from typing import Any

import pytest
import torch
from monai.losses import DiceCELoss

from ml_training import v9_protocol, volumetric
from ml_training.common import sha256_file


def config(root, manifest, name, **changes):
    values: dict[str, Any] = dict(manifest_path=manifest, output_dir=root / name, device="cpu", epochs=1, batch_size=2, patch_size=(16, 16, 16),
                  channels=(4, 8), patches_per_case=1, workers=0, seed=20261024, torch_threads=1, allow_synthetic_test_fixture=True)
    values.update(changes)
    return volumetric.TrainConfig(**values)


def test_segresnet_ds_trains_with_deep_supervision_and_keeps_the_test_split_sealed(tmp_path):
    manifest = volumetric.create_synthetic_fixture(tmp_path / "fixture")
    result = volumetric.run_training(config(tmp_path, manifest, "run", architecture="segresnet_ds", evaluate_test=False, save_predictions=True))
    assert result["execution_status"] == "COMPLETE"
    assert result["held_out_test"] == {"status": "SEALED_NOT_OPENED", "case_count": 1}
    assert result["trainer_version"] == volumetric.SEGRESNET_DS_TRAINER_VERSION
    assert result["architecture"]["name"] == "monai.networks.nets.SegResNetDS"
    assert not (tmp_path / "run" / "held_out_predictions").exists()
    payload = torch.load(result["checkpoint"]["path"], map_location="cpu", weights_only=False)
    assert payload["trainer_version"] == volumetric.SEGRESNET_DS_TRAINER_VERSION


def test_default_unet_path_is_unchanged(tmp_path):
    manifest = volumetric.create_synthetic_fixture(tmp_path / "fixture")
    result = volumetric.run_training(config(tmp_path, manifest, "run", patch_size=(12, 12, 12)))
    assert result["trainer_version"] == volumetric.TRAINER_VERSION and result["held_out_test"]["case_count"] == 1
    assert result["architecture"]["name"] == "monai.networks.nets.UNet"


def test_deep_supervision_loss_weights_every_output_against_resampled_masks():
    loss = DiceCELoss(to_onehot_y=True, softmax=True)
    masks = torch.zeros(1, 1, 8, 8, 8, dtype=torch.long); masks[..., 2:6, 2:6, 2:6] = 1
    outputs = [torch.randn(1, 2, 8, 8, 8), torch.randn(1, 2, 4, 4, 4)]
    value = volumetric.deep_supervision_loss(loss, outputs, masks)
    expected = (1.0 * loss(outputs[0], masks) + 0.5 * loss(outputs[1], masks[..., ::2, ::2, ::2])) / 1.5
    assert torch.isclose(value, expected, atol=1e-5)
    assert torch.isclose(volumetric.deep_supervision_loss(loss, outputs[0], masks), loss(outputs[0], masks))


def multichannel_config(trainer, manifest, output, **changes):
    values: dict[str, Any] = dict(manifest_path=manifest, output_dir=output, model_id="synthetic_smoke", channel_names=("A", "B"), device="cpu", epochs=1,
                  iterations_per_epoch=2, batch_size=2, patch_size=(16, 16, 8), init_filters=8, blocks_down=(1, 1), blocks_up=(1,),
                  validate_every=1, amp=False, workers=0, target_spacing=(2.0, 2.0, 2.0), sw_batch_size=1, allow_synthetic_test_fixture=True)
    values.update(changes)
    return trainer.Config(**values)


def test_multichannel_segresnet_ds_development_run_selects_on_validation_and_never_opens_test(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    settings = trainer.launch_settings(multichannel_config(trainer, manifest, tmp_path / "x", network="segresnet_ds"))
    result = trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "run", network="segresnet_ds", development_only=True,
                                                     training_protocol=protocol_file(tmp_path, manifest, pre_run_receipts={"launch_settings": settings})))
    assert result["license_gate"]["training_protocol"]["launch_settings"] == settings
    assert result["execution_status"] == "DEVELOPMENT_COMPLETE_TEST_NOT_EVALUATED"
    assert result["held_out_test"]["status"] == "NOT_EVALUATED"
    assert result["license_gate"]["training_protocol"]["candidate"] == "uxnet_or_segresnet_ds"
    saved = torch.load(result["checkpoint"]["path"], map_location="cpu", weights_only=True)
    assert saved["architecture"]["name"] == "monai.networks.nets.SegResNetDS"


def test_multichannel_protocol_runs_require_development_only_and_default_identity_is_unchanged(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    with pytest.raises(ValueError, match="TEST_SPLIT_SEALED"):
        trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "a", network="segresnet_ds",
                                                 training_protocol=protocol_file(tmp_path, manifest)))
    assert multichannel_config(trainer, manifest, tmp_path / "b").architecture(3)["name"] == "monai.networks.nets.SegResNet"


def test_focal_tversky_is_zero_for_a_perfect_prediction_and_penalises_misses_more_than_false_alarms():
    from ml_training.volumetric_multichannel import focal_tversky_loss

    masks = torch.zeros(1, 1, 4, 4, 4, dtype=torch.long); masks[..., :2, :, :] = 1
    perfect = torch.where(torch.nn.functional.one_hot(masks[:, 0], 2).movedim(-1, 1).bool(), 20.0, -20.0)
    assert float(focal_tversky_loss(perfect, masks)) < 1e-3
    miss = torch.zeros(1, 2, 4, 4, 4); miss[:, 0] = 20.0  # every voxel background: all lesion voxels missed
    alarm = torch.zeros(1, 2, 4, 4, 4); alarm[:, 1] = 20.0  # every voxel lesion: all background voxels false alarms
    assert float(focal_tversky_loss(miss, masks)) > float(focal_tversky_loss(alarm, masks))


def test_multichannel_focal_tversky_run_records_its_loss(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    result = trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "run", network="segresnet_ds",
                                                     loss="dice_ce_focal_tversky", development_only=True))
    assert result["execution_status"] == "DEVELOPMENT_COMPLETE_TEST_NOT_EVALUATED"
    assert result["config"]["loss"] == "dice_ce_focal_tversky"
    with pytest.raises(ValueError, match="Class weights"):
        trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "w", loss="dice_ce_focal_tversky",
                                                 class_weights=(1.0, 2.0, 2.0), development_only=True))


def protocol_file(tmp_path, manifest, **changes):
    protocol = {"schema_version": v9_protocol.SCHEMA, "protocol_id": "p", "state": "RUNS_APPROVED", "runs_approved": True,
                "data": {"manifest_sha256": sha256_file(manifest)}, "training": {"candidates": ["uxnet_or_segresnet_ds"]}}
    protocol.update(changes)
    path = tmp_path / "p-v9.json"; path.write_text(json.dumps(protocol), encoding="utf-8")
    return path


def test_protocol_runs_must_seal_the_test_split_and_match_the_manifest(tmp_path):
    manifest = volumetric.create_synthetic_fixture(tmp_path / "fixture")
    with pytest.raises(ValueError, match="TEST_SPLIT_SEALED"):
        volumetric.run_training(config(tmp_path, manifest, "a", architecture="segresnet_ds", training_protocol=protocol_file(tmp_path, manifest)))
    with pytest.raises(ValueError, match="PROTOCOL_MANIFEST_MISMATCH"):
        volumetric.run_training(config(tmp_path, manifest, "b", architecture="segresnet_ds", evaluate_test=False,
                                       training_protocol=protocol_file(tmp_path, manifest, data={"manifest_sha256": "0" * 64})))
    with pytest.raises(PermissionError, match="PROTOCOL_RUNS_NOT_APPROVED"):
        volumetric.run_training(config(tmp_path, manifest, "c", architecture="segresnet_ds", evaluate_test=False,
                                       training_protocol=protocol_file(tmp_path, manifest, state="PROPOSED_AWAITING_OWNER_APPROVAL")))
    with pytest.raises(ValueError, match="PROTOCOL_CANDIDATE_MISMATCH"):
        volumetric.run_training(config(tmp_path, manifest, "d", evaluate_test=False, patch_size=(12, 12, 12),
                                       training_protocol=protocol_file(tmp_path, manifest)))
    result = volumetric.run_training(config(tmp_path, manifest, "e", architecture="segresnet_ds", evaluate_test=False,
                                            training_protocol=protocol_file(tmp_path, manifest)))
    assert result["training_protocol"]["candidate"] == "uxnet_or_segresnet_ds"


def test_registered_3d_candidates_map_to_the_segresnet_ds_arm():
    from ml_training import volumetric_multichannel as trainer

    for name in ("uxnet_or_segresnet_ds", "segresnet_ds_dwi_adc_flair_v2", "segresnet_anisotropic_1_25mm"):
        assert name in trainer.PROTOCOL_CANDIDATES["segresnet_ds"]
    assert trainer.PROTOCOL_CANDIDATES["segresnet"] == ("segresnet_region_hierarchy_brats",)


def test_region_dice_is_zero_for_a_perfect_prediction_and_counts_nested_regions():
    from ml_training.volumetric_multichannel import region_dice_loss

    masks = torch.zeros(1, 1, 6, 6, 6, dtype=torch.long); masks[..., 1:5, 1:5, 1:5] = 1; masks[..., 2:4, 2:4, 2:4] = 3
    perfect = torch.where(torch.nn.functional.one_hot(masks[:, 0], 4).movedim(-1, 1).bool(), 30.0, -30.0)
    regions = {"whole": [1, 2, 3], "core": [2, 3], "enhancing": [3]}
    assert float(region_dice_loss(perfect, masks, regions)) < 1e-3
    # Predicting label 2 where the truth is 3 is right for "whole" and "core" but wrong for "enhancing".
    swapped = perfect.clone(); swapped[:, [2, 3]] = swapped[:, [3, 2]]
    assert 0.2 < float(region_dice_loss(swapped, masks, regions)) < 0.5


def test_modality_dropout_zeroes_at_most_one_channel_per_sample_and_is_off_by_default():
    from ml_training.volumetric_multichannel import modality_dropout

    images = torch.ones(8, 4, 2, 2, 2)
    assert modality_dropout(images, 0.0) is images
    out = modality_dropout(images, 1.0, torch.Generator().manual_seed(0))
    zeroed = (out.flatten(2).abs().sum(-1) == 0)
    assert zeroed.sum(1).tolist() == [1] * 8 and torch.equal(images, torch.ones_like(images))


def test_multichannel_region_loss_run_and_its_guards(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    result = trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "run", loss="dice_ce_region",
                                                     regions={"any": [1]}, modality_dropout=0.5, development_only=True))
    assert result["config"]["loss"] == "dice_ce_region" and result["config"]["modality_dropout"] == 0.5
    with pytest.raises(ValueError, match="needs --regions"):
        trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "r", loss="dice_ce_region", development_only=True))
    with pytest.raises(ValueError, match="foreground label ids"):
        trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "work" / "s", loss="dice_ce_region",
                                                 regions={"bad": [1, 2]}, development_only=True))


def test_focal_tversky_gradient_stays_finite_at_a_perfect_prediction():
    from ml_training.volumetric_multichannel import focal_tversky_loss

    masks = torch.zeros(1, 1, 4, 4, 4, dtype=torch.long); masks[..., 1:3, 1:3, 1:3] = 1
    logits = torch.where(torch.nn.functional.one_hot(masks[:, 0], 2).movedim(-1, 1).bool(), 60.0, -60.0).requires_grad_()
    focal_tversky_loss(logits, masks).backward()
    assert torch.isfinite(logits.grad).all()


def test_v9_arm_settings_on_real_data_need_an_approved_protocol(tmp_path, monkeypatch):
    import json
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    data = json.loads(manifest.read_text(encoding="utf-8")); data["synthetic_test_fixture"] = False
    real = tmp_path / "real.json"; real.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(trainer, "enforce_training_license", lambda *a, **k: {})
    monkeypatch.setattr("ml_training.authorization.require_training_authorization", lambda *a, **k: None)
    for arm in ({"network": "segresnet_ds"}, {"loss": "dice_ce_focal_tversky"}, {"modality_dropout": 0.1}):
        with pytest.raises(ValueError, match="V9_ARM_REQUIRES_APPROVED_PROTOCOL"):
            trainer.run_training(multichannel_config(trainer, real, tmp_path / "run", development_only=True, **arm))


def test_sealed_run_never_touches_test_files(tmp_path):
    """Deleting every test-split payload must not matter to a sealed run: nothing of the test split is opened."""
    import json

    manifest = volumetric.create_synthetic_fixture(tmp_path / "fixture")
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for case in data["cases"]:
        if case["split"] == "test":
            for key in ("image_path", "label_path", "mask_path"):
                if case.get(key):
                    (Path(data["dataset_root"]) / case[key]).unlink(missing_ok=True)
    result = volumetric.run_training(config(tmp_path, manifest, "run", architecture="segresnet_ds", evaluate_test=False))
    assert result["held_out_test"]["status"] == "SEALED_NOT_OPENED"


def test_segresnet_ds_on_real_data_needs_an_approved_protocol(tmp_path, monkeypatch):
    import json

    manifest = volumetric.create_synthetic_fixture(tmp_path / "fixture")
    data = json.loads(manifest.read_text(encoding="utf-8")); data["synthetic_test_fixture"] = False
    real = tmp_path / "real.json"; real.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(volumetric, "enforce_training_license", lambda *a, **k: {})
    with pytest.raises(ValueError, match="V9_ARM_REQUIRES_APPROVED_PROTOCOL"):
        volumetric.run_training(config(tmp_path, real, "run", architecture="segresnet_ds", evaluate_test=False))


def test_validation_reports_lesion_detection_when_enabled(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    result = trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "run", lesion_detection=True, development_only=True))
    lesions = result["epochs"][-1]["validation_lesion_detection"]
    assert {"lesion_f1", "lesion_sensitivity", "component_precision"} <= set(lesions)
    plain = trainer.run_training(multichannel_config(trainer, manifest, tmp_path / "plain", development_only=True))
    assert "validation_lesion_detection" not in plain["epochs"][-1]


def test_multichannel_protocol_run_must_match_the_receipt_launch_settings(tmp_path):
    from ml_training import volumetric_multichannel as trainer

    manifest = trainer.create_synthetic_fixture(tmp_path / "work")
    approved = trainer.launch_settings(multichannel_config(trainer, manifest, tmp_path / "x", network="segresnet_ds"))
    differing = multichannel_config(trainer, manifest, tmp_path / "a", network="segresnet_ds", development_only=True, learning_rate=0.01,
                                    training_protocol=protocol_file(tmp_path, manifest, pre_run_receipts={"launch_settings": approved}))
    with pytest.raises(ValueError, match="LAUNCH_SETTINGS_DIFFER_FROM_RECEIPT: learning_rate"):
        trainer.run_training(differing)
    missing = multichannel_config(trainer, manifest, tmp_path / "b", network="segresnet_ds", development_only=True,
                                  training_protocol=protocol_file(tmp_path, manifest))
    with pytest.raises(ValueError, match="LAUNCH_SETTINGS_RECEIPT_REQUIRED"):
        trainer.run_training(missing)


def test_launch_settings_bind_every_training_relevant_field():
    """Second Codex review: weight decay, dropout, decoder depth, validation cadence, AMP and sliding-window settings were
    outside the receipt. Every Config field is now bound unless it is on the short operational list."""
    import dataclasses
    from ml_training import volumetric_multichannel as trainer

    bound = set(trainer.launch_settings(multichannel_config(trainer, Path("m.json"), Path("o"))))
    fields = {field.name for field in dataclasses.fields(trainer.Config)}
    assert bound == fields - set(trainer.LAUNCH_SETTINGS_UNBOUND)
    assert {"weight_decay", "dropout", "blocks_up", "validate_every", "amp", "overlap", "sliding_window_mode", "sw_batch_size",
            "ct_clip_hu", "ct_mean", "ct_std", "model_id"} <= bound
