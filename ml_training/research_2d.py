"""CPU research trainer for 2-D image classification and segmentation with grouped evaluation.

    classify  samples.csv columns: path, label, split (train/val/test), group_id
              --design holdout : train on train, select the epoch on val (macro-F1), test once
              --design twofold : fold 1 trains on train+val and tests on test; fold 2 swaps; fixed epochs, no selection
    segment   samples.csv columns: path, mask_path, split, group_id; binary foreground (mask > 0)
              holdout design: select on val mean Dice, test once

Metrics: classification - accuracy, balanced accuracy and macro-F1 over evaluable classes (present in both the fold's
training and test data), per-class sensitivity/PPV/F1/support, binary AUROC; segmentation - Dice and IoU per image.
95 % intervals resample groups (patients or videos). A class absent from training is reported NOT_EVALUABLE, never zero.
Outputs go to a new directory: execution.json, best.pt (or one checkpoint per fold), per-image predictions.
Research software: no result here is clinical validation.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import random
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import torch
from PIL import Image
from torch import nn
from torch.utils.data import DataLoader, Dataset

from ml_training.common import ROOT, load_resume, save_resume
from ml_training.training_resume import RESUME_FILE, mark_test_started, refuse_if_test_started, restore_rng, rng_state, training_run_lock

MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)
IMAGENET_RESNET18 = Path(os.environ.get("USERPROFILE", "~")).expanduser() / ".cache/torch/hub/checkpoints/resnet18-f37072fd.pth"


def set_seed(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def read_rows(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


class ImageRows(Dataset):
    def __init__(self, rows, classes, size, train, mask=False):
        self.rows, self.classes, self.size, self.train, self.mask = rows, classes, size, train, mask

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        row = self.rows[index]
        flip = self.train and random.random() < 0.5
        if self.mask:
            image = Image.open(row["path"]).convert("L").resize((self.size, self.size), Image.BILINEAR)
            target = Image.open(row["mask_path"]).convert("L").resize((self.size, self.size), Image.NEAREST)
            x = np.asarray(image, dtype=np.float32)[None] / 255.0
            y = (np.asarray(target) > 0).astype(np.int64)[None]
            if flip:
                x, y = x[..., ::-1].copy(), y[..., ::-1].copy()
            return torch.from_numpy((x - 0.5) / 0.25), torch.from_numpy(y)
        image = Image.open(row["path"]).convert("RGB").resize((self.size, self.size), Image.BILINEAR)
        x = np.asarray(image, dtype=np.float32) / 255.0
        if flip:
            x = x[:, ::-1].copy()
        x = (x - np.array(MEAN, dtype=np.float32)) / np.array(STD, dtype=np.float32)
        return torch.from_numpy(x.transpose(2, 0, 1).copy()), self.classes.index(row["label"])


def classifier(n_classes: int, pretrained: bool) -> tuple[nn.Module, str]:
    from torchvision import models

    network = models.resnet18(weights=None)
    source = "random"
    if pretrained and IMAGENET_RESNET18.is_file():
        network.load_state_dict(torch.load(IMAGENET_RESNET18, map_location="cpu", weights_only=True))
        source = f"ImageNet ResNet-18 from local cache (sha256 {sha256(IMAGENET_RESNET18)[:16]})"
    network.fc = nn.Linear(network.fc.in_features, n_classes)
    return network, source


def segmenter() -> nn.Module:
    from monai.networks.nets import UNet

    return UNet(spatial_dims=2, in_channels=1, out_channels=2, channels=(16, 32, 64, 128, 256), strides=(2, 2, 2, 2), num_res_units=2)


def class_metrics(y_true, y_pred, classes, evaluable):
    per_class, sens, f1s = {}, [], []
    for index, name in enumerate(classes):
        tp = int(np.sum((y_pred == index) & (y_true == index)))
        support = int(np.sum(y_true == index))
        predicted = int(np.sum(y_pred == index))
        if name not in evaluable:
            per_class[name] = {"status": "NOT_EVALUABLE", "test_support": support}
            continue
        recall = tp / support if support else None
        precision = tp / predicted if predicted else 0.0
        f1 = 2 * precision * recall / (precision + recall) if recall and precision else 0.0
        per_class[name] = {"support": support, "sensitivity": recall, "ppv": precision, "f1": f1}
        sens.append(recall)
        f1s.append(f1)
    mask = np.isin(y_true, [classes.index(c) for c in evaluable])
    # A sample without any image of an evaluable class (a bootstrap resample can draw none of a rare class) leaves the
    # macro metrics undefined: they are None, which group_bootstrap skips, instead of a crash on None in the mean
    # (found 2026-11-21; the full test set always contains every evaluable class, so point estimates are unchanged).
    complete = all(recall is not None for recall in sens)
    return {"accuracy_evaluable": float(np.mean(y_pred[mask] == y_true[mask])) if mask.any() else None,
            "balanced_accuracy": float(np.mean(sens)) if sens and complete else None,
            "macro_f1": float(np.mean(f1s)) if f1s and complete else None,
            "evaluable_classes": sorted(evaluable), "per_class": per_class}


def binary_auroc(y_true, scores):
    positives, negatives = scores[y_true == 1], scores[y_true == 0]
    if not len(positives) or not len(negatives):
        return None
    order = np.argsort(np.concatenate([negatives, positives]))
    ranks = np.empty(len(order))
    ranks[order] = np.arange(1, len(order) + 1)
    return float((ranks[len(negatives):].sum() - len(positives) * (len(positives) + 1) / 2) / (len(positives) * len(negatives)))


def group_bootstrap(groups, statistic, resamples=1000, seed=20261119):
    unique = sorted(set(groups))
    index = defaultdict(list)
    for position, group in enumerate(groups):
        index[group].append(position)
    rng = np.random.default_rng(seed)
    values = []
    for _ in range(resamples):
        chosen = rng.choice(len(unique), len(unique), replace=True)
        positions = np.concatenate([index[unique[c]] for c in chosen])
        value = statistic(positions)
        if value is not None:
            values.append(value)
    if len(values) < resamples * 0.5:
        return {"status": "UNSTABLE", "groups": len(unique)}
    return {"low": float(np.percentile(values, 2.5)), "high": float(np.percentile(values, 97.5)), "groups": len(unique), "resamples": resamples}


def predict(network, loader):
    network.eval()
    logits, targets = [], []
    with torch.no_grad():
        for x, y in loader:
            logits.append(network(x).float())
            targets.append(y if torch.is_tensor(y) else torch.as_tensor(y))
    return torch.cat(logits), torch.cat(targets)


class Recovery:
    """Epoch and fold recovery for this trainer (owner instruction 2026-11-21; ml_training/training_resume.py).

    resume.pt in the output directory holds the finished folds' results and the epoch state of the fold in progress,
    tagged with an identity of the arguments, sample manifest, protocol and trainer source. A fold whose test pass had
    started is never resumed automatically."""

    def __init__(self, output: Path, identity: dict, resuming: bool):
        self.path, self.identity, self.output = output / RESUME_FILE, identity, output
        self.state = load_resume(self.path, identity) if resuming else None
        if resuming and self.state is None:
            raise SystemExit("RESUME_STATE_MISSING")
        self.state = self.state or {"completed": {}, "current": None, "started_at": datetime.now(timezone.utc).isoformat(), "resumes": []}
        if resuming:
            restore_rng(self.state["rng"])

    def completed(self, fold: str):
        return self.state["completed"].get(fold)

    def epoch_state(self, fold: str):
        refuse_if_test_started(self.output, scope=fold)  # a fold whose test began and never finished is not rerun
        current = self.state.get("current")
        return current if current and current["fold"] == fold else None

    def save_epoch(self, fold: str, state: dict) -> None:
        self.state["current"] = {"fold": fold, **state}
        save_resume(self.path, self.identity, {**self.state, "rng": rng_state()})

    def save_fold(self, fold: str, result: dict) -> None:
        self.state["completed"][fold], self.state["current"] = result, None
        save_resume(self.path, self.identity, {**self.state, "rng": rng_state()})


def train_classifier(train_rows, val_rows, classes, args, log, resume=None, checkpoint=None):
    network, source = classifier(len(classes), args.pretrained)
    counts = Counter(row["label"] for row in train_rows)
    weights = torch.tensor([len(train_rows) / (len(classes) * counts[c]) if counts[c] else 0.0 for c in classes], dtype=torch.float32)
    loss_fn = nn.CrossEntropyLoss(weight=weights)
    optimizer = torch.optim.AdamW(network.parameters(), lr=args.lr, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=args.epochs)
    loader = DataLoader(ImageRows(train_rows, classes, args.size, True), batch_size=args.batch_size, shuffle=True, num_workers=args.workers)
    best, start = (None, -1.0, 0), 1
    if resume is not None:
        network.load_state_dict(resume["model"]); optimizer.load_state_dict(resume["optimizer"]); scheduler.load_state_dict(resume["scheduler"])
        best, start = (resume["best_state"], resume["best_score"], resume["best_epoch"]), resume["epoch"] + 1
        log({"event": "resumed", "resumed_after_epoch": resume["epoch"]})
    for epoch in range(start, args.epochs + 1):
        network.train()
        started, losses = time.time(), []
        for x, y in loader:
            optimizer.zero_grad()
            loss = loss_fn(network(x), torch.as_tensor(y))
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach()))
        scheduler.step()
        record = {"epoch": epoch, "train_loss": float(np.mean(losses)), "seconds": round(time.time() - started, 1)}
        if val_rows:
            logits, targets = predict(network, DataLoader(ImageRows(val_rows, classes, args.size, False), batch_size=64, num_workers=args.workers))
            evaluable = {c for c in classes if counts[c] and any(r["label"] == c for r in val_rows)}
            score = class_metrics(targets.numpy(), logits.argmax(1).numpy(), classes, evaluable)["macro_f1"] or 0.0
            record["val_macro_f1"] = score
            if score > best[1]:
                best = ({k: v.clone() for k, v in network.state_dict().items()}, score, epoch)
        log(record)
        if checkpoint is not None:
            checkpoint({"epoch": epoch, "model": network.state_dict(), "optimizer": optimizer.state_dict(), "scheduler": scheduler.state_dict(),
                        "best_state": best[0], "best_score": best[1], "best_epoch": best[2]})
    if val_rows:
        network.load_state_dict(best[0])
    return network, source, counts, {"selected_epoch": best[2] if val_rows else args.epochs, "val_macro_f1": best[1] if val_rows else None}


def evaluate_classifier(network, test_rows, classes, counts, args):
    logits, targets = predict(network, DataLoader(ImageRows(test_rows, classes, args.size, False), batch_size=64, num_workers=args.workers))
    y_true, y_pred = targets.numpy(), logits.argmax(1).numpy()
    probabilities = torch.softmax(logits, 1).numpy()
    evaluable = {c for c in classes if counts[c] and any(r["label"] == c for r in test_rows)}
    result = class_metrics(y_true, y_pred, classes, evaluable)
    groups = [row["group_id"] for row in test_rows]
    for name in ("macro_f1", "balanced_accuracy"):
        result[f"{name}_95ci"] = group_bootstrap(groups, lambda p, n=name: class_metrics(y_true[p], y_pred[p], classes, evaluable)[n])
    if len(classes) == 2:
        result["auroc"] = binary_auroc(y_true, probabilities[:, 1])
        result["auroc_95ci"] = group_bootstrap(groups, lambda p: binary_auroc(y_true[p], probabilities[p, 1]))
        result["positive_class"] = classes[1]
    result["test_images"], result["test_groups"] = len(test_rows), len(set(groups))
    predictions = [{"path": r["path"], "group_id": r["group_id"], "label": r["label"], "predicted": classes[int(p)]} for r, p in zip(test_rows, y_pred)]
    return result, predictions


def run_classify(args, rows, output, log, recovery):
    classes = sorted({row["label"] for row in rows})
    folds = []
    if args.design == "holdout":
        folds.append(("holdout", [r for r in rows if r["split"] == "train"], [r for r in rows if r["split"] == "val"], [r for r in rows if r["split"] == "test"]))
    else:
        side_a = [r for r in rows if r["split"] in ("train", "val")]
        side_b = [r for r in rows if r["split"] == "test"]
        folds += [("fold1_trainA_testB", side_a, [], side_b), ("fold2_trainB_testA", side_b, [], side_a)]
    results = {}
    for name, train_rows, val_rows, test_rows in folds:
        overlap = {r["group_id"] for r in train_rows} & ({r["group_id"] for r in test_rows} | {r["group_id"] for r in val_rows})
        if overlap:
            raise SystemExit(f"GROUP_LEAKAGE in {name}: {len(overlap)} groups in more than one partition")
        if recovery.completed(name) is not None:
            results[name] = recovery.completed(name)  # trained and tested before the interruption; not repeated
            continue
        partial = recovery.epoch_state(name)
        if partial is None:
            set_seed(args.seed)
        network, source, counts, selection = train_classifier(train_rows, val_rows, classes, args, lambda r, n=name: log({"fold": n, **r}),
                                                              resume=partial, checkpoint=lambda state, n=name: recovery.save_epoch(n, state))
        mark_test_started(output, {"fold": name, "selection": selection}, scope=name)  # the fold's one test pass starts here
        metrics, predictions = evaluate_classifier(network, test_rows, classes, counts, args)
        checkpoint = output / f"{name}.pt"
        torch.save({"state_dict": network.state_dict(), "classes": classes, "image_size": args.size, "arch": "resnet18", "normalization": {"mean": MEAN, "std": STD}}, checkpoint)
        (output / f"{name}_predictions.csv").write_text("path,group_id,label,predicted\n" + "".join(
            f"{p['path']},{p['group_id']},{p['label']},{p['predicted']}\n" for p in predictions), encoding="utf-8")
        results[name] = {"initialization": source, "train_images": len(train_rows), "train_groups": len({r["group_id"] for r in train_rows}),
                         "selection": selection, "test": metrics, "checkpoint_sha256": sha256(checkpoint)}
        recovery.save_fold(name, results[name])
        log({"fold": name, "test_macro_f1": metrics["macro_f1"], "test_balanced_accuracy": metrics["balanced_accuracy"]})
    return {"classes": classes, "folds": results}


def dice_iou(prediction, target):
    intersection = float((prediction & target).sum())
    total = float(prediction.sum() + target.sum())
    union = float((prediction | target).sum())
    return (2 * intersection / total if total else 1.0), (intersection / union if union else 1.0)


def run_segment(args, rows, output, log, recovery):
    from monai.losses import DiceCELoss

    train_rows, val_rows, test_rows = ([r for r in rows if r["split"] == s] for s in ("train", "val", "test"))
    if ({r["group_id"] for r in train_rows} & {r["group_id"] for r in val_rows + test_rows}) or ({r["group_id"] for r in val_rows} & {r["group_id"] for r in test_rows}):
        raise SystemExit("GROUP_LEAKAGE between partitions")
    partial = recovery.epoch_state("holdout")
    if partial is None:
        set_seed(args.seed)
    network = segmenter()
    loss_fn = DiceCELoss(to_onehot_y=True, softmax=True)
    optimizer = torch.optim.AdamW(network.parameters(), lr=args.lr, weight_decay=1e-4)
    loader = DataLoader(ImageRows(train_rows, [], args.size, True, mask=True), batch_size=args.batch_size, shuffle=True, num_workers=args.workers)

    def scores(rows_):
        logits, targets = predict(network, DataLoader(ImageRows(rows_, [], args.size, False, mask=True), batch_size=32, num_workers=args.workers))
        predicted = logits.argmax(1).numpy().astype(bool)
        truth = targets.numpy()[:, 0].astype(bool)
        return [dice_iou(p, t) for p, t in zip(predicted, truth)]

    best, start = (None, -1.0, 0), 1
    if partial is not None:
        network.load_state_dict(partial["model"]); optimizer.load_state_dict(partial["optimizer"])
        best, start = (partial["best_state"], partial["best_score"], partial["best_epoch"]), partial["epoch"] + 1
        log({"event": "resumed", "resumed_after_epoch": partial["epoch"]})
    for epoch in range(start, args.epochs + 1):
        network.train()
        started, losses = time.time(), []
        for x, y in loader:
            optimizer.zero_grad()
            loss = loss_fn(network(x), y)
            loss.backward()
            optimizer.step()
            losses.append(float(loss.detach()))
        val_dice = float(np.mean([d for d, _ in scores(val_rows)]))
        log({"epoch": epoch, "train_loss": float(np.mean(losses)), "val_mean_dice": val_dice, "seconds": round(time.time() - started, 1)})
        if val_dice > best[1]:
            best = ({k: v.clone() for k, v in network.state_dict().items()}, val_dice, epoch)
        recovery.save_epoch("holdout", {"epoch": epoch, "model": network.state_dict(), "optimizer": optimizer.state_dict(),
                                        "best_state": best[0], "best_score": best[1], "best_epoch": best[2]})
    network.load_state_dict(best[0])
    mark_test_started(output, {"fold": "holdout", "selected_epoch": best[2]}, scope="holdout")  # the one test pass starts here
    pairs = scores(test_rows)
    dice = np.array([d for d, _ in pairs])
    groups = [r["group_id"] for r in test_rows]
    checkpoint = output / "best.pt"
    torch.save({"state_dict": network.state_dict(), "image_size": args.size, "arch": "monai.UNet-2d", "normalization": "grey/255, (x-0.5)/0.25"}, checkpoint)
    # Per-image scores are kept so subgroup results can be audited; an optional 'stratum' column (e.g. muscle) is broken out.
    with (output / "test_dice.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["path", "group_id", "stratum", "dice", "iou"])
        writer.writerows([r["path"], r["group_id"], r.get("stratum", ""), d, i] for r, (d, i) in zip(test_rows, pairs))
    strata = {}
    for name in sorted({r.get("stratum", "") for r in test_rows} - {""}):
        index = np.array([r.get("stratum", "") == name for r in test_rows])
        sub_groups = [g for g, keep in zip(groups, index) if keep]
        sub_dice = dice[index]
        strata[name] = {"images": int(index.sum()), "groups": len(set(sub_groups)), "mean_dice": float(sub_dice.mean()),
                        "mean_dice_95ci": group_bootstrap(sub_groups, lambda p, values=sub_dice: float(values[p].mean()))}
    return {"selection": {"selected_epoch": best[2], "val_mean_dice": best[1]},
            "test": {"images": len(test_rows), "groups": len(set(groups)), "mean_dice": float(dice.mean()), "median_dice": float(np.median(dice)),
                     "mean_iou": float(np.mean([i for _, i in pairs])), "mean_dice_95ci": group_bootstrap(groups, lambda p: float(dice[p].mean())),
                     "by_stratum": strata},
            "checkpoint_sha256": sha256(checkpoint)}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("task", choices=("classify", "segment"))
    parser.add_argument("--samples", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True, help="Protocol JSON declared before training (hashed into the run).")
    parser.add_argument("--design", choices=("holdout", "twofold"), default="holdout")
    parser.add_argument("--epochs", type=int, default=8)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--size", type=int, default=224)
    parser.add_argument("--lr", type=float, default=3e-4)
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--pretrained", action="store_true", help="ImageNet ResNet-18 from the local torch cache only; never downloaded.")
    args = parser.parse_args(argv)
    output = args.output.resolve()
    allowed_roots = [(ROOT / "artifacts" / scope).resolve() for scope in ("training", "development")]
    if not any(output != root and output.is_relative_to(root) for root in allowed_roots):
        parser.error("Use an isolated output under artifacts/training or artifacts/development.")
    with training_run_lock(output):
        return run_research(args, parser)


def run_research(args, parser) -> int:
    # An existing directory is continued only when it holds an unfinished run's resume.pt; anything else is refused,
    # so earlier runs are never overwritten (resume support added 2026-11-21).
    resuming = args.output.exists() and (args.output / RESUME_FILE).is_file() and not (args.output / "execution.json").exists()
    if args.output.exists() and not resuming:
        parser.error("Use a new output directory; earlier runs are never overwritten.")
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")
    torch.set_num_threads(args.threads)
    args.output.mkdir(parents=True, exist_ok=resuming)
    rows = read_rows(args.samples)
    log_path = args.output / "epochs.jsonl"
    config = {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()}
    recovery = Recovery(args.output, {"config": config, "samples_sha256": sha256(args.samples), "protocol_sha256": sha256(args.protocol),
                                      "trainer_sha256": sha256(Path(__file__))}, resuming)

    def log(record):
        with log_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")
        print(json.dumps(record), flush=True)

    if resuming:
        recovery.state["resumes"].append(datetime.now(timezone.utc).isoformat())
        log({"event": "run_resumed", "completed_folds": sorted(recovery.state["completed"]),
             "note": "optimiser and schedule continue; the data order differs from an uninterrupted run"})
    result = run_classify(args, rows, args.output, log, recovery) if args.task == "classify" else run_segment(args, rows, args.output, log, recovery)
    execution = {"schema_version": "medtwin.research-2d-run.v1", "task": args.task, "design": args.design, "started_at": recovery.state["started_at"],
                 "resumed_at": recovery.state["resumes"],
                 "finished_at": datetime.now(timezone.utc).isoformat(), "device": "cpu", "threads": args.threads,
                 "samples": str(args.samples), "samples_sha256": sha256(args.samples), "protocol": str(args.protocol), "protocol_sha256": sha256(args.protocol),
                 "code_sha256": sha256(Path(__file__)), "config": {k: str(v) if isinstance(v, Path) else v for k, v in vars(args).items()},
                 "split_counts": dict(Counter(r["split"] for r in rows)), "result": result, "clinical_validation": False,
                 "registry_modified": False, "execution_status": "COMPLETE"}
    (args.output / "execution.json").write_text(json.dumps(execution, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
