"""Isolated image-classifier development; final evaluation is a separate protocol."""
from __future__ import annotations

# CLI-only process isolation; library imports keep the caller's device policy.
if __name__ == "__main__":
    from ml_training.cpu_launch import configure_cpu_environment
    configure_cpu_environment()


import argparse
import copy
import csv
import json
import math
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from ml_training import classify, v9_protocol
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, bootstrap_ci, load_resume, read_samples, save_resume, seed_worker, set_seed, sha256_file
from ml_training.training_resume import RESUME_FILE, mark_test_started, restore_rng, rng_state, training_run_lock
from ml_training.cuda_memory import epoch_memory
from ml_training.development_run import DevelopmentRun
from ml_training.volumetric_manifest import enforce_training_license


def source_weight_rights(model_id: str, digest: str) -> dict:
    """Existing runnable weights are not by themselves permission to refit them."""
    from backend.app.services.resource_rights import gate_file
    path = ROOT / "rights_registry/resources.json"
    resource_id = model_id + ":weights"
    result = gate_file(path, [{"resource_id": resource_id, "sha256": digest}], "training", ROOT, required_types=("weights",))
    try:
        record = next(row for row in json.loads(path.read_text(encoding="utf-8"))["resources"] if row["resource_id"] == resource_id)
    except (OSError, ValueError, KeyError, StopIteration): record = {}
    if record.get("modification_allowed") is not True:
        result["blockers"] = sorted(set(result["blockers"] + ["WEIGHT_MODIFICATION_REVIEW_REQUIRED"]))
        result["allowed"] = False
    return {**result, "resource_id": resource_id, "approval_status": record.get("approval_status"), "approval_added": False}


def check_manifest(rows: list[dict]) -> None:
    """Check the complete manifest before caps and before discarding test metadata."""
    assignments = {key: {} for key in ("group_id", "path", "entry", "sha256", "source_sha256", "patient_id", "subject_cluster", "study_id")}
    entries = set()
    for row in rows:
        if row.get("split") not in {"train", "val", "test"} or any(not row.get(key) for key in ("entry", "path", "group_id")):
            raise ValueError("COMPLETE_MANIFEST_IDENTITIES_AND_SPLITS_REQUIRED")
        if row["entry"] in entries: raise ValueError("DUPLICATE_MANIFEST_ENTRY")
        entries.add(row["entry"])
        for key, seen in assignments.items():
            value = row.get(key)
            if not value: continue
            value = str(Path(value).resolve()).casefold() if key == "path" else str(value)
            if seen.setdefault(value, row["split"]) != row["split"]:
                raise ValueError("CROSS_SPLIT_MANIFEST_IDENTITY:" + key)
        if row["split"] != "test" and not row.get("label"):
            raise ValueError("DEVELOPMENT_LABEL_REQUIRED")


