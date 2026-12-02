"""PAD-UFES-20 paired fusion pilot (protocol docs/validation/protocols/padufes-fusion-pilot-v1.json).

Compares single-modality, early-concatenation, late, stacked and masked gated fusion on the same patient-separated
split, with metadata-missing robustness and split-conformal sets. CPU only, cached frozen image features, no
registry change. Run: python -m ml_training.skin_fusion_pilot --output artifacts/phase2-2026-11-20/padufes-fusion-pilot
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

import numpy as np
import torch
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import roc_auc_score
from sklearn.model_selection import GroupKFold
from sklearn.preprocessing import StandardScaler

from ml_training.classify import balanced_accuracy, expected_calibration_error, fit_temperature, macro_f1, softmax
from ml_training.common import ROOT, sha256_file
from ml_training.skin_fusion import CLASS_NAMES, CACHE, load_rows

sys.path.insert(0, str(ROOT / "backend"))
from app.services import skin_metadata  # noqa: E402
from app.services.fusion_layer import GatedMultimodalFusionLayer  # noqa: E402

PROTOCOL = ROOT / "docs/validation/protocols/padufes-fusion-pilot-v1.json"
CLASSES = sorted(CLASS_NAMES.values())
SEED = 20261120
REGULARIZATION = (0.01, 0.1, 1.0)


def head(train_x, train_y, val_x, val_y):
    """Train-standardized balanced multinomial logistic head; C chosen on validation macro F1."""
    scaler = StandardScaler().fit(train_x)
    best = None
    for c in REGULARIZATION:
        model = LogisticRegression(C=c, class_weight="balanced", max_iter=3000, random_state=SEED)
        model.fit(scaler.transform(train_x), train_y)
        score = macro_f1(val_y, model.predict(scaler.transform(val_x)), len(CLASSES))
        if best is None or score > best[0]:
            best = (score, c, model)
    score, c, model = best

    def logits(x):
        return model.decision_function(scaler.transform(x))

    return logits, {"C": c, "val_macro_f1": score}


def calibrated(logit_fn, x, val_x, val_y):
    temperature = fit_temperature(logit_fn(val_x).astype(np.float32), val_y)
    return softmax(logit_fn(x), temperature), float(temperature)


def metrics(probabilities, y):
    predicted = probabilities.argmax(axis=1)
    onehot = np.eye(len(CLASSES))[y]
    try:
        auroc = float(roc_auc_score(y, probabilities, multi_class="ovr", average="macro", labels=list(range(len(CLASSES)))))
    except ValueError:
        auroc = None
    return {"macro_f1": macro_f1(y, predicted, len(CLASSES)), "balanced_accuracy": balanced_accuracy(y, predicted, len(CLASSES)),
            "accuracy": float(np.mean(predicted == y)), "macro_auroc_ovr": auroc,
            "brier_multiclass": float(((probabilities - onehot) ** 2).sum(axis=1).mean()),
            "ece": expected_calibration_error(probabilities, y),
            "per_class_sensitivity": {name: (float(np.mean(predicted[y == k] == k)) if np.any(y == k) else None)
                                      for k, name in enumerate(CLASSES)},
            "per_class_support": {name: int(np.sum(y == k)) for k, name in enumerate(CLASSES)}}


def paired_bootstrap(arm_a, arm_b, y, groups, rounds, rng):
    """Percentile interval of macro F1(a) - macro F1(b), resampling test patients."""
    patients = np.unique(groups)
    index = {patient: np.flatnonzero(groups == patient) for patient in patients}
    pred_a, pred_b = arm_a.argmax(axis=1), arm_b.argmax(axis=1)
    deltas = []
    for _ in range(rounds):
        rows = np.concatenate([index[p] for p in rng.choice(patients, size=len(patients), replace=True)])
        deltas.append(macro_f1(y[rows], pred_a[rows], len(CLASSES)) - macro_f1(y[rows], pred_b[rows], len(CLASSES)))
    deltas = np.asarray(deltas)
    observed = macro_f1(y, pred_a, len(CLASSES)) - macro_f1(y, pred_b, len(CLASSES))
    low, high = np.percentile(deltas, [2.5, 97.5])
    return {"delta_macro_f1": float(observed), "ci95": [float(low), float(high)], "excludes_zero": bool(low > 0 or high < 0),
            "resamples": rounds, "unit": "patient"}


def conformal(cal_probabilities, cal_y, test_probabilities, test_y, alpha=0.1):
    scores = 1.0 - cal_probabilities[np.arange(len(cal_y)), cal_y]
    n = len(scores)
    level = min(1.0, np.ceil((n + 1) * (1 - alpha)) / n)
    threshold = float(np.quantile(scores, level, method="higher"))
    sets = (1.0 - test_probabilities) <= threshold
    covered = sets[np.arange(len(test_y)), test_y]
    return {"alpha": alpha, "calibration_n": n, "threshold": threshold, "test_marginal_coverage": float(covered.mean()),
            "mean_set_size": float(sets.sum(axis=1).mean()), "empty_sets": int((sets.sum(axis=1) == 0).sum()),
            "per_class_coverage": {name: (float(covered[test_y == k].mean()) if np.any(test_y == k) else None)
                                   for k, name in enumerate(CLASSES)}}


class GatedClassifier(torch.nn.Module):
    def __init__(self, image_dim, metadata_dim, common=64):
        super().__init__()
        self.fusion = GatedMultimodalFusionLayer(d_in_image=image_dim, d_in_ecg=1, d_in_report=1, d_common=common,
                                                 d_attn=32, d_in_lab=metadata_dim)
        self.dropout = torch.nn.Dropout(0.2)
        self.classify = torch.nn.Linear(common, len(CLASSES))

    def forward(self, image, metadata, image_present, metadata_present):
        fused, weights = self.fusion({"IMAGE": image, "LAB": metadata}, {"IMAGE": image_present, "LAB": metadata_present})
        return self.classify(self.dropout(torch.relu(fused))), weights


def train_gated(seed, image, metadata, y, splits, epochs=300, patience=40):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    train, val = splits["train"], splits["val"]
    mean_i, std_i = image[train].mean(0), image[train].std(0) + 1e-6
    mean_m, std_m = metadata[train].mean(0), metadata[train].std(0) + 1e-6
    xi = torch.from_numpy(((image - mean_i) / std_i).astype(np.float32))
    xm = torch.from_numpy(((metadata - mean_m) / std_m).astype(np.float32))
    labels = torch.from_numpy(y).long()
    counts = np.bincount(y[train], minlength=len(CLASSES))
    weights = torch.tensor(len(train) / (len(CLASSES) * np.maximum(counts, 1)), dtype=torch.float32)
    model = GatedClassifier(image.shape[1], metadata.shape[1])
    optimizer = torch.optim.AdamW(model.parameters(), lr=1e-3, weight_decay=1e-2)
    loss_fn = torch.nn.CrossEntropyLoss(weight=weights)
    tr = torch.from_numpy(train)
    best = (-1.0, None, 0)
    for epoch in range(epochs):
        model.train()
        drop = rng.random(len(train))
        image_present = torch.from_numpy(drop >= 0.2)            # loses the image with p = 0.2
        metadata_present = torch.from_numpy((drop < 0.2) | (drop >= 0.4))  # loses metadata with p = 0.2, never both
        optimizer.zero_grad()
        logits, _ = model(xi[tr], xm[tr], image_present, metadata_present)
        loss_fn(logits, labels[tr]).backward()
        optimizer.step()
        model.eval()
        with torch.no_grad():
            ones = torch.ones(len(val), dtype=torch.bool)
            val_logits, _ = model(xi[torch.from_numpy(val)], xm[torch.from_numpy(val)], ones, ones)
        score = macro_f1(y[val], val_logits.argmax(1).numpy(), len(CLASSES))
        if score > best[0]:
            best = (score, {k: v.clone() for k, v in model.state_dict().items()}, epoch)
        elif epoch - best[2] >= patience:
            break
    model.load_state_dict(best[1])
    model.eval()

    def logits_for(rows, metadata_missing=False):
        with torch.no_grad():
            r = torch.from_numpy(rows)
            present = torch.ones(len(rows), dtype=torch.bool)
            out, gate = model(xi[r], xm[r], present, ~present if metadata_missing else present)
        return out.numpy().astype(np.float64), {k: float(v.mean()) for k, v in gate.items() if k in ("IMAGE", "LAB")}

    return logits_for, {"val_macro_f1": best[0], "best_epoch": best[2], "seed": seed}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rounds", type=int, default=2000)
    args = parser.parse_args()
    if args.output.exists():
        raise SystemExit("Refusing to overwrite an existing pilot output; choose a fresh directory.")
    args.output.mkdir(parents=True)
    torch.set_num_threads(2)
    started = time.monotonic()
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    rows = load_rows()
    with np.load(CACHE / "features.npz", allow_pickle=False) as stored:
        image, cache_key = stored["features"].astype(np.float64), str(stored["cache_key"])
    if image.shape != (len(rows), 512) or not np.isfinite(image).all():
        raise SystemExit("Cached image features do not match the manifest rows")
    y = np.array([CLASSES.index(CLASS_NAMES[row["label"]]) for row in rows])
    splits = {name: np.array([i for i, row in enumerate(rows) if row["split"] == name]) for name in ("train", "val", "test")}
    groups = np.array([row["patient_id"] for row in rows])
    permitted = [{field: row["features"].get(field) for field in skin_metadata.FIELDS} for row in rows]
    schema = skin_metadata.fit_encoder([permitted[i] for i in splits["train"]])
    metadata = np.stack([skin_metadata.encode(features, schema) for features in permitted]).astype(np.float64)
    missing_metadata = np.tile(metadata[splits["train"]].mean(0), (len(rows), 1))  # train-mean fill for the concat arm
    tr, va, te = splits["train"], splits["val"], splits["test"]
    record = {"protocol_id": protocol["protocol_id"], "protocol_sha256": sha256_file(PROTOCOL),
              "code_sha256": sha256_file(Path(__file__)), "features_sha256": sha256_file(CACHE / "features.npz"),
              "features_cache_key_prefix": cache_key[:64], "split_counts": {k: int(len(v)) for k, v in splits.items()},
              "test_patients": int(len(np.unique(groups[te]))), "arms": {}, "selection": {}}

    probabilities, missing = {}, {}
    # A, B, C: linear heads.
    for arm, x in (("A_image_only", image), ("B_metadata_only", metadata), ("C_early_concat", np.hstack([image, metadata]))):
        logit_fn, selection = head(x[tr], y[tr], x[va], y[va])
        probabilities[arm], temperature = calibrated(logit_fn, x, x[va], y[va])
        record["selection"][arm] = {**selection, "temperature": temperature}
        if arm == "C_early_concat":
            missing[arm] = softmax(logit_fn(np.hstack([image, missing_metadata])), temperature)
    # D: late weighted average of the calibrated single-modality probabilities.
    p_image, p_meta = probabilities["A_image_only"], probabilities["B_metadata_only"]
    grid = [round(w, 2) for w in np.arange(0, 1.0001, 0.05)]
    scores = [(macro_f1(y[va], (w * p_image[va] + (1 - w) * p_meta[va]).argmax(1), len(CLASSES)), w) for w in grid]
    best_score, w = max(scores, key=lambda item: (item[0], item[1]))
    probabilities["D_late_weighted"] = w * p_image + (1 - w) * p_meta
    missing["D_late_weighted"] = p_image
    record["selection"]["D_late_weighted"] = {"image_weight": w, "val_macro_f1": best_score}
    # E: stacking on out-of-fold training predictions (patient-grouped folds).
    oof_image, oof_meta = np.zeros((len(tr), len(CLASSES))), np.zeros((len(tr), len(CLASSES)))
    for fold_train, fold_test in GroupKFold(n_splits=5).split(tr, y[tr], groups[tr]):
        a, b = tr[fold_train], tr[fold_test]
        for target, x in ((oof_image, image), (oof_meta, metadata)):
            scaler = StandardScaler().fit(x[a])
            model = LogisticRegression(C=record["selection"]["A_image_only" if x is image else "B_metadata_only"]["C"],
                                       class_weight="balanced", max_iter=3000, random_state=SEED).fit(scaler.transform(x[a]), y[a])
            target[fold_test] = model.predict_proba(scaler.transform(x[b]))
    stack_train = np.log(np.hstack([oof_image, oof_meta]) + 1e-6)
    stack_all = np.log(np.hstack([p_image, p_meta]) + 1e-6)
    stack_missing = np.log(np.hstack([p_image, np.tile(oof_meta.mean(0), (len(rows), 1))]) + 1e-6)
    logit_fn, selection = head(stack_train, y[tr], stack_all[va], y[va])
    probabilities["E_stacked"], temperature = calibrated(logit_fn, stack_all, stack_all[va], y[va])
    missing["E_stacked"] = softmax(logit_fn(stack_missing), temperature)
    record["selection"]["E_stacked"] = {**selection, "temperature": temperature, "missing_metadata": "mean out-of-fold metadata probabilities"}
    # F: masked gated fusion with modality dropout (project fusion layer).
    logits_for, selection = train_gated(SEED, image, metadata, y, splits)
    all_rows = np.arange(len(rows))
    full_logits, gate_full = logits_for(all_rows)
    temperature = fit_temperature(full_logits[va].astype(np.float32), y[va])
    probabilities["F_masked_gated"] = softmax(full_logits, temperature)
    masked_logits, gate_masked = logits_for(all_rows, metadata_missing=True)
    missing["F_masked_gated"] = softmax(masked_logits, temperature)
    record["selection"]["F_masked_gated"] = {**selection, "temperature": float(temperature),
                                             "mean_gate_weights_all_rows": gate_full, "mean_gate_weights_metadata_missing": gate_masked}

    for arm, p in probabilities.items():
        record["arms"][arm] = {"test": metrics(p[te], y[te]), "conformal_lac": conformal(p[va], y[va], p[te], y[te])}
        if arm in missing:
            record["arms"][arm]["test_metadata_missing"] = metrics(missing[arm][te], y[te])
    # Paired comparisons (decision rules of the protocol).
    rng = np.random.default_rng(SEED)
    strongest = max(("A_image_only", "B_metadata_only"), key=lambda arm: record["selection"][arm]["val_macro_f1"])
    record["strongest_single_modality_on_validation"] = strongest
    record["paired"] = {}
    for arm in ("C_early_concat", "D_late_weighted", "E_stacked", "F_masked_gated"):
        record["paired"][f"{arm}_minus_{strongest}"] = paired_bootstrap(probabilities[arm][te], probabilities[strongest][te], y[te], groups[te], args.rounds, rng)
    for arm in ("D_late_weighted", "E_stacked", "F_masked_gated"):
        record["paired"][f"{arm}_minus_C_early_concat"] = paired_bootstrap(probabilities[arm][te], probabilities["C_early_concat"][te], y[te], groups[te], args.rounds, rng)
    record["paired"]["F_masked_gated_minus_D_late_weighted"] = paired_bootstrap(probabilities["F_masked_gated"][te], probabilities["D_late_weighted"][te], y[te], groups[te], args.rounds, rng)
    # Seed stability of F.
    seeds = []
    for seed in range(SEED + 1, SEED + 5):
        fn, sel = train_gated(seed, image, metadata, y, splits)
        logits, _ = fn(all_rows)
        seeds.append({"seed": seed, "val_macro_f1": sel["val_macro_f1"], "test_macro_f1": macro_f1(y[te], logits[te].argmax(1), len(CLASSES))})
    seeds.insert(0, {"seed": SEED, "val_macro_f1": record["selection"]["F_masked_gated"]["val_macro_f1"],
                     "test_macro_f1": record["arms"]["F_masked_gated"]["test"]["macro_f1"]})
    record["F_seed_stability"] = {"runs": seeds, "test_macro_f1_min": min(s["test_macro_f1"] for s in seeds),
                                  "test_macro_f1_max": max(s["test_macro_f1"] for s in seeds)}
    record["elapsed_seconds"] = round(time.monotonic() - started, 1)
    record["scope"] = "EXPLORATORY_INTERNAL_HOLDOUT_NOT_CLINICAL_VALIDATION; no registry promotion"
    path = args.output / "result.json"
    path.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({arm: round(v["test"]["macro_f1"], 4) for arm, v in record["arms"].items()}))
    print(json.dumps({k: [round(v["delta_macro_f1"], 4), [round(x, 4) for x in v["ci95"]]] for k, v in record["paired"].items()}))
    print("sha256", hashlib.sha256(path.read_bytes()).hexdigest())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
