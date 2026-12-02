"""Build the held-out model evaluation ledger from docs/validation/models/*.json (Markdown and JSON).

The ledger copies recorded numbers: it computes no new metric and never fills a gap. For every validation record it
reports the headline metrics the record itself contains, with:
* the source path inside the record (for example ``test.per_segment[10].mean_dice``) and the raw value;
* the support behind the number when the record gives one (images, cases, positives);
* the recorded 95 % confidence interval when present;
* MEASURED_ZERO when the recorded value is exactly 0 (a real result, never a parser gap);
* every tied entry when the weakest segment, structure or label is reported (ties are never collapsed).

Record status against the owner's >=0.98 ambition (headline metrics on a 0-1 scale only):
* TARGET_MET_0.98       every such metric is >= 0.98 (point estimates; intervals shown);
* TARGET_NOT_MET        at least one such metric is below 0.98;
* NOT_COMPARABLE_TO_98_PERCENT  the record parsed but holds no 0-1 headline metric (for example error in percentage points);
* UNSUPPORTED_SCHEMA    the record holds metric names in a layout this version does not read; nothing is guessed;
* NO_METRICS_RECORDED   no recognised metric anywhere.
Lower-is-better calibration and error metrics are listed but never compared with 0.98. Auxiliary records (input gates,
parity checks, cross-checks, rescoring) describe gates, not held-out model performance; they are counted, not scored.

    python scripts/build_model_evaluation_ledger.py
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORDS = ROOT / "docs" / "validation" / "models"
TARGET = 0.98
ALIAS_MAP_VERSION = "2026-11-22.3"
HEADLINE = ("accuracy", "balanced_accuracy", "macro_f1", "macro_f1_at_validation_thresholds", "sensitivity", "specificity",
            "auroc", "macro_auroc", "macro_auroc_one_vs_rest", "auprc", "macro_auprc", "mean_case_macro_dice", "harrell_c",
            "map_50_95", "ap_50", "ar_100")
SHOWN_ONLY = ("brier", "brier_multiclass", "ece_10_bins", "ece_temperature_scaled", "mae", "rmse", "r2")
AUXILIARY = (".ood.json", ".kit_crosscheck.json", ".component_rescore.json", "_input_envelope.json", "_serving_parity.json",
             "_survival_envelope.json", "_input_quality.json", ".hc_measurement.json")
STATUS_ORDER = ("TARGET_NOT_MET", "UNSUPPORTED_SCHEMA", "NOT_COMPARABLE_TO_98_PERCENT", "NO_METRICS_RECORDED", "TARGET_MET_0.98")


def number(value) -> float | None:
    return float(value) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def ci_of(value) -> list[float] | None:
    if isinstance(value, dict) and number(value.get("low")) is not None and number(value.get("high")) is not None:
        return [float(value["low"]), float(value["high"])]
    if isinstance(value, list) and len(value) == 2 and all(number(item) is not None for item in value):
        return [float(value[0]), float(value[1])]
    return None


def entry(name: str, value, source: str, support=None, ci=None, headline: bool = True) -> dict:
    value = number(value)
    return {"name": name, "value": value, "raw": value, "source": source, "support": support, "ci95": ci,
            "headline": headline, "scale_0_1": value is not None and 0.0 <= value <= 1.0,
            "flag": "MEASURED_ZERO" if value == 0.0 else "MEASURED"}


def weakest(items: list[tuple[str, float, str, object, object]], prefix: str) -> list[dict]:
    """All entries at the minimum value, in recorded order: a tie is reported, never resolved by position."""
    values = [item for item in items if number(item[1]) is not None]
    if not values:
        return []
    low = min(number(item[1]) for item in values)
    return [entry(f"{prefix}{label}", value, source, support, ci) for label, value, source, support, ci in values if number(value) == low]


def extract(record: dict) -> tuple[str, list[dict]]:
    """(schema, metric entries) from the record's own primary held-out block. Values are copied, never recomputed."""
    if isinstance(record.get("metrics"), dict):
        metrics = record["metrics"]
        found = [entry(name, metrics[name], f"metrics.{name}", record.get("test_n"), ci_of(metrics.get(f"{name}_95ci")))
                 for name in HEADLINE if number(metrics.get(name)) is not None]
        found += [entry(name, metrics[name], f"metrics.{name}", headline=False) for name in SHOWN_ONLY if number(metrics.get(name)) is not None]
        structures = metrics.get("per_structure")
        if isinstance(structures, dict):
            # Support: the record's own per-structure denominator (scored_cases), else the surface-distance case count.
            found += weakest([(name, values.get("mean_dice"), f"metrics.per_structure.{name}.mean_dice",
                               values.get("scored_cases", values.get("cases_with_surface_distance")),
                               ci_of(values.get("mean_dice_95ci"))) for name, values in structures.items() if isinstance(values, dict)], "dice_")
        return "metrics", found
    test = record.get("test")
    if isinstance(test, dict) and number(test.get("mean_foreground_dice_per_image")) is not None:
        found = [entry(name, test[name], f"test.{name}", test.get("n_images") or record.get("test_n"))
                 for name in ("mean_foreground_dice_per_image", "macro_segment_dice") if number(test.get(name)) is not None]
        segments = test.get("per_segment")
        if isinstance(segments, list) and len(segments) > 1:
            found += weakest([(str(item.get("segment") if item.get("segment") is not None else index), item.get("mean_dice"),
                               f"test.per_segment[{index}].mean_dice", item.get("images"), None)
                              for index, item in enumerate(segments) if isinstance(item, dict)], "dice_segment_")
        return "test_2d_segmentation", found
    if isinstance(record.get("per_label"), dict):
        labels = {name: item for name, item in record["per_label"].items() if isinstance(item, dict)}
        found = []
        for field in ("auroc", "sensitivity", "specificity", "f1"):
            found += weakest([(name, item.get(field), f"per_label.{name}.{field}", item.get("positives"), ci_of(item.get(f"{field}_95ci")))
                              for name, item in labels.items()], f"{field}_label_")
        study = record.get("study_level_any")
        if isinstance(study, dict) and number(study.get("auroc")) is not None:
            found.append(entry("study_level_any_auroc", study["auroc"], "study_level_any.auroc", study.get("studies"), ci_of(study.get("auroc_ci95"))))
        return "per_label", found
    if isinstance(record.get("models"), dict) and record["models"]:
        found = []
        for model, result in record["models"].items():
            labels = (result or {}).get("per_label")
            if isinstance(labels, dict):
                for field in ("auroc", "sensitivity_at_rsna_threshold", "specificity_at_rsna_threshold"):
                    found += weakest([(name, item.get(field), f"models.{model}.per_label.{name}.{field}", item.get("positives"),
                                       ci_of(item.get(f"{field.split('_at_')[0]}_ci95")))
                                      for name, item in labels.items() if isinstance(item, dict)], f"external_{field}_label_")
        return "external_cohort", found
    summary = record.get("dice_lungs")
    if isinstance(summary, dict) and number(summary.get("mean")) is not None:
        support = (record.get("design") or {}).get("sample")
        return "lung_summary", [entry("mean_dice_lungs", summary["mean"], "dice_lungs.mean", support, ci_of(summary.get("ci95"))),
                                entry("min_scan_dice_lungs", summary.get("min"), "dice_lungs.min", support)]
    if isinstance(test, dict) and isinstance(test.get("metrics"), dict):
        metrics = test["metrics"]
        support = test.get("n_images") or test.get("n") or metrics.get("n")
        found = [entry(name, metrics[name], f"test.metrics.{name}", support) for name in HEADLINE if number(metrics.get(name)) is not None]
        found += [entry(name, metrics[name], f"test.metrics.{name}", support, headline=False) for name in SHOWN_ONLY if number(metrics.get(name)) is not None]
        point = (record.get("operating_point") or {}).get("test") or {}
        found += [entry(f"operating_point_{key}", point[key], f"operating_point.test.{key}", support)
                  for key in ("precision", "recall", "f1") if number(point.get(key)) is not None]
        return "test_metrics", found
    return "unrecognised", []


