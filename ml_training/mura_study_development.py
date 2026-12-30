"""MURA V9 study-level abnormality model with multi-view attention pooling (protocol mura-study-convnext-v9).

Each study (one patient, one body part, one or more radiographs) is one sample. A shared ImageNet backbone embeds each
view; gated attention pooling (Ilse et al. 2018) combines the views; the study embedding is joined with a body-part
embedding and scored by one abnormality logit. Candidates:
  convnext_small  -> convnext_small_mil_study_pool
  densenet169     -> densenet169_study_pool

Loss: binary cross-entropy with the training-set positive weight. Selection on validation study AUROC; a temperature is
fitted on validation; the reported operating point is probability 0.5 after temperature. Test rows are dropped before
any image is read. Requires a V9 protocol in state RUNS_APPROVED to train (--prepare-only checks the setup without it);
--resume continues from resume.pt. Writes no registry entry and promotes nothing.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import os
import random
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset
from torchvision import models, transforms

from ml_training import classify, v9_protocol
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, environment, sha256_file
from ml_training.refit_classification_head import describe_predictions
from ml_training.volumetric_manifest import enforce_training_license

DATASET_ID = "mura-v1.1"
TASK_ID = "mura-study-abnormality"
MODEL_ID = "mura_study_baseline"
MANIFEST = ROOT / "_derived/datasets/mura-study-abnormality/samples.csv"
CANDIDATES = {"convnext_small": "convnext_small_mil_study_pool", "densenet169": "densenet169_study_pool"}
CLASSES = ["abnormal", "normal"]


def load_studies(path: Path = MANIFEST) -> dict[str, list[dict]]:
    """Train and validation studies only; test rows are discarded while reading the manifest."""
    studies: dict[str, list[dict]] = defaultdict(list)
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            if row["split"] in ("train", "val"):
                studies[row["study_id"]].append(row)
    for study, rows in studies.items():
        if len({r["label"] for r in rows}) != 1 or len({r["split"] for r in rows}) != 1 or len({r["body_part"] for r in rows}) != 1:
            raise ValueError("INCONSISTENT_STUDY:" + study)
        if rows[0]["label"] not in CLASSES:
            raise ValueError("UNKNOWN_LABEL:" + rows[0]["label"])
    patients = defaultdict(set)
    for rows in studies.values():
        patients[rows[0]["group_id"]].add(rows[0]["split"])
    if any(len(splits) > 1 for splits in patients.values()):
        raise ValueError("PATIENT_CROSSES_TRAIN_AND_VALIDATION")
    return dict(studies)


def backbone(arch: str, pretrained: bool) -> tuple[nn.Module, int]:
    if arch == "convnext_small":
        model = models.convnext_small(weights=models.ConvNeXt_Small_Weights.IMAGENET1K_V1 if pretrained else None)
        model.classifier[2] = nn.Identity()
        return model, 768
    if arch == "densenet169":
        model = models.densenet169(weights=models.DenseNet169_Weights.IMAGENET1K_V1 if pretrained else None)
        model.classifier = nn.Identity()
        return model, 1664
    raise ValueError("UNSUPPORTED_ARCH:" + arch)


class StudyModel(nn.Module):
    def __init__(self, arch: str, body_parts: int, *, pretrained: bool, hidden: int = 256):
        super().__init__()
        self.encoder, width = backbone(arch, pretrained)
        self.attention_v = nn.Linear(width, hidden)
        self.attention_u = nn.Linear(width, hidden)
        self.attention_w = nn.Linear(hidden, 1)
        self.body = nn.Embedding(body_parts, 32)
        self.head = nn.Sequential(nn.Dropout(0.2), nn.Linear(width + 32, 1))

    def forward(self, images: torch.Tensor, mask: torch.Tensor, body: torch.Tensor) -> torch.Tensor:
        batch, views = mask.shape
        features = self.encoder(images.flatten(0, 1)).float().view(batch, views, -1)
        scores = self.attention_w(torch.tanh(self.attention_v(features)) * torch.sigmoid(self.attention_u(features)))[..., 0]
        scores = scores.masked_fill(~mask, float("-inf"))
        weights = torch.softmax(scores, 1)
        pooled = (weights[..., None] * features).sum(1)
        return self.head(torch.cat([pooled, self.body(body)], 1))[:, 0]


def image_transforms(size: int):
    normalise = [transforms.ToTensor(), transforms.Normalize(classify.MEAN, classify.STD)]
    train = transforms.Compose([transforms.Grayscale(3), transforms.RandomResizedCrop(size, scale=(0.75, 1.0), ratio=(0.8, 1.25)),
                                transforms.RandomHorizontalFlip(), transforms.RandomRotation(10),
                                transforms.ColorJitter(brightness=0.1, contrast=0.1), *normalise])
    evaluate = transforms.Compose([transforms.Grayscale(3), transforms.Resize(size), transforms.CenterCrop(size), *normalise])
    return train, evaluate


class Studies(Dataset):
    def __init__(self, items, body_index, transform, max_views, train, seed):
        self.items, self.body_index, self.transform, self.max_views, self.train = items, body_index, transform, max_views, train
        self.random = random.Random(seed)

    def __len__(self):
        return len(self.items)

    def __getitem__(self, index):
        rows = sorted(self.items[index], key=lambda r: r["path"])
        if len(rows) > self.max_views:
            rows = self.random.sample(rows, self.max_views) if self.train else rows[:self.max_views]
        images = []
        for row in rows:
            with Image.open(row["path"]) as image:
                images.append(self.transform(image.convert("L")))
        return torch.stack(images), self.body_index[rows[0]["body_part"]], float(rows[0]["label"] == "abnormal")


def collate(batch):
    views = max(item[0].shape[0] for item in batch)
    size = batch[0][0].shape[1:]
    images = torch.zeros(len(batch), views, *size)
    mask = torch.zeros(len(batch), views, dtype=torch.bool)
    for index, (stack, _, _) in enumerate(batch):
        images[index, :len(stack)] = stack
        mask[index, :len(stack)] = True
    return images, mask, torch.tensor([b[1] for b in batch]), torch.tensor([b[2] for b in batch])


def auroc(truth: np.ndarray, score: np.ndarray) -> float:
    order = np.argsort(score, kind="mergesort")
    ranks = np.empty(len(score)); ranks[order] = np.arange(1, len(score) + 1)
    for value in np.unique(score):
        tied = score == value
        ranks[tied] = ranks[tied].mean()
    positives = truth == 1
    count = positives.sum()
    if count == 0 or count == len(truth):
        return float("nan")
    return float((ranks[positives].sum() - count * (count + 1) / 2) / (count * (len(truth) - count)))


def evaluate(model, loader, device, amp):
    model.eval()
    logits, truth = [], []
    with torch.inference_mode():
        for images, mask, body, labels in loader:
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                output = model(images.to(device, non_blocking=True), mask.to(device), body.to(device))
            logits.append(output.float().cpu().numpy()); truth.append(labels.numpy())
    return np.concatenate(logits), np.concatenate(truth)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--development-only", action="store_true", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--arch", choices=tuple(CANDIDATES), required=True)
    parser.add_argument("--training-protocol", type=Path, required=True)
    parser.add_argument("--image-size", type=int, default=384)
    parser.add_argument("--max-views", type=int, default=3)
    parser.add_argument("--epochs", type=int, default=12)
    parser.add_argument("--batch-size", type=int, default=4, help="studies per batch")
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--weight-decay", type=float, default=0.05)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--seed", type=int, default=20261211)
    parser.add_argument("--device", choices=("cuda", "cpu"), default="cuda")
    parser.add_argument("--amp", action="store_true")
    parser.add_argument("--bootstrap", type=int, default=1000)
    parser.add_argument("--resume", action="store_true")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--no-pretrained", action="store_true", help="tests only")
    parser.add_argument("--manifest", type=Path, default=MANIFEST, help="tests only; a protocol run must use the canonical manifest")
    args = parser.parse_args(argv)
    if (args.epochs < 1 or args.batch_size < 1 or not 1 <= args.max_views <= 8 or not 0 <= args.workers <= 4
            or not math.isfinite(args.lr) or args.lr <= 0 or args.bootstrap < 100):
        raise ValueError("VALID_MURA_CONFIGURATION_REQUIRED")
    protocol = v9_protocol.bind(args.training_protocol, model_id=MODEL_ID, task_id=TASK_ID, candidates=[CANDIDATES[args.arch]],
                                training=not args.prepare_only, input_size=args.image_size)
    protocol_data = json.loads(Path(args.training_protocol).read_text(encoding="utf-8"))
    manifest_sha = sha256_file(args.manifest)
    if protocol_data["data"]["manifest_sha256"] != manifest_sha:
        raise ValueError("PROTOCOL_MANIFEST_MISMATCH")
    rights = enforce_training_license({"dataset_id": DATASET_ID})
    require_training_authorization(dataset_id=DATASET_ID)
    studies = load_studies(args.manifest)
    train = [rows for rows in studies.values() if rows[0]["split"] == "train"]
    val = [rows for rows in studies.values() if rows[0]["split"] == "val"]
    body_parts = sorted({rows[0]["body_part"] for rows in studies.values()})
    body_index = {name: index for index, name in enumerate(body_parts)}
    summary = {"studies": {"train": len(train), "val": len(val)},
               "images": {"train": sum(map(len, train)), "val": sum(map(len, val))}, "body_parts": body_parts,
               "train_abnormal_fraction": float(np.mean([rows[0]["label"] == "abnormal" for rows in train])),
               "test_rows_dropped_while_reading_manifest": True}
    args.output.mkdir(parents=True, exist_ok=True)
    if args.prepare_only:
        (args.output / "preparation.json").write_text(json.dumps({"status": "PREPARED_NOT_TRAINED", **summary, "protocol": protocol,
            "rights": rights, "images_opened": 0}, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"status": "PREPARED_NOT_TRAINED", **summary["studies"]}))
        return 0
    if (args.output / "candidate.pt").exists():
        raise ValueError("RUN_ALREADY_FINISHED")
    identity = {"code_sha256": sha256_file(Path(__file__)), "manifest_sha256": manifest_sha, "protocol": protocol,
                **{k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()
                   if k not in ("output", "resume", "prepare_only", "workers")}}
    torch.manual_seed(args.seed); np.random.seed(args.seed); random.seed(args.seed)
    device = torch.device(args.device)
    amp = bool(args.amp and device.type == "cuda")
    train_tf, eval_tf = image_transforms(args.image_size)
    train_loader = DataLoader(Studies(train, body_index, train_tf, args.max_views, True, args.seed), batch_size=args.batch_size,
                              shuffle=True, drop_last=True, collate_fn=collate, num_workers=args.workers,
                              generator=torch.Generator().manual_seed(args.seed), persistent_workers=args.workers > 0)
    val_loader = DataLoader(Studies(val, body_index, eval_tf, args.max_views, False, args.seed), batch_size=args.batch_size,
                            collate_fn=collate, num_workers=args.workers)
    model = StudyModel(args.arch, len(body_parts), pretrained=not args.no_pretrained).to(device)
    encoder_ids = {id(p) for p in model.encoder.parameters()}
    optimizer = torch.optim.AdamW([{"params": list(model.encoder.parameters()), "lr": args.lr},
                                   {"params": [p for p in model.parameters() if id(p) not in encoder_ids], "lr": args.lr * 10}],
                                  weight_decay=args.weight_decay)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=[args.lr, args.lr * 10], epochs=args.epochs,
                                                    steps_per_epoch=len(train_loader), pct_start=0.1)
    scaler = torch.amp.GradScaler("cuda", enabled=amp)
    positive = summary["train_abnormal_fraction"]
    loss_fn = nn.BCEWithLogitsLoss(pos_weight=torch.tensor((1 - positive) / positive, device=device))
    history, best, start = [], {"auroc": -1.0, "epoch": None, "state": None}, 0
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
        model.train(); loss_sum, seen = 0.0, 0
        for images, mask, body, labels in train_loader:
            images, mask, body, labels = (images.to(device, non_blocking=True), mask.to(device), body.to(device), labels.to(device))
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device.type, dtype=torch.float16, enabled=amp):
                output = model(images, mask, body)
            loss = loss_fn(output.float(), labels)
            if not torch.isfinite(loss):
                raise ValueError("FINITE_LOSS_REQUIRED")
            scaler.scale(loss).backward(); scaler.unscale_(optimizer)
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            scaler.step(optimizer); scaler.update(); scheduler.step()
            loss_sum += float(loss.detach()) * len(labels); seen += len(labels)
        logits, truth = evaluate(model, val_loader, device, amp)
        entry = {"epoch": epoch + 1, "train_loss": loss_sum / seen, "val_auroc": auroc(truth, logits),
                 "val_accuracy": float(((logits > 0) == (truth == 1)).mean())}
        history.append(entry)
        if entry["val_auroc"] > best["auroc"]:
            best = {"auroc": entry["val_auroc"], "epoch": epoch + 1,
                    "state": {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}}
        print(json.dumps(entry), flush=True)
        temporary = resume_path.with_suffix(".tmp")
        torch.save({"identity": identity, "epoch": epoch + 1, "model": model.state_dict(), "optimizer": optimizer.state_dict(),
                    "scheduler": scheduler.state_dict(), "scaler": scaler.state_dict(), "history": history, "best": best,
                    "rng": torch.get_rng_state()}, temporary)
        os.replace(temporary, resume_path)
    model.load_state_dict(best["state"])
    logits, truth = evaluate(model, val_loader, device, amp)
    two_class = np.stack([logits, np.zeros_like(logits)], 1)
    labels = (truth == 0).astype(int)  # index 0 = abnormal, 1 = normal
    temperature = float(classify.fit_temperature(two_class, labels))
    groups = np.array([rows[0]["group_id"] for rows in val])
    validation, prediction, probabilities = describe_predictions(labels, two_class, CLASSES, groups, temperature, args.bootstrap)
    validation["metrics"]["study_auroc_abnormal"] = auroc(truth, logits)
    path = args.output / "candidate.pt"
    with path.open("xb") as handle:
        torch.save({"kind": "mura_study_mil", "arch": args.arch, "classes": CLASSES, "body_parts": body_parts,
                    "state_dict": best["state"], "temperature": temperature, "image_size": args.image_size,
                    "max_views": args.max_views, "normalization": {"mean": list(classify.MEAN), "std": list(classify.STD)},
                    "task_id": TASK_ID, "manifest_sha256": manifest_sha, "development_only": True}, handle)
    report = {"status": "DEVELOPMENT_COMPLETE_TEST_NOT_EVALUATED", "candidate": CANDIDATES[args.arch], "protocol": protocol,
              "selection": {"criterion": "validation study AUROC", "best_epoch": best["epoch"]}, "history": history,
              "validation": validation, "temperature": temperature, "operating_point": "probability 0.5 after temperature",
              "candidate_sha256": sha256_file(path), "rights": rights, **summary, "identity": identity,
              "environment": {**environment(), "execution_device": device.type}, "seconds": time.monotonic() - started,
              "test_images_opened": 0, "model_registry_mutation": False, "promotion": False, "clinical_validation": False,
              "limitations": ["Selection and temperature reuse the validation split; not an independent estimate.",
                              f"At most {args.max_views} views per study are pooled."]}
    (args.output / "report.json").write_text(json.dumps(report, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    with (args.output / "predictions_validation.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["study_id", "group_id", "y_true", "y_pred", "p_abnormal"])
        writer.writerows([rows[0]["study_id"], rows[0]["group_id"], CLASSES[y], CLASSES[p], float(prob[0])]
                         for rows, y, p, prob in zip(val, labels, prediction, probabilities))
    print(json.dumps({"status": report["status"], "best_epoch": best["epoch"], "auroc": validation["metrics"]["study_auroc_abnormal"],
                      "accuracy": validation["metrics"]["accuracy"], "macro_f1": validation["metrics"]["macro_f1"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