def pixel_evidence(path: Path | None, manifest: Path, rows: list[dict], *, verify_bytes: bool) -> dict:
    """Bind a full native-RGB review to exact manifest rows and current file bytes.

    Preparation does not open image files. Actual fitting additionally hashes all
    source bytes (including protected test bytes, without decoding/prediction).
    Test labels never enter class discovery, optimisation or calibration.
    """
    if path is None:
        return {"status": "REQUIRED_BEFORE_FITTING", "blockers": ["FULL_NATIVE_RGB_AUDIT_REQUIRED"], "source_bytes_rechecked": 0}
    report = json.loads(path.read_text(encoding="utf-8"))
    if report.get("schema_version") != "medtwin.classifier-pixel-audit.v1": raise ValueError("SUPPORTED_PIXEL_AUDIT_REQUIRED")
    matches = [item for item in report["manifests"] if Path(item["manifest"]).resolve() == manifest.resolve()]
    if len(matches) != 1: raise ValueError("EXACT_PIXEL_AUDIT_MANIFEST_REQUIRED")
    item = matches[0]
    if item["manifest_sha256"] != sha256_file(manifest) or item.get("source_manifest_unchanged") is not True:
        raise ValueError("PIXEL_AUDIT_MANIFEST_CHANGED")
    if item.get("rows") != len(rows) or item.get("statuses") != {"DECODED": len(rows)} or item.get("failed_or_deferred_rows"):
        raise ValueError("COMPLETE_DECODE_AUDIT_REQUIRED")
    records_path = Path(item["records_path"])
    findings_path = Path(item["identity_findings_path"])
    if sha256_file(records_path) != item["records_sha256"] or sha256_file(findings_path) != item["identity_findings_sha256"]:
        raise ValueError("PIXEL_AUDIT_RECEIPT_CHANGED")
    blockers = []
    if item.get("cross_split_pixel_duplicate_sets", 0): blockers.append("CROSS_SPLIT_NATIVE_RGB_COPIES_REQUIRE_CURATION")
    count = 0
    pixel_identities = {}
    with records_path.open(encoding="utf-8") as handle:
        for index, line in enumerate(handle):
            if index >= len(rows): raise ValueError("PIXEL_AUDIT_ROW_COUNT_MISMATCH")
            record, row = json.loads(line), rows[index]
            if (record.get("row_index") != index or record.get("status") != "DECODED"
                    or any(record.get(key) != row.get(key) for key in ("entry", "split", "group_id"))
                    or Path(record["path"]).resolve() != Path(row["path"]).resolve()
                    or (row["split"] != "test" and record.get("label") != row.get("label"))
                    or not record.get("source_sha256") or not record.get("training_rgb_sha256")):
                raise ValueError("PIXEL_AUDIT_ROW_IDENTITY_MISMATCH")
            if verify_bytes and not blockers:
                source = Path(row["path"])
                if source.stat().st_size != record["bytes"] or sha256_file(source) != record["source_sha256"]:
                    raise ValueError("SOURCE_IMAGE_CHANGED_SINCE_PIXEL_AUDIT:" + row["entry"])
            identity = pixel_identities.setdefault((record.get("width"), record.get("height"), record["training_rgb_sha256"]), {"splits": set(), "labels": set(), "count": 0})
            identity["splits"].add(row["split"])
            # Annotation integrity only; these labels never enter optimisation.
            identity["labels"].add(record.get("label"))
            identity["count"] += 1
            count += 1
    if count != len(rows): raise ValueError("PIXEL_AUDIT_ROW_COUNT_MISMATCH")
    cross = sum(len(value["splits"]) > 1 for value in pixel_identities.values())
    conflicts = sum(len(value["labels"]) > 1 for value in pixel_identities.values())
    if cross != item.get("cross_split_pixel_duplicate_sets", 0) or conflicts != item.get("within_task_label_conflict_sets", 0):
        raise ValueError("PIXEL_AUDIT_IDENTITY_SUMMARY_MISMATCH")
    # Identical pixels with different labels block fitting when a training or validation row is in the set. A conflict
    # wholly inside the sealed test split cannot reach fitting; it is recorded for whoever later scores that split.
    development_conflicts = sum(len(value["labels"]) > 1 and value["splits"] != {"test"} for value in pixel_identities.values())
    if development_conflicts: blockers.append("IDENTICAL_RGB_LABEL_CONFLICTS_REQUIRE_ANNOTATION_REVIEW")
    return {"status": "BLOCKED_PENDING_CURATION" if blockers else "CURRENT_BYTES_MATCH_REVIEWED_RGB" if verify_bytes else "DATED_AUDIT_BOUND_NO_CURRENT_IMAGE_READ",
            "blockers": blockers, "audit_path": str(path.resolve()), "audit_sha256": sha256_file(path),
            "manifest_sha256": item["manifest_sha256"], "reviewed_rows": count,
            "source_bytes_rechecked": count if verify_bytes and not blockers else 0,
            "cross_split_pixel_duplicate_sets": item.get("cross_split_pixel_duplicate_sets", 0),
            "label_conflict_sets": item.get("within_task_label_conflict_sets", 0), "test_only_label_conflict_sets": conflicts - development_conflicts,
            "notice": "Native identical-pixel checks do not establish independent patient identity or annotation quality."}


def cached_imagenet_weights(arch: str) -> dict:
    """ImageNet initialisation only from the local torch cache; never downloaded here."""
    _constructor, weights = classify.ARCHITECTURES[arch]
    path = Path(torch.hub.get_dir()) / "checkpoints" / Path(weights.url).name
    if not path.is_file():
        raise FileNotFoundError("IMAGENET_WEIGHTS_NOT_IN_LOCAL_CACHE:" + arch)
    return {"arch": arch, "weights": str(weights), "path": str(path), "sha256": sha256_file(path), "downloads": False}


