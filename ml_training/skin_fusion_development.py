"""PAD-UFES-20 V9 image + clinical fusion fine-tuning on the GPU (protocol pad-ufes-multimodal-v9).

Two candidates, both fine-tuned end to end from ImageNet weights:
  convnext_tiny_cross_attn_tabular  ConvNeXt-Tiny; the clinical embedding attends over the image feature map
  efficientnet_b3_gated_fusion      EfficientNet-B3; the clinical embedding gates the pooled image features

Clinical input is the serving contract only (age, gender, region) through app.services.skin_metadata, whose encoder is
fitted on training rows and carries explicit missing and unseen indicators. Class-weighted focal loss (inverse training
frequency), selection on validation macro-F1, temperature fitted on validation. Test rows are dropped before any image
is opened; the run writes no registry entry and promotes nothing. A V9 protocol in state RUNS_APPROVED is required to
train (--prepare-only checks the setup without it). Rerun with --resume to continue from resume.pt after an interruption.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models

from ml_training import classify, skin_fusion, v9_protocol
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, environment, sha256_file
from ml_training.refit_classification_head import describe_predictions
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0, str(ROOT / "backend"))
from app.services import skin_metadata  # noqa: E402

DATASET_ID = "pad-ufes-20"
SOURCE_TASK_ID = "pad-ufes-20-clinical-classification"
PROTOCOL_MODEL_ID = "skin_padufes_image_tabular_classifier"
PROTOCOL_TASK_ID = "pad-clinical-image"
CANDIDATES = {"convnext_tiny": ("convnext_tiny_cross_attn_tabular", "cross_attn"),
              "efficientnet_b3": ("efficientnet_b3_gated_fusion", "gated")}
CLASSES = sorted(skin_fusion.CLASS_NAMES.values())


def development_rows(rows: list[dict]) -> list[dict]:
    """Train and validation rows only; nothing downstream ever sees a test row."""
    return [row for row in rows if row["split"] in ("train", "val")]


def permitted(row: dict) -> dict:
    return {field: row["features"].get(field) for field in skin_metadata.FIELDS}


def backbone(arch: str, pretrained: bool) -> tuple[nn.Module, int, nn.Module]:
    if arch == "convnext_tiny":
        model = models.convnext_tiny(weights=models.ConvNeXt_Tiny_Weights.IMAGENET1K_V1 if pretrained else None)
        return model.features, 768, model.classifier[0]
    if arch == "efficientnet_b3":
        model = models.efficientnet_b3(weights=models.EfficientNet_B3_Weights.IMAGENET1K_V1 if pretrained else None)
        return model.features, 1536, nn.Identity()
    raise ValueError("UNSUPPORTED_ARCH:" + arch)


class FusionClassifier(nn.Module):
    def __init__(self, arch: str, tabular_dim: int, classes: int, *, fusion: str, pretrained: bool, width: int = 256):
        super().__init__()
        self.features, channels, self.pool_norm = backbone(arch, pretrained)
        self.fusion = fusion
        self.tabular = nn.Sequential(nn.Linear(tabular_dim, 64), nn.GELU(), nn.Dropout(0.1), nn.Linear(64, width))
        if fusion == "cross_attn":
            self.project = nn.Linear(channels, width)
            self.attention = nn.MultiheadAttention(width, 4, batch_first=True)
            head_in = channels + 2 * width
        elif fusion == "gated":
            self.gate = nn.Linear(width, channels)
            head_in = channels + width
        else:
            raise ValueError("UNSUPPORTED_FUSION:" + fusion)
        self.head = nn.Sequential(nn.Dropout(0.2), nn.Linear(head_in, classes))

    def forward(self, image: torch.Tensor, clinical: torch.Tensor) -> torch.Tensor:
        maps = self.features(image)
        pooled = maps.mean((2, 3))
        if isinstance(self.pool_norm, nn.Identity):
            pooled = self.pool_norm(pooled)
        else:
            pooled = self.pool_norm(pooled[:, :, None, None]).flatten(1)
        embedded = self.tabular(clinical)
        if self.fusion == "cross_attn":
            tokens = self.project(maps.flatten(2).transpose(1, 2))
            attended, _ = self.attention(embedded[:, None], tokens, tokens, need_weights=False)
            joined = torch.cat([pooled, attended[:, 0], embedded], 1)
        else:
            joined = torch.cat([pooled * torch.sigmoid(self.gate(embedded)), embedded], 1)
        return self.head(joined)


def focal_loss(logits: torch.Tensor, targets: torch.Tensor, weights: torch.Tensor, gamma: float = 2.0) -> torch.Tensor:
    log_probabilities = torch.log_softmax(logits.float(), 1)
    log_true = log_probabilities.gather(1, targets[:, None])[:, 0]
    factor = (1 - log_true.exp()).clamp_min(0) ** gamma
    return -(weights[targets] * factor * log_true).sum() / weights[targets].sum()


def class_weights(labels: np.ndarray, classes: int) -> np.ndarray:
    counts = np.bincount(labels, minlength=classes).astype(float)
    if (counts == 0).any():
        raise ValueError("EVERY_CLASS_REQUIRES_TRAINING_SUPPORT")
    weights = counts.sum() / (classes * counts)
    return weights / weights.mean()


class Rows(Dataset):
    def __init__(self, rows, clinical, labels, transform):
        self.rows, self.clinical, self.labels, self.transform = rows, clinical, labels, transform

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        with Image.open(self.rows[index]["image_path"]) as image:
            tensor = self.transform(image.convert("RGB"))
        return tensor, torch.from_numpy(self.clinical[index]), int(self.labels[index])


def evaluate(model, loader, device, amp):
    model.eval()
    logits, truth = [], []
    with torch.inference_mode():
        for images, clinical, labels in loader:
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                output = model(images.to(device, non_blocking=True), clinical.to(device, non_blocking=True))
            logits.append(output.float().cpu().numpy())
            truth.append(labels.numpy())
    return np.concatenate(logits), np.concatenate(truth)


def atomic_save(payload, path: Path) -> None:
    temporary = path.with_suffix(".tmp")
    torch.save(payload, temporary)
    os.replace(temporary, path)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--development-only", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arch", choices=tuple(CANDIDATES), required=True)
    parser.add_argument("--training-protocol", type=Path, required=True)
    parser.add_argument("--image-size", type=int, default=288)
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--lr", type=float, default=1e-4, help="backbone learning rate; fusion and head use 10x")
    parser.add_argument("--weight-decay", type=float, default=0.05)
    parser.add_argument("--gamma", type=float, default=2.0)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--amp", action="store_true")
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--no-pretrained", action="store_true", help="tests only: random initialisation")
    args = parser.parse_args(argv)
    if (args.epochs < 1 or args.batch_size < 2 or not 0 <= args.workers <= 4 or not math.isfinite(args.lr) or args.lr <= 0
            or args.image_size < 32 or args.bootstrap < 100):
        raise ValueError("VALID_FUSION_CONFIGURATION_REQUIRED")
    manifest = ROOT / "_derived/datasets/pad-clinical-image/samples.csv"
    protocol = v9_protocol.bind(args.training_protocol, model_id=PROTOCOL_MODEL_ID, task_id=PROTOCOL_TASK_ID,
                                candidates=[CANDIDATES[args.arch][0]], training=not args.prepare_only,
                                input_size=args.image_size)
    protocol_data = json.loads(Path(args.training_protocol).read_text(encoding="utf-8"))
    if protocol_data["data"]["manifest_sha256"] != sha256_file(manifest):
        raise ValueError("PROTOCOL_MANIFEST_MISMATCH")
    rights = enforce_training_license({"dataset_id": DATASET_ID})
    require_training_authorization(dataset_id=DATASET_ID)
    tasks = json.loads((ROOT / "dataset_registry/tasks.json").read_text(encoding="utf-8"))["datasets"]
    task = next(t for d in tasks if d["id"] == DATASET_ID for t in d["tasks"] if t["task_id"] == SOURCE_TASK_ID)
    source_sha = sha256_file(skin_fusion.SOURCE)
    if not task["training_eligible"] or task["preparation"]["dataset_version"] != source_sha:
        raise PermissionError("CANONICAL_TASK_OR_SOURCE_VERSION_NOT_ELIGIBLE")
    grouping_path = Path(task["preparation"]["copy_group_map_path"])
    if sha256_file(grouping_path) != task["preparation"]["copy_group_map_sha256"]:
        raise ValueError("COPY_LINKED_GROUP_MAP_CHANGED")
    copy_grouping = json.loads(grouping_path.read_text(encoding="utf-8"))
    rows = development_rows(skin_fusion.load_rows())
    train = [row for row in rows if row["split"] == "train"]
    val = [row for row in rows if row["split"] == "val"]
    if {row["label"] for row in train} != set(skin_fusion.CLASS_NAMES):
        raise ValueError("EVERY_CLASS_REQUIRES_TRAINING_SUPPORT")
    identity = {"code_sha256": sha256_file(Path(__file__)), "metadata_code_sha256": sha256_file(Path(skin_metadata.__file__)),
                "source_sha256": source_sha, "manifest_sha256": sha256_file(manifest), "protocol": protocol,
                **{key: value for key, value in vars(args).items() if key not in ("output", "resume", "prepare_only", "workers")}}
    identity = {key: str(value) if isinstance(value, Path) else value for key, value in identity.items()}
    args.output.mkdir(parents=True, exist_ok=True)
    summary = {"partitions": {"train": len(train), "val": len(val)}, "test_rows_dropped_before_any_image_read": True,
               "train_class_counts": dict(Counter(row["label"] for row in train))}
    if args.prepare_only:
        (args.output / "preparation.json").write_text(json.dumps({"status": "PREPARED_NOT_TRAINED", **summary,
            "protocol": protocol, "rights": rights, "images_opened": 0, "models_constructed": 0}, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "PREPARED_NOT_TRAINED", **summary["partitions"]}))
        return 0
    if (args.output / "candidate.pt").exists():
        raise ValueError("RUN_ALREADY_FINISHED")
    for row in rows:
        if sha256_file(Path(row["image_path"])) != row["image_sha256"]:
            raise ValueError("SOURCE_IMAGE_CHANGED")
    schema = skin_metadata.fit_encoder([permitted(row) for row in train])
    encode = lambda part: np.stack([skin_metadata.encode(permitted(row), schema) for row in part]).astype(np.float32)
    label_of = lambda part: np.array([CLASSES.index(skin_fusion.CLASS_NAMES[row["label"]]) for row in part], dtype=np.int64)
    train_y, val_y = label_of(train), label_of(val)
    weights = class_weights(train_y, len(CLASSES))
    torch.manual_seed(args.seed); np.random.seed(args.seed)
    device = torch.device(args.device)
    amp = bool(args.amp and device.type == "cuda")
    train_tf, eval_tf = classify.transforms_for(args.image_size)
    generator = torch.Generator().manual_seed(args.seed)
    train_loader = DataLoader(Rows(train, encode(train), train_y, train_tf), batch_size=args.batch_size, shuffle=True,
                              num_workers=args.workers, drop_last=True, generator=generator, persistent_workers=args.workers > 0)
    val_loader = DataLoader(Rows(val, encode(val), val_y, eval_tf), batch_size=args.batch_size, num_workers=args.workers)
    fusion = CANDIDATES[args.arch][1]
    model = FusionClassifier(args.arch, schema["dimension"], len(CLASSES), fusion=fusion,
                             pretrained=not args.no_pretrained).to(device)
    backbone_parameters = list(model.features.parameters())
    backbone_ids = {id(p) for p in backbone_parameters}
    optimizer = torch.optim.AdamW([{"params": backbone_parameters, "lr": args.lr},
                                   {"params": [p for p in model.parameters() if id(p) not in backbone_ids], "lr": args.lr * 10}],
                                  weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=[args.lr, args.lr * 10], epochs=args.epochs,
                                                    steps_per_epoch=len(train_loader), pct_start=0.1)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    weight_tensor = torch.tensor(weights, dtype=torch.float32, device=device)
    history, best = [], {"macro_f1": -1.0, "epoch": None, "state": None}
    start = 0
    resume_path = args.output / "resume.pt"
    if args.resume and resume_path.exists():
        state = torch.load(resume_path, map_location="cpu", weights_only=True)
        if state["identity"] != identity:
            raise ValueError("RESUME_IDENTITY_MISMATCH")
        model.load_state_dict(state["model"]); optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"]); scaler.load_state_dict(state["scaler"])
        history, best, start = state["history"], state["best"], state["epoch"]
        torch.set_rng_state(state["rng"])
    elif resume_path.exists():
        raise ValueError("EXISTING_RUN_REQUIRES_RESUME")
    started = time.monotonic()
    for epoch in range(start, args.epochs):
        model.train()
        loss_sum, seen = 0.0, 0
        for images, clinical, labels in train_loader:
            images, clinical, labels = images.to(device, non_blocking=True), clinical.to(device, non_blocking=True), labels.to(device)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                output = model(images, clinical)
            loss = focal_loss(output, labels, weight_tensor, args.gamma)
            if not torch.isfinite(loss):
                raise ValueError("FINITE_LOSS_REQUIRED")
            scaler.scale(loss).backward(); scaler.unscale_(optimizer)
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(optimizer); scaler.update(); scheduler.step()
            loss_sum += float(loss) * len(labels); seen += len(labels)
        logits, truth = evaluate(model, val_loader, device, amp)
        prediction = logits.argmax(1)
        entry = {"epoch": epoch + 1, "train_loss": loss_sum / seen,
                 "val_accuracy": float((prediction == truth).mean()),
                 "val_balanced_accuracy": classify.balanced_accuracy(truth, prediction, len(CLASSES)),
                 "val_macro_f1": classify.macro_f1(truth, prediction, len(CLASSES))}
        history.append(entry)
        if entry["val_macro_f1"] > best["macro_f1"]:
            best = {"macro_f1": entry["val_macro_f1"], "epoch": epoch + 1,
                    "state": {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}}
        print(json.dumps(entry), flush=True)
        atomic_save({"identity": identity, "epoch": epoch + 1, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                     "scheduler": scheduler.state_dict(), "scaler": scaler.state_dict(), "history": history, "best": best,
                     "rng": torch.get_rng_state()}, resume_path)
    model.load_state_dict(best["state"])
    logits, truth = evaluate(model, val_loader, device, amp)
    temperature = float(classify.fit_temperature(logits, truth))
    groups = np.array([copy_grouping[row["patient_id"]] for row in val])
    validation, prediction, probabilities = describe_predictions(truth, logits, CLASSES, groups, temperature, args.bootstrap)
    candidate = {"kind": "skin_image_tabular_fusion", "arch": args.arch, "fusion": fusion, "classes": CLASSES,
                 "state_dict": best["state"], "temperature": temperature, "image_size": args.image_size,
                 "normalization": {"mean": list(classify.MEAN), "std": list(classify.STD)},
                 "clinical_metadata_encoder": schema, "dataset_version": source_sha, "task_id": SOURCE_TASK_ID,
                 "development_only": True, "evaluation_device": device.type}
    path = args.output / "candidate.pt"
    with path.open("xb") as handle:
        torch.save(candidate, handle)
    report = {"status": "DEVELOPMENT_COMPLETE_TEST_NOT_EVALUATED", "candidate": CANDIDATES[args.arch][0], "protocol": protocol,
              "selection": {"criterion": "validation macro-F1", "best_epoch": best["epoch"]}, "history": history,
              "validation": validation, "temperature": temperature, "class_weights": dict(zip(CLASSES, map(float, weights))),
              "candidate_sha256": sha256_file(path), "rights": rights, **summary, "identity": identity,
              "environment": {**environment(), "execution_device": device.type}, "seconds": time.monotonic() - started,
              "test_images_opened": 0, "model_registry_mutation": False, "promotion": False, "clinical_validation": False,
              "limitations": ["Selection and temperature reuse the validation split; not an independent estimate.",
                              "Clinical input limited to age, gender and region (the serving contract)."]}
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (args.output / "predictions_validation.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["entry", "group_id", "y_true", "y_pred"] + ["p_" + name for name in CLASSES])
        writer.writerows([Path(row["image_path"]).name, copy_grouping[row["patient_id"]], CLASSES[y], CLASSES[p], *prob.tolist()]
                         for row, y, p, prob in zip(val, truth, prediction, probabilities))
    print(json.dumps({"status": report["status"], "best_epoch": best["epoch"],
                      "macro_f1": validation["metrics"]["macro_f1"], "accuracy": validation["metrics"]["accuracy"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