def mentions_metrics(value, depth: int = 0) -> bool:
    if depth > 6:
        return False
    if isinstance(value, dict):
        return any((key in HEADLINE or "dice" in key.lower()) and number(item) is not None for key, item in value.items()) or any(
            mentions_metrics(item, depth + 1) for item in value.values())
    if isinstance(value, list):
        return any(mentions_metrics(item, depth + 1) for item in value[:50])
    return False


def ledger_row(path: Path) -> dict:
    raw = path.read_bytes()
    record = json.loads(raw.decode("utf-8"))
    schema, metrics = extract(record)
    scored = [item for item in metrics if item["headline"] and item["scale_0_1"]]
    if scored:
        status = "TARGET_MET_0.98" if all(item["value"] >= TARGET for item in scored) else "TARGET_NOT_MET"
    elif metrics:
        status = "NOT_COMPARABLE_TO_98_PERCENT"
    else:
        status = "UNSUPPORTED_SCHEMA" if mentions_metrics(record) else "NO_METRICS_RECORDED"
    below = sorted((item for item in scored if item["value"] < TARGET), key=lambda item: item["value"])
    test_n = record.get("test_n") or (record.get("test") or {}).get("n_images") or (record.get("split_counts") or {}).get("test")
    return {"file": path.name, "source_sha256": hashlib.sha256(raw).hexdigest(), "model_id": record.get("model_id", path.stem),
            "task": record.get("task_type") or record.get("task_id") or "", "dataset": record.get("dataset_id") or record.get("dataset") or "",
            "test_n": test_n, "schema": schema, "status": status, "metrics": metrics,
            "lowest_below_target": [{"name": item["name"], "value": item["value"], "support": item["support"]} for item in below
                                    if item["value"] == below[0]["value"]] if below else []}