def bind_curated(canonical: list[dict], curated: list[dict]) -> dict:
    """A curated manifest may only drop training and validation rows of the canonical one, in order; the test split is untouched."""
    position = 0
    for row in curated:
        while position < len(canonical) and canonical[position] != row:
            if canonical[position]["split"] == "test": raise ValueError("CURATION_MAY_NOT_REMOVE_OR_CHANGE_TEST_ROWS")
            position += 1
        if position == len(canonical): raise ValueError("CURATED_ROWS_MUST_BE_AN_ORDERED_SUBSET_OF_THE_CANONICAL_MANIFEST")
        position += 1
    if any(row["split"] == "test" for row in canonical[position:]): raise ValueError("CURATION_MAY_NOT_REMOVE_OR_CHANGE_TEST_ROWS")
    removed = len(canonical) - len(curated)
    if removed <= 0: raise ValueError("CURATION_REMOVES_NO_ROWS")
    return {"removed_rows": removed, "test_rows": sum(row["split"] == "test" for row in curated)}


def bound_protocol(path: Path, model_id: str, task_id: str) -> tuple[dict, str]:
    """A final test runs only under a protocol declared beforehand for exactly this model and task."""
    record = json.loads(path.read_text(encoding="utf-8"))
    if (record.get("status") != "DECLARED_BEFORE_RUN" or record.get("model_id") != model_id or record.get("task_id") != task_id
            or not record.get("primary_metric")):
        raise ValueError("PROTOCOL_DECLARED_FOR_THIS_MODEL_AND_TASK_REQUIRED")
    return record, sha256_file(path)


def train(arch, loaders, classes, args, dev, run, loss_weights, initial_state=None, resume=None, checkpoint=None):
    """Train one architecture. ``resume`` is this architecture's saved epoch state (ml_training/training_resume.py);
    ``checkpoint`` receives the full state after every epoch so an interruption loses at most the epoch in progress."""
    imagenet = getattr(args, "initialization", None) == "imagenet" and initial_state is None
    if imagenet: cached_imagenet_weights(arch)  # refuse before torchvision could try a download
    model = classify.build(arch, classes, pretrained=imagenet).to(dev)
    if initial_state is not None: model.load_state_dict(initial_state, strict=True)
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=args.weight_decay)
    steps = args.epochs * len(loaders["train"])
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=args.lr, total_steps=steps, pct_start=.15) if steps > 10 else None
    criterion = nn.CrossEntropyLoss(weight=loss_weights)
    best, best_f1, best_epoch, history, start = None, -1., -1, [], 1
    if resume is not None:
        model.load_state_dict(resume["model"]); optimizer.load_state_dict(resume["optimizer"])
        if scheduler is not None: scheduler.load_state_dict(resume["scheduler"])
        best, best_f1, best_epoch, history, start = resume["best"], resume["best_f1"], resume["best_epoch"], list(resume["history"]), resume["epoch"] + 1
    for epoch in range(start, args.epochs + 1):
        model.train(); total, seen = 0., 0
        for images, labels in loaders["train"]:
            images, labels = images.to(dev), labels.to(dev)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(dev.type, dtype=torch.bfloat16, enabled=dev.type == "cuda"):
                loss = criterion(model(images).float(), labels)
            if not torch.isfinite(loss): raise ValueError("NONFINITE_CLASSIFIER_LOSS")
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5., error_if_nonfinite=True)
            optimizer.step()
            if scheduler is not None: scheduler.step()
            total += float(loss.detach()) * len(labels); seen += len(labels)
        logits, targets = classify.logits_for(model, loaders["val"], dev)
        if not np.isfinite(logits).all(): raise ValueError("NONFINITE_VALIDATION_LOGITS")
        f1 = classify.macro_f1(targets, logits.argmax(1), classes)
        record = {"arch": arch, "epoch": epoch, "training_images": seen, "train_loss": total / seen, "validation_macro_f1": f1,
                  **epoch_memory(dev)}
        history.append(record); run.log(**record)
        if f1 > best_f1:
            best, best_f1, best_epoch = copy.deepcopy({key: value.cpu() for key, value in model.state_dict().items()}), f1, epoch
        if checkpoint is not None:
            checkpoint({"arch": arch, "epoch": epoch, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict() if scheduler is not None else None, "best": best,
                        "best_f1": best_f1, "best_epoch": best_epoch, "history": history})
    return {"state": best, "val_macro_f1": best_f1, "best_epoch": best_epoch, "history": history}


