"""Generated software controls, never medical model performance evidence."""
import copy
import csv
from contextlib import ExitStack
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image
import torch

from ml_training import classify, classification_development as trainer, development_run
from ml_training.common import sha256_file


class Tiny(torch.nn.Module):
    def __init__(self, classes):
        super().__init__()
        self.pool = torch.nn.AdaptiveAvgPool2d(1)
        self.fc = torch.nn.Linear(3, classes)

    def forward(self, images):
        return self.fc(self.pool(images).flatten(1))


class ClassifierIsolation(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.rows = []
        self.root.joinpath("dataset_registry").mkdir()
        self.root.joinpath("model_registry").mkdir()
        self.root.joinpath("originals").mkdir()
        records = []
        for index, split in enumerate(["train"] * 5 + ["val"] * 4 + ["test"] * 2):
            source = self.root / f"image{index}.png"
            array = np.random.default_rng(index).integers(0, 256, (64, 64, 3), dtype=np.uint8)
            Image.fromarray(array).save(source)
            row = {"entry": source.name, "path": str(source), "split": split, "group_id": f"g{index}", "label": str(index % 2)}
            self.rows.append(row)
            records.append({**row, "row_index": index, "source_sha256": sha256_file(source), "training_rgb_sha256": __import__('hashlib').sha256(array.tobytes()).hexdigest(),
                            "width": 64, "height": 64, "status": "DECODED", "bytes": source.stat().st_size})
        self.manifest = self.root / "samples.csv"
        self.write_rows()
        cp = self.root / "originals/model.pt"
        torch.save({"kind": "image_classifier", "arch": "resnet18", "state_dict": Tiny(2).state_dict(), "classes": ["0", "1"],
                    "task_id": "fixture", "dataset_version": "fixture-v1", "image_size": 64}, cp)
        for name in ("report.json", "model-card.md"): self.root.joinpath("originals", name).write_text("original fixture " + name)
        self.registry = {"models": [{"model_id": "fixture", "artifact_bundle": {"checkpoint_path": "originals/model.pt", "checkpoint_sha256": sha256_file(cp),
                         "evaluation_report_path": "originals/report.json", "model_card_path": "originals/model-card.md"}}]}
        self.root.joinpath("model_registry/models.json").write_text(json.dumps(self.registry))
        self.tasks = {"datasets": [{"id": "fixture", "title": "GENERATED SOFTWARE CONTROL", "license": {"name": "SYNTHETIC_TEST_ONLY"},
            "tasks": [{"task_id": "fixture", "type": "CLASSIFICATION", "training_eligible": True, "validation_ready": True,
                "preparation": {"sample_manifest": str(self.manifest), "dataset_version": "fixture-v1"}}]}]}
        self.write_tasks()
        self.records = self.root / "records.jsonl"
        self.records.write_text("".join(json.dumps(row) + "\n" for row in records))
        findings = self.root / "findings.json"; findings.write_text("{}")
        self.audit = self.root / "audit.json"
        self.audit_data = {"schema_version": "medtwin.classifier-pixel-audit.v1", "manifests": [{"manifest": str(self.manifest),
            "manifest_sha256": sha256_file(self.manifest), "source_manifest_unchanged": True, "rows": len(self.rows), "statuses": {"DECODED": len(self.rows)},
            "cross_split_pixel_duplicate_sets": 0, "within_task_label_conflict_sets": 0, "failed_or_deferred_rows": [],
            "records_path": str(self.records), "records_sha256": sha256_file(self.records), "identity_findings_path": str(findings), "identity_findings_sha256": sha256_file(findings)}]}
        self.write_audit()
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(trainer, "ROOT", self.root))
        self.stack.enter_context(patch.object(development_run, "ROOT", self.root))
        self.stack.enter_context(patch.object(trainer, "enforce_training_license", return_value={"scope": "GENERATED_SOFTWARE_CONTROL_ONLY"}))
        self.real_source_rights = trainer.source_weight_rights
        self.stack.enter_context(patch.object(trainer, "source_weight_rights", return_value={"allowed": True, "blockers": [], "scope": "GENERATED_SOFTWARE_CONTROL_ONLY"}))
        self.stack.enter_context(patch.object(classify, "build", side_effect=lambda arch, classes, *, pretrained: Tiny(classes) if pretrained is False else self.fail("Network download attempted")))

    def write_rows(self):
        with self.manifest.open("w", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=self.rows[0].keys()); writer.writeheader(); writer.writerows(self.rows)

    def write_tasks(self): self.root.joinpath("dataset_registry/tasks.json").write_text(json.dumps(self.tasks))
    def write_audit(self): self.audit.write_text(json.dumps(self.audit_data))
    def args(self, name="run"):
        return ["--task-id", "fixture", "--model-id", "fixture", "--display-name", "GENERATED SOFTWARE CONTROL", "--modality", "fixture", "--anatomy", "fixture",
                "--development-only", "--output", str(self.root / "artifacts" / name), "--pixel-audit", str(self.audit), "--epochs", "1", "--batch-size", "2", "--image-size", "64"]

    def test_actual_gradient_training_keeps_test_and_originals_protected(self):
        originals = {p: sha256_file(p) for p in [self.manifest, self.root / "dataset_registry/tasks.json", self.root / "model_registry/models.json", *self.root.joinpath("originals").iterdir()]}
        original_open = Image.open
        def guarded(path, *args, **kwargs):
            self.assertNotIn(Path(path).name, {row["entry"] for row in self.rows if row["split"] == "test"})
            return original_open(path, *args, **kwargs)
        with patch.object(Image, "open", side_effect=guarded): self.assertEqual(trainer.main(self.args()), 0)
        directory = self.root / "artifacts/run"
        report = json.loads(directory.joinpath("report.json").read_text())
        self.assertEqual(report["selection"]["candidates"]["resnet18"]["history"][0]["training_images"], 5)
        self.assertEqual(report["held_out_test"]["status"], "NOT_EVALUATED")
        self.assertFalse(report["target_98_percent_qualified"])
        self.assertEqual(report["pixel_evidence"]["source_bytes_rechecked"], 11)
        self.assertEqual(report["validation"]["confidence_intervals_95"]["status"], "WITHHELD_REUSED_MODEL_SELECTION_AND_CALIBRATION_VALIDATION")
        self.assertTrue(all(sha256_file(path) == digest for path, digest in originals.items()))
        candidate = json.loads(directory.joinpath("candidate.json").read_text())
        self.assertEqual(len(candidate["artifacts"]), 8)
        self.assertTrue(all(sha256_file(directory / item["path"]) == item["sha256"] for item in candidate["artifacts"].values()))
        checkpoint = torch.load(directory / "model.pt", weights_only=True)
        before = torch.load(self.root / "originals/model.pt", weights_only=True)["state_dict"]
        self.assertTrue(any(not torch.equal(before[key], value) for key, value in checkpoint["state_dict"].items()))
        with directory.joinpath("predictions-validation.csv").open() as handle: predictions = list(csv.DictReader(handle))
        selected = classify.development_rows(self.rows, enabled=True, seed=20261024)
        val = [row for row in selected if row["split"] == "val"]
        net = Tiny(2); net.load_state_dict(checkpoint["state_dict"]); net.eval()
        _, tf = classify.transforms_for(64)
        loader = torch.utils.data.DataLoader(classify.ImageSet(val, ["0", "1"], tf), batch_size=2)
        logits, _ = classify.logits_for(net, loader, torch.device("cpu"))
        actual = classify.softmax(logits, checkpoint["temperature"])
        np.testing.assert_allclose([[float(row['p_0']), float(row['p_1'])] for row in predictions], actual, atol=1e-7)
        with self.assertRaisesRegex(ValueError, "NEW_OUTPUT_DIRECTORY_REQUIRED"): trainer.main(self.args())

    def test_a_run_resumed_after_training_writes_its_report(self):
        """11 December 2026: a run resumed after every architecture had trained crashed on report.json, because the
        source snapshot was only set for a new run."""
        real = trainer.validation_metrics
        with patch.object(trainer, "validation_metrics", side_effect=RuntimeError("SIMULATED_INTERRUPTION")):
            with self.assertRaisesRegex(RuntimeError, "SIMULATED_INTERRUPTION"): trainer.main(self.args("resumed"))
        with patch.object(trainer, "validation_metrics", side_effect=real) as metrics:
            self.assertEqual(trainer.main(self.args("resumed") + ["--resume"]), 0)
            metrics.assert_called_once()
        directory = self.root / "artifacts/resumed"
        report = json.loads(directory.joinpath("report.json").read_text(encoding="utf-8"))
        snapshot = json.loads(directory.joinpath("source-snapshot.json").read_text(encoding="utf-8"))
        self.assertEqual(report["code_sha256"], snapshot["code_sha256"])
        self.assertEqual(report["selection"]["candidates"]["resnet18"]["history"][0]["training_images"], 5)
        self.assertTrue(directory.joinpath("candidate.json").is_file())

    def test_prepare_does_not_construct_models_or_open_images(self):
        with patch.object(classify, "build", side_effect=AssertionError("model")), patch.object(Image, "open", side_effect=AssertionError("image")):
            self.assertEqual(classify.main(self.args() + ["--prepare-only"]), 0)
        preparation = json.loads(self.root.joinpath("artifacts/run/preparation.json").read_text())
        self.assertFalse(preparation["model_constructed"])

    def test_default_and_missing_fresh_output_refused(self):
        args = self.args()
        args.remove("--development-only")
        with self.assertRaises(SystemExit): classify.main(args)
        with self.assertRaisesRegex(PermissionError, "RETIRED"): classify.write_model_card(None)

    def test_rights_denial_precedes_manifest_read(self):
        from ml_training.volumetric_manifest import enforce_training_license
        with patch.object(trainer, "enforce_training_license", side_effect=enforce_training_license), patch.object(trainer, "read_samples", side_effect=AssertionError("manifest opened")):
            with self.assertRaisesRegex(PermissionError, "not VERIFIED"): trainer.main(self.args())
        self.assertFalse(self.root.joinpath("artifacts/run").exists())

    def test_complete_manifest_leakage_precedes_caps_and_output(self):
        self.rows[-1]["group_id"] = self.rows[0]["group_id"]; self.write_rows()
        with self.assertRaisesRegex(ValueError, "CROSS_SPLIT"): trainer.main(self.args() + ["--max-train-samples", "2", "--prepare-only"])
        self.assertFalse(self.root.joinpath("artifacts/run").exists())

    def test_manifest_identities_and_duplicates(self):
        for field in ("path", "group_id", "patient_id", "subject_cluster", "study_id", "source_sha256"):
            rows = copy.deepcopy(self.rows)
            rows[0][field] = rows[-1][field] = "same"
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "CROSS_SPLIT"): trainer.check_manifest(rows)
        rows = copy.deepcopy(self.rows); rows[-1]["entry"] = rows[0]["entry"]
        with self.assertRaisesRegex(ValueError, "DUPLICATE"): trainer.check_manifest(rows)

    def test_changed_source_bytes_refused_before_output(self):
        Path(self.rows[-1]["path"]).write_bytes(b"CHANGED PROTECTED TEST BYTES")
        with self.assertRaisesRegex(ValueError, "SOURCE_IMAGE_CHANGED"): trainer.main(self.args())
        self.assertFalse(self.root.joinpath("artifacts/run").exists())

    def test_receipt_and_manifest_changes_refused(self):
        self.records.write_text(self.records.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "RECEIPT_CHANGED"): trainer.main(self.args() + ["--prepare-only"])
        self.audit_data["manifests"][0]["manifest_sha256"] = "0" * 64; self.write_audit()
        with self.assertRaisesRegex(ValueError, "MANIFEST_CHANGED"): trainer.main(self.args() + ["--prepare-only"])

    def test_missing_audit_can_prepare_but_cannot_fit(self):
        args = self.args(); at = args.index("--pixel-audit"); del args[at:at+2]
        with self.assertRaisesRegex(PermissionError, "FULL_NATIVE_RGB"): trainer.main(args)
        self.assertEqual(trainer.main(args + ["--prepare-only"]), 0)

    def test_report_cannot_hide_cross_split_copies(self):
        records = [json.loads(line) for line in self.records.read_text().splitlines()]
        records[-1]["training_rgb_sha256"] = records[0]["training_rgb_sha256"]
        self.records.write_text("".join(json.dumps(row) + "\n" for row in records))
        self.audit_data["manifests"][0]["records_sha256"] = sha256_file(self.records); self.write_audit()
        with self.assertRaisesRegex(ValueError, "SUMMARY_MISMATCH"): trainer.main(self.args() + ["--prepare-only"])
        self.audit_data["manifests"][0].update(cross_split_pixel_duplicate_sets=1); self.write_audit()
        self.assertEqual(trainer.main(self.args() + ["--prepare-only"]), 0)
        with self.assertRaisesRegex(PermissionError, "CROSS_SPLIT_NATIVE_RGB"): trainer.main(self.args("fit"))

    def test_test_labels_do_not_define_output_classes(self):
        self.rows[-1]["label"] = "TEST_ONLY_SENTINEL"; self.write_rows()
        self.audit_data["manifests"][0]["manifest_sha256"] = sha256_file(self.manifest); self.write_audit()
        self.assertEqual(trainer.main(self.args() + ["--prepare-only"]), 0)
        snapshot = json.loads(self.root.joinpath("artifacts/run/source-snapshot.json").read_text())
        self.assertEqual(snapshot["classes"], ["0", "1"])

    def test_source_checkpoint_hash_and_identity_refused(self):
        self.root.joinpath("originals/model.pt").write_bytes(b"CHANGED")
        with self.assertRaisesRegex(ValueError, "SOURCE_CHECKPOINT_CHANGED"): trainer.main(self.args() + ["--prepare-only"])

    def test_operator_hold_through_dataset_alias(self):
        from ml_training import authorization
        # Exercise an actual unapproved fixture, independently of the owner's
        # separately approved CPU research on this workstation.
        held = self.root / "held-protocol.json"
        held.write_text(json.dumps({"state": "BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW",
                                    "operational_authorization": {"gpu_training_authorized": False}}))
        self.tasks["datasets"][0]["id"] = "kits19"; self.write_tasks()
        with patch.object(authorization, "PROTOCOL", held), patch.object(authorization, "CPU_PROTOCOL", self.root / "no-cpu-approval.json"):
            with self.assertRaisesRegex(PermissionError, "BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW"):
                trainer.main(self.args() + ["--prepare-only"])
        self.assertFalse(self.root.joinpath("artifacts/run").exists())

    def test_source_weight_rights_fail_closed_without_approval(self):
        with patch.object(trainer, "source_weight_rights", side_effect=self.real_source_rights):
            self.assertEqual(trainer.main(self.args() + ["--prepare-only"]), 0)
            with self.assertRaisesRegex(PermissionError, "RIGHTS_INVENTORY_UNAVAILABLE"): trainer.main(self.args("fit"))
        self.assertFalse(self.root.joinpath("artifacts/fit").exists())

    def test_conflicting_labels_block_actual_fit(self):
        records = [json.loads(line) for line in self.records.read_text().splitlines()]
        records[1]["training_rgb_sha256"] = records[0]["training_rgb_sha256"]
        self.records.write_text("".join(json.dumps(row) + "\n" for row in records))
        self.audit_data["manifests"][0].update(records_sha256=sha256_file(self.records), within_task_label_conflict_sets=1)
        self.write_audit()
        with self.assertRaisesRegex(PermissionError, "ANNOTATION_REVIEW"): trainer.main(self.args())
        self.assertFalse(self.root.joinpath("artifacts/run").exists())

    def test_label_conflicts_only_inside_the_sealed_test_split_do_not_block_development(self):
        records = [json.loads(line) for line in self.records.read_text().splitlines()]
        records[10]["training_rgb_sha256"] = records[9]["training_rgb_sha256"]
        self.records.write_text("".join(json.dumps(row) + "\n" for row in records))
        self.audit_data["manifests"][0].update(records_sha256=sha256_file(self.records), within_task_label_conflict_sets=1)
        self.write_audit()
        self.assertEqual(trainer.main(self.args("fit")), 0)
        report = json.loads(self.root.joinpath("artifacts/fit/report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["pixel_evidence"]["blockers"], [])
        self.assertEqual(report["pixel_evidence"]["test_only_label_conflict_sets"], 1)

    def test_registered_checkpoint_semantics_must_match(self):
        path = self.root / "originals/model.pt"
        checkpoint = torch.load(path, weights_only=True); checkpoint["classes"] = ["1", "0"]
        torch.save(checkpoint, path)
        self.registry["models"][0]["artifact_bundle"]["checkpoint_sha256"] = sha256_file(path)
        self.root.joinpath("model_registry/models.json").write_text(json.dumps(self.registry))
        with self.assertRaisesRegex(ValueError, "CLASSES_OR_SIZE_MISMATCH"): trainer.main(self.args())

    def test_undefined_metrics_are_null_and_do_not_claim_independence(self):
        result = trainer.validation_metrics(np.array([[3., 0.], [3., 0.]], dtype=np.float32), np.array([0, 0]), 1., ["0", "1"])
        self.assertIsNone(result["per_class"][1]["precision"])
        self.assertIsNone(result["per_class"][1]["recall"])
        self.assertIsNone(result["per_class"][1]["auroc_one_vs_rest"])
        json.dumps(result, allow_nan=False)

    def test_nonfinite_hyperparameters_refused(self):
        for option, value in [("--lr", "nan"), ("--lr", "inf"), ("--weight-decay", "-1"), ("--threads", "0")]:
            with self.subTest(option=option, value=value), self.assertRaises(SystemExit): trainer.main(self.args() + [option, value])


if __name__ == "__main__": unittest.main()
