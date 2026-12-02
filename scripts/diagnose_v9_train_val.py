"""Leakage-free V9 train/validation-only dataset diagnostics (test splits strictly unopened).

Inspects only rows where split in {'train', 'val'} across:
  1. arcade-stenosis-detection (COCO box area strata, aspect ratio, cross-split duplicate flags, select/confirm partition preview)
  2. hc18-fetal-head-segmentation (group overlap, pixel_size_mm, head_circumference_mm)
  3. kvasir-v2-8class (per-class train/val counts, group overlap, byte size distribution)
  4. fetal-planes-classification (per-class train/val counts, operator/machine distributions, group overlap)

Never opens, decodes, or reads held-out test images, test annotations, or test labels.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import statistics
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
ALLOWED_SPLITS = ("train", "val")


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _numeric_summary(values: list[float]) -> dict[str, float | int | None]:
    if not values:
        return {"count": 0, "min": None, "median": None, "max": None}
    return {
        "count": len(values),
        "min": round(min(values), 4),
        "median": round(float(statistics.median(values)), 4),
        "max": round(max(values), 4),
    }


def _iter_train_val_rows(csv_path: Path) -> tuple[list[dict[str, str]], dict[str, int]]:
    train_val: list[dict[str, str]] = []
    counts: Counter[str] = Counter()
    with csv_path.open("r", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            split = (row.get("split") or "").strip().lower()
            counts[split] += 1
            if split in ALLOWED_SPLITS:
                train_val.append(row)
    return train_val, dict(sorted(counts.items()))


def diagnose_arcade_stenosis(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/arcade-stenosis-detection/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    by_split: dict[str, dict[str, Any]] = {}
    groups_by_split: dict[str, set[str]] = {"train": set(), "val": set()}

    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        ann_files = sorted({r["annotation_file"] for r in srows if r.get("annotation_file")})
        zero_ann = sum(1 for r in srows if int(r.get("annotations") or 0) == 0)
        dup_flag = sum(1 for r in srows if str(r.get("cross_split_duplicate") or "0") == "1")
        groups = {r["group_id"] for r in srows if r.get("group_id")}
        groups_by_split[split] = groups

        # Load ONLY annotation JSONs belonging to train or val splits; refuse test JSON paths.
        areas: list[float] = []
        widths: list[float] = []
        heights: list[float] = []
        aspect_ratios: list[float] = []
        size_strata = {"small_lt_1024px2": 0, "medium_1024_9216px2": 0, "large_ge_9216px2": 0}
        for af in ann_files:
            af_path = Path(af)
            if "test" in af_path.parts or af_path.name == "test.json":
                raise RuntimeError(f"Refusing to open test annotation file: {af}")
            if not af_path.is_file():
                continue
            coco = json.loads(af_path.read_text(encoding="utf-8"))
            allowed_img_ids = {int(r["image_id"]) for r in srows if r.get("annotation_file") == af}
            for ann in coco.get("annotations", []):
                if int(ann["image_id"]) not in allowed_img_ids:
                    continue
                bbox = ann.get("bbox") or []
                if len(bbox) != 4:
                    continue
                w, h = float(bbox[2]), float(bbox[3])
                if w <= 0 or h <= 0:
                    continue
                area = w * h
                areas.append(area)
                widths.append(w)
                heights.append(h)
                aspect_ratios.append(max(w, h) / min(w, h))
                if area < 1024.0:
                    size_strata["small_lt_1024px2"] += 1
                elif area < 9216.0:
                    size_strata["medium_1024_9216px2"] += 1
                else:
                    size_strata["large_ge_9216px2"] += 1

        by_split[split] = {
            "images": len(srows),
            "unique_groups": len(groups),
            "zero_annotation_images": zero_ann,
            "cross_split_duplicate_flagged": dup_flag,
            "boxes_audited": len(areas),
            "box_area_px2": _numeric_summary(areas),
            "box_width_px": _numeric_summary(widths),
            "box_height_px": _numeric_summary(heights),
            "box_aspect_ratio": _numeric_summary(aspect_ratios),
            "coco_size_strata": size_strata,
        }

    # deterministic select / confirm split preview on val groups (parity with SYNTAX protocol)
    val_groups = sorted(groups_by_split["val"])
    select_groups = {g for g in val_groups if int(hashlib.sha256(f"arcade-stenosis-v9:{g}".encode()).hexdigest(), 16) % 2 == 0}
    confirm_groups = set(val_groups) - select_groups
    val_rows = [r for r in rows if r.get("split") == "val"]

    return {
        "dataset_slug": "arcade-stenosis-detection",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups_by_split["train"] & groups_by_split["val"]),
        "splits": by_split,
        "proposed_val_partition_preview": {
            "rule": "sha256('arcade-stenosis-v9:' + group_id) % 2 == 0 -> select else confirm",
            "select_images": sum(1 for r in val_rows if r.get("group_id") in select_groups),
            "select_groups": len(select_groups),
            "confirm_images": sum(1 for r in val_rows if r.get("group_id") in confirm_groups),
            "confirm_groups": len(confirm_groups),
            "group_overlap": len(select_groups & confirm_groups),
        },
    }


def diagnose_hc18(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/hc18-fetal-head-segmentation/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        px_sizes = [float(r["pixel_size_mm"]) for r in srows if r.get("pixel_size_mm")]
        hc_mm = [float(r["head_circumference_mm"]) for r in srows if r.get("head_circumference_mm")]
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "pixel_size_mm": _numeric_summary(px_sizes),
            "head_circumference_mm": _numeric_summary(hc_mm),
        }
    return {
        "dataset_slug": "hc18-fetal-head-segmentation",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "splits": splits,
    }


def diagnose_kvasir_v2(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/kvasir-v2-8class/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        by_label = Counter(r["label"] for r in srows if r.get("label"))
        sizes = [float(r["size"]) for r in srows if r.get("size")]
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "per_label": dict(sorted(by_label.items())),
            "file_bytes": _numeric_summary(sizes),
        }
    return {
        "dataset_slug": "kvasir-v2-8class",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "splits": splits,
    }


def diagnose_fetal_planes(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/fetal-planes-classification/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "per_label": dict(sorted(Counter(r.get("label") or "" for r in srows).items())),
            "per_machine": dict(sorted(Counter(r.get("machine") or "" for r in srows).items())),
            "per_operator": dict(sorted(Counter(r.get("operator") or "" for r in srows).items())),
        }
    return {
        "dataset_slug": "fetal-planes-classification",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "splits": splits,
    }


def diagnose_gastrovision(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/gastrovision-27class/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    rare_classes_lt_30: list[str] = []
    imbalance_ratio: float | None = None
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        by_label = Counter(r["label"] for r in srows if r.get("label"))
        if split == "train" and by_label:
            rare_classes_lt_30 = sorted(k for k, v in by_label.items() if v < 30)
            imbalance_ratio = round(max(by_label.values()) / max(1, min(by_label.values())), 2)
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "num_classes": len(by_label),
            "per_label": dict(sorted(by_label.items())),
        }
    return {
        "dataset_slug": "gastrovision-27class",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "train_class_imbalance_ratio": imbalance_ratio,
        "rare_train_classes_lt_30": rare_classes_lt_30,
        "splits": splits,
    }


def diagnose_cnmc(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/cnmc-all-vs-normal/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    subjects: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        subjects[split] = {r["subject_id"] for r in srows if r.get("subject_id")}
        by_label = Counter(r["label"] for r in srows if r.get("label"))
        by_pub = Counter(r.get("publisher_split") or "" for r in srows)
        dup_flag = sum(1 for r in srows if str(r.get("cross_split_duplicate") or "0") == "1")
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "unique_subjects": len(subjects[split]),
            "cross_split_duplicate_flagged": dup_flag,
            "per_label": dict(sorted(by_label.items())),
            "per_publisher_split": dict(sorted(by_pub.items())),
        }
    return {
        "dataset_slug": "cnmc-all-vs-normal",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "train_val_subject_overlap": len(subjects["train"] & subjects["val"]),
        "splits": splits,
    }


def diagnose_mura(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/mura-study-abnormality/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    studies: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        studies[split] = {r["study_id"] for r in srows if r.get("study_id")}
        by_part_label: Counter[str] = Counter(
            f"{r.get('body_part') or 'unknown'}:{r.get('label') or 'unknown'}" for r in srows
        )
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "unique_studies": len(studies[split]),
            "per_body_part_label": dict(sorted(by_part_label.items())),
        }
    return {
        "dataset_slug": "mura-study-abnormality",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "train_val_study_overlap": len(studies["train"] & studies["val"]),
        "splits": splits,
    }


def diagnose_pad_ufes(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/pad-clinical-image/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    imbalance_ratio: float | None = None
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        by_label = Counter(r["label"] for r in srows if r.get("label"))
        if split == "train" and by_label:
            imbalance_ratio = round(max(by_label.values()) / max(1, min(by_label.values())), 2)
        splits[split] = {
            "images": len(srows),
            "unique_groups": len(groups[split]),
            "per_label": dict(sorted(by_label.items())),
        }
    return {
        "dataset_slug": "pad-clinical-image",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "train_class_imbalance_ratio": imbalance_ratio,
        "splits": splits,
    }


def diagnose_echonet(root: Path) -> dict[str, Any]:
    csv_path = root / "_derived/datasets/echonet-ef-regression/samples.csv"
    rows, raw_split_counts = _iter_train_val_rows(csv_path)
    groups: dict[str, set[str]] = {}
    splits: dict[str, Any] = {}
    for split in ALLOWED_SPLITS:
        srows = [r for r in rows if (r.get("split") or "").strip().lower() == split]
        groups[split] = {r["group_id"] for r in srows if r.get("group_id")}
        efs = [float(r["ef"]) for r in srows if r.get("ef")]
        fps = [float(r["fps"]) for r in srows if r.get("fps")]
        frames = [float(r["frames"]) for r in srows if r.get("frames")]
        widths = [float(r["width"]) for r in srows if r.get("width")]
        heights = [float(r["height"]) for r in srows if r.get("height")]
        splits[split] = {
            "videos": len(srows),
            "unique_groups": len(groups[split]),
            "ef": _numeric_summary(efs),
            "fps": _numeric_summary(fps),
            "frames": _numeric_summary(frames),
            "width": _numeric_summary(widths),
            "height": _numeric_summary(heights),
            "ef_strata": {
                "lt_40": sum(1 for v in efs if v < 40.0),
                "40_to_50": sum(1 for v in efs if 40.0 <= v < 50.0),
                "ge_50": sum(1 for v in efs if v >= 50.0),
            },
        }
    return {
        "dataset_slug": "echonet-ef-regression",
        "manifest_sha256": sha256_file(csv_path),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": raw_split_counts,
        "train_val_group_overlap": len(groups["train"] & groups["val"]),
        "splits": splits,
    }


def diagnose_volumetric_manifest(root: Path, dataset_slug: str) -> dict[str, Any]:
    manifest_path = root / "_derived/datasets" / dataset_slug / "manifest.json"
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    raw_cases = data.get("cases", [])
    split_counts: Counter[str] = Counter()
    patients_by_split: dict[str, set[str]] = {"train": set(), "val": set()}
    cases_by_split: dict[str, list[dict[str, Any]]] = {"train": [], "val": []}
    for entry in raw_cases:
        sp = (entry.get("split") or "").strip().lower()
        split_counts[sp] += 1
        if sp in ALLOWED_SPLITS:
            cases_by_split[sp].append(entry)
            if entry.get("patient_id"):
                patients_by_split[sp].add(str(entry["patient_id"]))

    splits: dict[str, Any] = {}
    for sp in ALLOWED_SPLITS:
        entries = cases_by_split[sp]
        spacings_z = [
            float(e["voxel_spacing"][2])
            for e in entries
            if isinstance(e.get("voxel_spacing"), list) and len(e["voxel_spacing"]) >= 3
        ]
        splits[sp] = {
            "cases": len(entries),
            "unique_patients": len(patients_by_split[sp]),
            "slice_thickness_mm": _numeric_summary(spacings_z),
        }

    return {
        "dataset_slug": dataset_slug,
        "manifest_sha256": sha256_file(manifest_path),
        "dataset_id": data.get("dataset_id"),
        "dataset_version": data.get("dataset_version"),
        "labels": data.get("labels"),
        "splits_inspected": list(ALLOWED_SPLITS),
        "manifest_split_row_counts": dict(sorted(split_counts.items())),
        "train_val_patient_overlap": len(patients_by_split["train"] & patients_by_split["val"]),
        "splits": splits,
    }


def run_diagnostics(root: Path = ROOT) -> dict[str, Any]:
    return {
        "schema_version": "medtwin.v9-train-val-diagnostics.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "leakage_policy": "ONLY train and val rows inspected; held-out test splits and test annotation JSONs unopened.",
        "datasets": {
            "arcade-stenosis-detection": diagnose_arcade_stenosis(root),
            "hc18-fetal-head-segmentation": diagnose_hc18(root),
            "kvasir-v2-8class": diagnose_kvasir_v2(root),
            "fetal-planes-classification": diagnose_fetal_planes(root),
            "gastrovision-27class": diagnose_gastrovision(root),
            "cnmc-all-vs-normal": diagnose_cnmc(root),
            "mura-study-abnormality": diagnose_mura(root),
            "pad-clinical-image": diagnose_pad_ufes(root),
            "echonet-ef-regression": diagnose_echonet(root),
            "acdc-cardiac-segmentation": diagnose_volumetric_manifest(root, "acdc-cardiac-segmentation"),
            "isles22-dwi-adc": diagnose_volumetric_manifest(root, "isles22-dwi-adc"),
            "msd-brain-tumour": diagnose_volumetric_manifest(root, "msd-brain-tumour"),
            "msd-hippocampus": diagnose_volumetric_manifest(root, "msd-hippocampus"),
            "msd-pancreas": diagnose_volumetric_manifest(root, "msd-pancreas"),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", "--output", dest="out", type=Path, default=ROOT / "artifacts/audits/v9-train-val-diagnostics-2026-11-26.json")
    args = parser.parse_args(argv)
    payload = run_diagnostics(ROOT)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