def validation_metrics(logits, targets, temperature, classes):
    raw, probability = classify.softmax(logits), classify.softmax(logits, temperature)
    prediction = probability.argmax(1); k = len(classes)
    confusion = np.zeros((k, k), dtype=int)
    np.add.at(confusion, (targets, prediction), 1)
    per_class = []
    for i, name in enumerate(classes):
        tp = int(confusion[i, i]); fp = int(confusion[:, i].sum()) - tp
        fn = int(confusion[i].sum()) - tp; tn = int(confusion.sum()) - tp - fp - fn
        ratio = lambda numerator, denominator: numerator / denominator if denominator else None
        per_class.append({"class": name, "support": int(confusion[i].sum()), "precision": ratio(tp, tp + fp),
            "sensitivity": ratio(tp, tp + fn), "recall": ratio(tp, tp + fn), "specificity": ratio(tn, tn + fp),
            "f1": ratio(2 * tp, 2 * tp + fp + fn), "auroc_one_vs_rest": classify._auroc((targets == i).astype(int), probability[:, i])})
    return {"accuracy": float(np.mean(prediction == targets)), "macro_f1": classify.macro_f1(targets, prediction, k),
        "balanced_accuracy": classify.balanced_accuracy(targets, prediction, k), "per_class": per_class, "confusion_matrix": confusion.tolist(),
        "ece_uncalibrated": classify.expected_calibration_error(raw, targets), "ece_temperature_scaled": classify.expected_calibration_error(probability, targets),
        "brier_multiclass": float(np.mean(np.sum((probability - np.eye(k)[targets]) ** 2, axis=1))),
        "confidence_intervals_95": {"status": "WITHHELD_REUSED_MODEL_SELECTION_AND_CALIBRATION_VALIDATION", "independent_final_cohort": False}}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("task-id", "model-id", "display-name", "modality", "anatomy"): parser.add_argument("--" + name, required=True)
    parser.add_argument("--development-only", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--pixel-audit", type=Path)
    parser.add_argument("--initialization", choices=("registered", "random", "imagenet"), default="registered",
                        help="imagenet: torchvision ImageNet weights from the local cache only (never downloaded)")
    parser.add_argument("--protocol", type=Path, help="Protocol JSON declared before training; required by --final-test")
    parser.add_argument("--curated-manifest", type=Path, help="Manifest from ml_training.classifier_curation: canonical rows minus "
                        "training/validation rows removed for integrity; the canonical manifest and test rows are unchanged")
    parser.add_argument("--training-protocol", type=Path, help="Registered V9 training protocol; training needs its recorded run approval")
    parser.add_argument("--final-test", action="store_true",
                        help="After validation-only selection and calibration, predict and score the protected test split once")
    parser.add_argument("--resume", action="store_true",
                        help="Continue an interrupted run in --output from its resume.pt (identical settings, training unfinished)")
    parser.add_argument("--archs", help="Comma-separated architectures; registered initialisation requires the source architecture")
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=8)
    parser.add_argument("--image-size", type=int, default=224)
    parser.add_argument("--intensity-normalization", choices=("autocontrast",), help="Per-image contrast stretch before resizing, in training and evaluation")
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=1e-4)
    parser.add_argument("--class-weighting", choices=("inverse_frequency", "none"), default="inverse_frequency")
    parser.add_argument("--exploratory", action="store_true")
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--threads", type=int, default=2)
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--seed", type=int, default=20261024)
    parser.add_argument("--max-train-samples", type=int, default=0)
    parser.add_argument("--max-val-samples", type=int, default=0)
    args = parser.parse_args(argv)
    if (min(args.epochs, args.batch_size, args.threads) < 1 or args.image_size < 64
            or min(args.workers, args.max_train_samples, args.max_val_samples) < 0
            or not math.isfinite(args.lr) or args.lr <= 0 or not math.isfinite(args.weight_decay) or args.weight_decay < 0):
        parser.error("Positive finite training parameters, image size at least 64, and nonnegative caps/workers required")
    if args.final_test and (args.protocol is None or args.max_train_samples or args.max_val_samples):
        parser.error("--final-test requires --protocol and uncapped training and validation")
    require_training_authorization(args.model_id, args.task_id)
    with training_run_lock(DevelopmentRun.output_location(args.output)):
        return run_development(args)