def show(item: dict) -> str:
    text = f"{item['name']} {item['value']:.3f}"
    if item["ci95"]:
        text += f" [{item['ci95'][0]:.3f}, {item['ci95'][1]:.3f}]"
    if item["support"] is not None:
        text += f" (n={item['support']})"
    if item["flag"] == "MEASURED_ZERO":
        text += " MEASURED_ZERO"
    return text


def build(output: Path, json_output: Path | None = None) -> dict:
    files = sorted(RECORDS.glob("*.json"))
    auxiliary = [path for path in files if path.name.endswith(AUXILIARY)]
    rows = [ledger_row(path) for path in files if path not in auxiliary]
    counts = {status: sum(1 for row in rows if row["status"] == status) for status in STATUS_ORDER}
    digest = hashlib.sha256(b"".join(path.read_bytes() for path in files)).hexdigest()
    summary = {"alias_map_version": ALIAS_MAP_VERSION, "target": TARGET, "source_files": len(files), "source_digest": digest,
               "scored": len(rows), "auxiliary": len(auxiliary), **counts}
    lines = [
        "# Model evaluation ledger (generated)",
        "",
        f"Generated by `scripts/build_model_evaluation_ledger.py` (alias map {ALIAS_MAP_VERSION}) from the held-out validation records in",
        f"`docs/validation/models/`. It copies recorded numbers only. Sources: {len(files)} files, combined SHA-256 `{digest[:16]}…`.",
        "Machine-readable copy: `docs/research/MODEL_EVALUATION_LEDGER.json`, with every metric's source path, raw value and support.",
        "",
        "**Target.** The owner's ambition is at least 0.98 on every appropriate metric. `TARGET_MET_0.98` requires every recorded",
        "headline metric on a 0–1 scale to be at least 0.98; one metric below makes the record `TARGET_NOT_MET`. Records whose metrics",
        "are not on a 0–1 scale are `NOT_COMPARABLE_TO_98_PERCENT`; that is never a pass. `MEASURED_ZERO` marks a recorded value of",
        "exactly 0, which is a real result and not a missing value. Where the weakest segment, structure or label is shown, every tie",
        "is listed. Brackets are recorded 95 % confidence intervals; `n` is the support the record gives for that number.",
        "",
        "**What this is not.** Research results on public datasets, mostly single-site, on the splits each record names. None is",
        "clinical validation; meeting 0.98 here would not authorise clinical use. Different rows are different tasks and cohorts,",
        "not one leaderboard.",
        "",
        f"**Summary:** {len(rows)} records: " + ", ".join(f"{counts[status]} {status}" for status in STATUS_ORDER)
        + f". {len(auxiliary)} auxiliary records (input gates, parity, cross-checks, rescoring) are not scored.",
        "",
        "| Record | Task | Dataset | Test n | Headline metrics | Shown only | Lowest below 0.98 | Status |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for row in sorted(rows, key=lambda item: (STATUS_ORDER.index(item["status"]), item["model_id"])):
        headline = "<br>".join(show(item) for item in row["metrics"] if item["headline"]) or "none recorded"
        shown = "<br>".join(show(item) for item in row["metrics"] if not item["headline"])
        lowest = ", ".join(f"{item['name']} {item['value']:.3f}" + (f" (n={item['support']})" if item["support"] is not None else "")
                           for item in row["lowest_below_target"])
        lines.append(f"| `{row['file']}` | {row['task']} | {row['dataset']} | {row['test_n'] or ''} | {headline} | {shown} | {lowest} | **{row['status']}** |")
    lines += ["", "Auxiliary records: " + ", ".join(f"`{path.name}`" for path in auxiliary), ""]
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines), encoding="utf-8")
    if json_output is not None:
        json_output.write_text(json.dumps({"summary": summary, "records": rows, "auxiliary": [path.name for path in auxiliary]}, indent=1) + "\n",
                               encoding="utf-8")
    return summary


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, default=ROOT / "docs" / "research" / "MODEL_EVALUATION_LEDGER.md")
    parser.add_argument("--json-output", type=Path, default=ROOT / "docs" / "research" / "MODEL_EVALUATION_LEDGER.json")
    args = parser.parse_args(argv)
    print(json.dumps(build(args.output, args.json_output)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
