"""Where two priority models lose accuracy on validation images, by subgroup (inputs to the improvement ledger).

- Fetal head segmenter: Dice, precision, recall and circumference error by head size.
- Malaria cell classifier (unregistered GPU candidate): missed infected cells by patient, with each patient's colour
  difference from the training patients.

Both use predictions that were already saved on the validation split; no model is loaded or run, and any other
evaluated row is refused. These rows also chose the models' settings, so the figures describe development data only.
The subgroups were chosen after seeing the errors: they suggest experiments and prove no cause. The output holds
aggregates without patient identifiers and is never overwritten.

Usage: python -m scripts.analyze_validation_subgroups --output <new .json file>
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
HEAD_CASES = ROOT / "artifacts/development-2026-11-18/hc18-postprocessing-v1/development.json"
HEAD_SAMPLES = ROOT / "_derived/datasets/hc18-fetal-head-segmentation/samples.csv"
MALARIA_RUN = ROOT / "artifacts/development/malaria-imagenet-gpu-v1-rerun1/run"
BANDS = [(0, 100), (100, 150), (150, 200), (200, 250), (250, float("inf"))]  # head circumference, mm


def _mean(values) -> float | None:
    values = list(values)
    return float(np.mean(values)) if values else None


def _require_validation(entries, split_by_entry: dict) -> None:
    for entry in entries:
        if split_by_entry.get(entry) != "val":
            raise ValueError("NOT_A_VALIDATION_ROW")


def head_size_bands(cases: list[dict], samples: list[dict]) -> list[dict]:
    _require_validation((c["entry"] for c in cases), {s["entry"]: s["split"] for s in samples})
    size = {s["entry"]: float(s["head_circumference_mm"]) for s in samples if s["split"] in ("train", "val")}
    out = []
    for low, high in BANDS:
        rows = [c for c in cases if low <= size[c["entry"]] < high]
        out.append({
            "head_circumference_mm": f"<{high}" if low == 0 else f">={low}" if high == float("inf") else f"{low}-{high}",
            "validation_images": len(rows),
            "training_images": sum(s["split"] == "train" and low <= size[s["entry"]] < high
                                   for s in samples if s["entry"] in size),
            "mean_dice": _mean(c["dice"] for c in rows),
            "mean_precision": _mean(c["precision"] for c in rows),
            "mean_recall": _mean(c["recall_sensitivity"] for c in rows),
            "mean_circumference_error_mm": _mean(c["measurement"]["error_mm"] for c in rows
                                                 if c["measurement"]["status"] == "MEASURED"),
        })
    return out


def standardised(training: dict[str, float], validation: dict[str, float]) -> dict[str, float]:
    """Validation patients' values in standard deviations from the training patients' mean."""
    values = np.array(list(training.values()))
    return {k: float((v - values.mean()) / values.std()) for k, v in validation.items()}


def missed_by_patient(predictions: list[dict], manifest: list[dict], green: dict[str, float]) -> dict:
    _require_validation((p["entry"] for p in predictions), {m["entry"]: m["split"] for m in manifest})
    infected, missed = defaultdict(int), defaultdict(int)
    for p in predictions:
        if p["y_true"] == "parasitized":
            infected[p["group_id"]] += 1
            missed[p["group_id"]] += p["y_pred"] != "parasitized"
    worst = sorted(infected, key=lambda g: -missed[g])
    cells, misses = sum(infected.values()), sum(missed.values())
    rest = cells - infected[worst[0]]
    return {"infected_cells": cells, "missed": misses, "sensitivity": 1 - misses / cells,
            "sensitivity_without_the_worst_patient": 1 - (misses - missed[worst[0]]) / rest if rest else None,
            "patients": [{"infected_cells": infected[g], "missed": missed[g], "miss_rate": missed[g] / infected[g],
                          "green_sd_from_training": green.get(g)} for g in worst]}


def mean_green(rows: list[dict]) -> dict[str, float]:
    """Each patient's mean green value over the non-black pixels of their infected cells."""
    cells = defaultdict(list)
    for r in rows:
        with Image.open(r["path"]) as image:
            pixels = np.asarray(image.convert("RGB"), dtype=np.int32)
        cells[r["group_id"]].append(float(pixels[..., 1][pixels.sum(2) > 30].mean()))
    return {g: float(np.mean(v)) for g, v in cells.items()}


def _read_csv(path: Path) -> list[dict]:
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    inputs = {"fetal_head_cases": HEAD_CASES, "fetal_head_samples": HEAD_SAMPLES,
              "malaria_predictions": MALARIA_RUN / "predictions-validation.csv",
              "malaria_split_manifest": MALARIA_RUN / "split-manifest.csv"}
    head = json.loads(HEAD_CASES.read_text(encoding="utf-8"))
    manifest = _read_csv(inputs["malaria_split_manifest"])
    infected = {s: [m for m in manifest if m["split"] == s and m["label"].lower() == "parasitized"] for s in ("train", "val")}
    per_patient = defaultdict(int)
    for m in infected["train"]:
        per_patient[m["group_id"]] += 1
    top = sorted(per_patient.values(), reverse=True)[:10]
    malaria = missed_by_patient(_read_csv(inputs["malaria_predictions"]), manifest,
                                standardised(mean_green(infected["train"]), mean_green(infected["val"])))
    malaria["training"] = {"patients_with_infected_cells": len(per_patient),
                           "share_of_infected_cells_from_the_ten_largest": sum(top) / sum(per_patient.values())}
    result = {
        "schema_version": "medtwin.validation-subgroups.v1",
        "scope": "Development analysis of saved validation predictions. No model run, no test row, no causal claim.",
        "script_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "inputs": {k: {"path": p.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(p.read_bytes()).hexdigest()}
                   for k, p in inputs.items()},
        "fetal_head": {"model_id": head["source_model_id"], "checkpoint_sha256": head["candidate"]["source_checkpoint_sha256"],
                       "bands": head_size_bands(head["cases"]["baseline"], _read_csv(HEAD_SAMPLES))},
        "malaria_unregistered_candidate": malaria,
    }
    with open(args.output, "x", encoding="utf-8", newline="\n") as f:
        json.dump(result, f, indent=2)
        f.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