def run_development(args) -> int:
    protocol, protocol_sha = bound_protocol(args.protocol, args.model_id, args.task_id) if args.protocol else (None, None)
    tasks_path, registry_path = ROOT / "dataset_registry/tasks.json", ROOT / "model_registry/models.json"
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    matches = [(d, t) for d in tasks["datasets"] for t in d["tasks"] if t["task_id"] == args.task_id]
    if len(matches) != 1: raise ValueError("EXACT_CANONICAL_CLASSIFICATION_TASK_REQUIRED")
    dataset, task = matches[0]
    require_training_authorization(args.model_id, dataset["id"])
    if task.get("type") not in {"CLASSIFICATION", "SUBJECT_CLASSIFICATION", "STUDY_IMAGE_CLASSIFICATION"}:
        raise ValueError("SUPPORTED_IMAGE_CLASSIFICATION_TASK_REQUIRED")
    if task.get("training_eligible") is not True: raise PermissionError("DATASET_NOT_TRAINING_ELIGIBLE")
    rights = enforce_training_license({"dataset_id": dataset["id"]}, tasks_path)
    prep = task["preparation"]; manifest = Path(prep["sample_manifest"])
    originals = {str(path): sha256_file(path) for path in (tasks_path, registry_path, manifest)}
    curation = None
    if args.curated_manifest:
        curation = bind_curated(read_samples(manifest), read_samples(args.curated_manifest))
        curation.update(canonical_manifest_sha256=sha256_file(manifest), curated_manifest=str(args.curated_manifest),
                        curated_manifest_sha256=sha256_file(args.curated_manifest))
        manifest = args.curated_manifest; originals[str(manifest)] = curation["curated_manifest_sha256"]
    all_rows = read_samples(manifest); check_manifest(all_rows)
    rows = classify.development_rows(all_rows, enabled=True, seed=args.seed, max_train=args.max_train_samples, max_val=args.max_val_samples)
    classes = sorted({row["label"] for row in rows})
    splits = {split: [row for row in rows if row["split"] == split] for split in ("train", "val")}
    if len(classes) < 2 or not splits["train"] or not splits["val"]: raise ValueError("MULTICLASS_TRAINING_AND_VALIDATION_REQUIRED")
    readiness = classify.classification_readiness(task, prep, rows, classes)
    classify.require_exploratory_opt_in(readiness, args.exploratory)
    imbalance = classify.class_imbalance_plan(splits["train"], classes, args.class_weighting)
    evidence = pixel_evidence(args.pixel_audit, manifest, all_rows, verify_bytes=not args.prepare_only)
    fit_blockers = list(evidence["blockers"])
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    existing = next((item for item in registry["models"] if item["model_id"] == args.model_id), None)
    initial = None; source = {"method": args.initialization, "downloads": False}
    if existing:
        for key in ("checkpoint_path", "evaluation_report_path", "model_card_path"):
            name = existing.get("artifact_bundle", {}).get(key)
            if name and (ROOT / name).is_file(): originals[str((ROOT / name).resolve())] = sha256_file(ROOT / name)
    if args.initialization == "registered":
        if existing is None: raise ValueError("REGISTERED_SOURCE_MODEL_REQUIRED_OR_EXPLICIT_RANDOM_INITIALISATION")
        bundle = existing.get("artifact_bundle", {}); name = bundle.get("checkpoint_path")
        if not name or not bundle.get("checkpoint_sha256"): raise ValueError("REGISTERED_SOURCE_HASH_REQUIRED")
        checkpoint = (ROOT / name).resolve()
        if sha256_file(checkpoint) != bundle["checkpoint_sha256"]: raise ValueError("REGISTERED_SOURCE_CHECKPOINT_CHANGED")
        source.update({"path": str(checkpoint), "sha256": bundle["checkpoint_sha256"], "notice": "Existing research source; independent performance and derivative publication rights remain separate gates."})
        source["rights"] = source_weight_rights(args.model_id, bundle["checkpoint_sha256"])
        if not source["rights"]["allowed"]: fit_blockers.extend(source["rights"]["blockers"])
        rights_path = ROOT / "rights_registry/resources.json"
        if rights_path.is_file(): originals[str(rights_path)] = sha256_file(rights_path)
        if fit_blockers and not args.prepare_only: raise PermissionError(";".join(sorted(set(fit_blockers))))
        if not args.prepare_only:
            initial = torch.load(checkpoint, map_location="cpu", weights_only=True)
            if (initial.get("kind") != "image_classifier" or initial.get("classes") != classes
                    or initial.get("task_id") != args.task_id or initial.get("dataset_version") != prep["dataset_version"]
                    or initial.get("image_size") != args.image_size):
                raise ValueError("REGISTERED_SOURCE_TASK_VERSION_CLASSES_OR_SIZE_MISMATCH")
    if fit_blockers and not args.prepare_only: raise PermissionError(";".join(sorted(set(fit_blockers))))
    archs = args.archs.split(",") if args.archs else [initial["arch"] if initial else "resnet18"]
    if len(set(archs)) != len(archs) or any(arch not in classify.ARCHITECTURES for arch in archs): raise ValueError("SUPPORTED_UNIQUE_ARCHITECTURES_REQUIRED")
    if initial and archs != [initial["arch"]]: raise ValueError("REGISTERED_INITIALISATION_REQUIRES_SOURCE_ARCHITECTURE")
    if args.initialization == "imagenet":
        source["imagenet_weights"] = [cached_imagenet_weights(arch) for arch in archs]
    source["protocol"] = {"path": str(args.protocol), "sha256": protocol_sha, "final_test": args.final_test} if protocol else None
    source["training_protocol"] = v9_protocol.bind(args.training_protocol, model_id=args.model_id, task_id=args.task_id, candidates=archs,
        training=not args.prepare_only, input_size=args.image_size) if args.training_protocol else None
    config = {key: value for key, value in vars(args).items() if key != "resume"}
    # Everything that defines this run; a resume must present the identical identity (ml_training/training_resume.py).
    identity = {"config": json.loads(json.dumps(config, default=str)), "protocol_sha256": protocol_sha,
                "split_manifest_sha256": sha256_file(manifest), "trainer_sha256": sha256_file(Path(__file__)),
                "shared_helpers_sha256": sha256_file(Path(classify.__file__)), "classes": classes}
    resuming = args.resume and args.output.exists()
    if resuming:
        run = DevelopmentRun.reopen(args.model_id, args.task_id, config, args.output)
        if sha256_file(run.child("split-manifest.csv")) != identity["split_manifest_sha256"]:
            raise ValueError("RESUME_SPLIT_MANIFEST_CHANGED")
        # The snapshot was written when the run began; a resumed run reports the same one (fixed 11 December 2026).
        snapshot = json.loads(run.child("source-snapshot.json").read_text(encoding="utf-8"))
    else:
        run = DevelopmentRun(args.model_id, args.task_id, config, args.output)
        run.copy_file("split-manifest.csv", manifest)
        snapshot = {"originals": originals, "rights": rights, "initialization": source, "pixel_evidence": evidence, "curation": curation,
            "code_sha256": sha256_file(Path(__file__)), "shared_helpers_sha256": sha256_file(Path(classify.__file__)),
            "dataset_id": dataset["id"], "dataset_version": prep["dataset_version"], "classes": classes,
            "split_counts_used": {key: len(value) for key, value in splits.items()}, "protected_test_rows": sum(row["split"] == "test" for row in all_rows),
            "validation_readiness": readiness, "class_imbalance": imbalance, "fit_blockers": sorted(set(fit_blockers))}
        run.write_json("source-snapshot.json", snapshot)
    if args.prepare_only:
        run.write_json("preparation.json", {"status": "PREPARED_NOT_TRAINED", "fit_blockers": sorted(set(fit_blockers)),
            "model_constructed": False, "source_images_opened": 0, "test_images_fitted_or_predicted": 0, "registry_promoted": False})
        return 0
    torch.set_num_threads(args.threads); set_seed(args.seed)
    if args.device == "cuda" and (not torch.cuda.is_available() or torch.cuda.device_count() == 0): raise RuntimeError("EXPLICIT_CUDA_DEVICE_UNAVAILABLE")
    dev = torch.device(args.device)
    train_tf, val_tf = classify.transforms_for(args.image_size, args.intensity_normalization)
    loaders = {split: DataLoader(classify.ImageSet(members, classes, train_tf if split == "train" else val_tf),
        batch_size=args.batch_size, shuffle=split == "train", num_workers=args.workers, worker_init_fn=seed_worker,
        generator=torch.Generator().manual_seed(args.seed), drop_last=False) for split, members in splits.items()}
    weights = classify.class_weight_tensor(imbalance, classes, dev)
    resume_path = run.child(RESUME_FILE)
    state = load_resume(resume_path, identity) if resuming else None
    if resuming and state is None:
        raise ValueError("RESUME_STATE_MISSING: the run directory has no resume.pt")
    candidates = dict(state["completed"]) if state else {}
    current = state.get("current") if state else None
    if state:
        restore_rng(state["rng"])
        run.log(event="resumed", completed_architectures=sorted(candidates), resumed_architecture=current["arch"] if current else None,
                resumed_after_epoch=current["epoch"] if current else None, resume_saved_at=state.get("saved_at"),
                note="optimiser and schedule continue; the data order differs from an uninterrupted run")
    for arch in archs:
        if arch in candidates:
            continue  # finished before the interruption; its best state and history are restored, not retrained
        def checkpoint(epoch_state, done=candidates):
            save_resume(resume_path, identity, {"completed": done, "current": epoch_state, "rng": rng_state()})
        candidates[arch] = train(arch, loaders, len(classes), args, dev, run, weights, initial["state_dict"] if initial else None,
                                 resume=current if current and current["arch"] == arch else None, checkpoint=checkpoint)
        save_resume(resume_path, identity, {"completed": candidates, "current": None, "rng": rng_state()})
    selected = max(candidates, key=lambda arch: candidates[arch]["val_macro_f1"])
    model = classify.build(selected, len(classes), pretrained=False).to(dev); model.load_state_dict(candidates[selected]["state"])
    logits, targets = classify.logits_for(model, loaders["val"], dev)
    temperature = classify.fit_temperature(logits, targets)
    if not math.isfinite(temperature) or temperature <= 0: raise ValueError("POSITIVE_FINITE_TEMPERATURE_REQUIRED")
    metrics = validation_metrics(logits, targets, temperature, classes)
    checkpoint, digest = run.save_checkpoint({"kind": "image_classifier", "arch": selected, "classes": classes,
        "state_dict": candidates[selected]["state"], "task_id": args.task_id, "dataset_version": prep["dataset_version"],
        "image_size": args.image_size, "intensity_normalization": args.intensity_normalization, "normalization": {"mean": classify.MEAN, "std": classify.STD}, "temperature": temperature,
        "development_only": True, "evaluation_device": dev.type})
    held_out = {"status": "NOT_EVALUATED"}
    if args.final_test:
        # Protected test rows are decoded only now, after validation-only selection and calibration, exactly once. The
        # marker makes an interruption from here on unresumable without the owner's decision.
        mark_test_started(run.directory, {"selected_architecture": selected, "protocol_sha256": protocol_sha})
        test_rows = [row for row in all_rows if row["split"] == "test"]
        if not test_rows or any(row.get("label") not in classes for row in test_rows):
            raise ValueError("LABELLED_TEST_ROWS_WITHIN_DEVELOPMENT_CLASSES_REQUIRED")
        test_loader = DataLoader(classify.ImageSet(test_rows, classes, val_tf), batch_size=args.batch_size, shuffle=False, num_workers=args.workers)
        test_logits, test_targets = classify.logits_for(model, test_loader, dev)
        held_out = validation_metrics(test_logits, test_targets, temperature, classes)
        groups = np.array([str(row["group_id"]) for row in test_rows])
        prediction = classify.softmax(test_logits, temperature).argmax(1)
        held_out["confidence_intervals_95"] = {
            "accuracy": bootstrap_ci(lambda index: float(np.mean(prediction[index] == test_targets[index])), len(test_rows), groups, unit="recorded group (patient)"),
            "macro_f1": bootstrap_ci(lambda index: classify.macro_f1(test_targets[index], prediction[index], len(classes)), len(test_rows), groups, unit="recorded group (patient)")}
        held_out.update(status="EVALUATED_ONCE", n_images=len(test_rows), n_groups=int(len(set(groups))),
                        scope="FINAL_HELD_OUT_TEST_EVALUATED_ONCE_UNDER_DECLARED_PROTOCOL")
        test_probability = classify.softmax(test_logits, temperature)
        with run.child("predictions-test.csv").open("x", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle); writer.writerow(["entry", "group_id", "y_true", "y_pred", *["p_" + name for name in classes]])
            for row, truth, probs in zip(test_rows, test_targets, test_probability):
                writer.writerow([row["entry"], row["group_id"], classes[truth], classes[probs.argmax()], *map(float, probs)])
        if sha256_file(args.protocol) != protocol_sha: raise ValueError("PROTOCOL_CHANGED_DURING_RUN")
    calibration = run.write_json("calibration.json", {"method": "temperature_scaling", "temperature": temperature,
        "fitted_on": "reused development validation", "independent_calibration_assessment": False})
    report = run.write_json("report.json", {"model_id": args.model_id, "run_id": run.run_id, **snapshot, "validation": metrics,
        "selection": {"criterion": "reused validation macro F1", "selected": selected,
            "candidates": {arch: {key: value for key, value in candidate.items() if key != "state"} for arch, candidate in candidates.items()}},
        "checkpoint_sha256": digest, "held_out_test": held_out, "model_registry_mutation": False,
        "clinical_validation": False, "target_98_percent_qualified": False,
        "notice": "Development validation reused for architecture/epoch selection and temperature fitting. " + ("The test split was scored once, after selection, under the declared protocol; it is an internal held-out result, not clinical validation." if args.final_test else "No independent final performance claim.")})
    preprocessing = run.write_json("preprocessing.json", {"color": "RGB", "intensity_normalization": args.intensity_normalization, "image_size": args.image_size, "resize": int(args.image_size * 1.14),
        "crop": "center", "normalization": {"mean": classify.MEAN, "std": classify.STD}})
    labels = run.write_json("labels.json", {"classes": classes, "source": "existing manifest development labels; independent adjudication not established", "target": task.get("target")})
    thresholds = run.write_json("thresholds.json", {"rule": "argmax of temperature-scaled softmax", "abstention": "NOT_FITTED"})
    card = run.write_text("model-card.md", f"# Development candidate: {args.display_name}\n\n"
        f"Model `{args.model_id}`; task `{args.task_id}`. Validation accuracy {metrics['accuracy']:.6f}; macro F1 {metrics['macro_f1']:.6f}.\n\n"
        "Validation was reused for selection and calibration. "
        + (f"The protected test split ({held_out['n_images']} images, {held_out['n_groups']} groups) was scored once under the declared protocol: "
           f"accuracy {held_out['accuracy']:.6f}, macro F1 {held_out['macro_f1']:.6f}. " if args.final_test else "Test images were never decoded or predicted. ")
        + "No independent clinical qualification, publication approval or registry promotion.\n")
    probability = classify.softmax(logits, temperature)
    with run.child("predictions-validation.csv").open("x", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle); writer.writerow(["entry", "group_id", "y_true", "y_pred", *["p_" + name for name in classes]])
        for row, truth, probs in zip(splits["val"], targets, probability): writer.writerow([row["entry"], row["group_id"], classes[truth], classes[probs.argmax()], *map(float, probs)])
    if any(sha256_file(Path(path)) != expected for path, expected in originals.items()): raise ValueError("ORIGINAL_SOURCE_OR_REGISTRY_CHANGED")
    pixel_evidence(args.pixel_audit, manifest, all_rows, verify_bytes=True)
    run.candidate({"weights": checkpoint, "preprocessing": preprocessing, "labels": labels, "thresholds": thresholds,
        "calibration": calibration, "evaluation": report, "split_manifest": run.child("split-manifest.csv"), "model_card": card})
    run.log(event="development_complete", registry_promoted=False, test_images_fitted_or_predicted=held_out.get("n_images", 0))
    return 0


if __name__ == "__main__":
    from ml_training.process_exit import run
    run(main)  # an unhandled error ends the process at once (the 2026-11-20 malaria run failed and then hung)
