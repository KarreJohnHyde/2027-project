"""ARCADE stenosis split-independence audit and a versioned development-split amendment (Option A).

Option A (owner-approved 2 Dec 2026, conditional): keep every training image; drop from validation every image
whose duplicate component reaches another split; leave the already-evaluated test split out of the development
manifest entirely. The canonical manifest is never modified.

Duplicate relations (the union defines components; each threshold is a MedTwin choice, set before results):
- R1 the canonical manifest's group_id (transitive dHash components from manifest construction);
- R2 identical file bytes (SHA-256);
- R3 identical decoded pixels (8-bit grayscale);
- R4 DCT perceptual hash within PHASH_MAX bits, under any of the 8 flips/rotations (augmented derivatives);
- R5 structural correlation >= NCC_MIN of the band-pass filtered central 80 % (vessel scale), maximised over the
  8 flips/rotations, computed for every pair. Cine frames shifted by motion are only partly caught.
ARCADE releases no patient, study, sequence or acquisition-date identifiers (all checked fields are empty), so
patient-level independence cannot be verified by this or any split; results stay development estimates.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.fft import dctn
from scipy.ndimage import gaussian_filter

PHASH_MAX = 6
NCC_MIN = 0.35
NCC_SIZE = 128
MIN_VAL_IMAGE_FRACTION = 0.90
MIN_VAL_BOX_FRACTION = 0.90
MIN_SIZE_CLASS_FRACTION = 0.80
IDENTIFIER_FIELDS = ("patient_id", "study_id", "series_id", "session_id", "subject_cluster", "date_captured")
SCHEMA = "medtwin.arcade-split-amendment.v1"


def sha256_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def read_rows(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _dihedral(array: np.ndarray):
    for k in range(8):
        turned = np.rot90(array, k % 4)
        yield turned[:, ::-1] if k >= 4 else turned


def image_signature(path: Path) -> dict:
    gray = Image.open(path).convert("L")
    pixels = np.asarray(gray, dtype=np.uint8)
    small = np.asarray(gray.resize((32, 32), Image.LANCZOS), dtype=np.float32)
    phashes = []
    for view in _dihedral(small):
        coefficients = dctn(np.ascontiguousarray(view), norm="ortho")[:8, :8].ravel()
        phashes.append(np.packbits(coefficients > np.median(coefficients[1:])))
    w, h = gray.size
    crop = gray.crop((int(w * .1), int(h * .1), int(w * .9), int(h * .9))).resize((NCC_SIZE, NCC_SIZE), Image.LANCZOS)
    band = np.asarray(crop, dtype=np.float32)
    band = gaussian_filter(band, 1) - gaussian_filter(band, 5)
    views = []
    for view in _dihedral(band):
        v = (view - view.mean()) / (view.std() + 1e-6)
        views.append((v.ravel() / v.size ** 0.5).astype(np.float32))
    return {"bytes_sha256": sha256_file(path),
            "pixel_sha256": hashlib.sha256(pixels.tobytes() + str(pixels.shape).encode()).hexdigest(),
            "phash": np.stack(phashes), "band": np.stack(views)}


class Components:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def union(self, i: int, j: int) -> None:
        self.parent[self.find(i)] = self.find(j)


def relations(rows: list[dict], signatures: list[dict]) -> dict[str, list[tuple[int, int]]]:
    n = len(rows)
    found: dict[str, list[tuple[int, int]]] = {"R1_group_id": [], "R2_bytes": [], "R3_pixels": [], "R4_phash": [], "R5_structure": []}
    for key, name in (("group_id", "R1_group_id"), ("bytes_sha256", "R2_bytes"), ("pixel_sha256", "R3_pixels")):
        members = defaultdict(list)
        for i in range(n):
            members[rows[i][key] if key == "group_id" else signatures[i][key]].append(i)
        found[name] = [(m[0], j) for m in members.values() for j in m[1:]]
    popcount = np.unpackbits(np.arange(256, dtype=np.uint8)[:, None], axis=1).sum(1)
    base = np.stack([s["phash"][0] for s in signatures])
    distance = np.full((n, n), 64, np.int16)
    for k in range(8):
        other = np.stack([s["phash"][k] for s in signatures])
        distance = np.minimum(distance, popcount[base[:, None, :] ^ other[None, :, :]].sum(-1))
    best = np.full((n, n), -1.0, np.float32)
    first = np.stack([s["band"][0] for s in signatures])
    for k in range(8):
        best = np.maximum(best, first @ np.stack([s["band"][k] for s in signatures]).T)
    upper = np.triu(np.ones((n, n), bool), 1)
    found["R4_phash"] = [tuple(map(int, p)) for p in np.argwhere(upper & ((distance <= PHASH_MAX) | (distance.T <= PHASH_MAX)))]
    found["R5_structure"] = [tuple(map(int, p)) for p in np.argwhere(upper & ((best >= NCC_MIN) | (best.T >= NCC_MIN)))]
    return found


def _size_class(area: float) -> str:
    return "small" if area < 32 ** 2 else "medium" if area < 96 ** 2 else "large"


def development_boxes(rows: list[dict]) -> dict[str, list[float]]:
    """Box areas for train/val rows only; the test annotation file is never opened."""
    by_file = defaultdict(list)
    for row in rows:
        if row["split"] not in {"train", "val"}:
            raise ValueError("ONLY_DEVELOPMENT_ANNOTATIONS_MAY_BE_READ")
        by_file[row["annotation_file"]].append(row)
    areas: dict[str, list[float]] = {}
    for annotation_file, members in by_file.items():
        data = json.loads(Path(annotation_file).read_text(encoding="utf-8"))
        per_image = defaultdict(list)
        for annotation in data["annotations"]:
            per_image[str(annotation["image_id"])].append(float(annotation["bbox"][2]) * float(annotation["bbox"][3]))
        for image in data["images"]:
            if any(image.get(field) not in (None, "", 0) for field in IDENTIFIER_FIELDS):
                raise ValueError("UNEXPECTED_IDENTIFIER_FIELD_PRESENT_REVIEW_REQUIRED")
        for row in members:
            areas[row["entry"]] = per_image.get(str(row["image_id"]), [])
    return areas


def distribution(rows: list[dict], areas: dict[str, list[float]]) -> dict:
    boxes = [a for row in rows for a in areas[row["entry"]]]
    return {"images": len(rows), "lesion_positive_images": sum(bool(areas[row["entry"]]) for row in rows),
            "stenosis_boxes": len(boxes), "boxes_by_size": dict(Counter(_size_class(a) for a in boxes)),
            "boxes_per_image": dict(sorted(Counter(len(areas[row["entry"]]) for row in rows).items()))}


def coverage(before: dict, after: dict) -> dict:
    checks = {"images": after["images"] >= MIN_VAL_IMAGE_FRACTION * before["images"],
              "stenosis_boxes": after["stenosis_boxes"] >= MIN_VAL_BOX_FRACTION * before["stenosis_boxes"]}
    for size, count in before["boxes_by_size"].items():
        if count >= 10:
            checks[f"size_{size}"] = after["boxes_by_size"].get(size, 0) >= MIN_SIZE_CLASS_FRACTION * count
    return {"criteria": {"min_val_image_fraction": MIN_VAL_IMAGE_FRACTION, "min_val_box_fraction": MIN_VAL_BOX_FRACTION,
                         "min_size_class_fraction": MIN_SIZE_CLASS_FRACTION}, "checks": checks, "passed": all(checks.values())}


def audit(manifest: Path, output_manifest: Path, record_path: Path) -> dict:
    rows = read_rows(manifest)
    fields = list(rows[0])
    signatures = [image_signature(Path(row["path"])) for row in rows]
    found = relations(rows, signatures)
    components = Components(len(rows))
    for pairs in found.values():
        for i, j in pairs:
            components.union(i, j)
    splits_of = defaultdict(set)
    for i, row in enumerate(rows):
        splits_of[components.find(i)].add(row["split"])
    excluded, kept = [], []
    for i, row in enumerate(rows):
        reach = sorted(splits_of[components.find(i)] - {row["split"]})
        if row["split"] == "val" and reach:
            linked = sorted({name for name, pairs in found.items() for a, b in pairs if i in (a, b)
                             and rows[b if a == i else a]["split"] != "val"})
            excluded.append({"entry": row["entry"], "reaches": reach, "relations": linked})
        elif row["split"] in {"train", "val"}:
            kept.append(dict(row, audit_component=str(components.find(i))))
    development = [row for row in rows if row["split"] in {"train", "val"}]
    areas = development_boxes(development)
    val_before = [row for row in development if row["split"] == "val"]
    val_after = [row for row in kept if row["split"] == "val"]
    before = {"train": distribution([r for r in development if r["split"] == "train"], areas), "val": distribution(val_before, areas)}
    after = {"train": distribution([r for r in kept if r["split"] == "train"], areas), "val": distribution(val_after, areas)}
    verdict = coverage(before["val"], after["val"])
    cross = Counter(tuple(sorted(s)) for s in splits_of.values() if len(s) > 1)
    with output_manifest.open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields + ["audit_component"])
        writer.writeheader(); writer.writerows(kept)
    record = {"schema_version": SCHEMA, "status": "PASSED" if verdict["passed"] else "OPTION_A_INSUFFICIENT_VALIDATION_COVERAGE",
              "canonical_manifest": str(manifest.resolve()), "canonical_manifest_sha256": sha256_file(manifest),
              "amended_manifest": str(output_manifest.resolve()), "amended_manifest_sha256": sha256_file(output_manifest),
              "rule": "Option A: all train kept; val images whose component reaches another split excluded; test split left out of the development manifest (already evaluated, not an independent final test)",
              "thresholds": {"phash_max_bits": PHASH_MAX, "structure_ncc_min": NCC_MIN, "ncc_size_px": NCC_SIZE, "dihedral_transforms": 8},
              "relation_pair_counts": {name: len(pairs) for name, pairs in found.items()},
              "cross_split_components": {"+".join(k): v for k, v in sorted(cross.items())},
              "identifier_fields_checked": list(IDENTIFIER_FIELDS), "patient_or_study_identifiers_available": False,
              "excluded_validation": excluded, "excluded_test_rows": sum(r["split"] == "test" for r in rows),
              "distribution_before": before, "distribution_after": after, "validation_coverage": verdict,
              "test_annotations_opened": False, "source_code_sha256": sha256_file(Path(__file__)),
              "limitations": ["No patient, study, sequence or date identifiers exist in ARCADE, so patient-level independence is unverifiable.",
                              "Stenosis boxes carry no coronary-segment label, so per-segment coverage cannot be reported for this task.",
                              "Translated or zoomed cine frames are only partly detected by the structural relation."]}
    with record_path.open("x", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2); handle.write("\n")
    return record


def load_amendment(record_path: Path, canonical_manifest: Path) -> tuple[Path, list[dict], dict]:
    """Verify an amendment before training: bound to the canonical manifest, strict subset, no test rows, train intact."""
    record = json.loads(Path(record_path).read_text(encoding="utf-8"))
    if record.get("schema_version") != SCHEMA or record.get("status") != "PASSED":
        raise ValueError("PASSED_SPLIT_AMENDMENT_REQUIRED")
    if Path(record["canonical_manifest"]).resolve() != Path(canonical_manifest).resolve() or record["canonical_manifest_sha256"] != sha256_file(canonical_manifest):
        raise ValueError("SPLIT_AMENDMENT_NOT_BOUND_TO_CANONICAL_MANIFEST")
    amended = Path(record["amended_manifest"])
    if sha256_file(amended) != record["amended_manifest_sha256"]:
        raise ValueError("AMENDED_MANIFEST_CHANGED")
    canonical = {row["entry"]: row for row in read_rows(canonical_manifest)}
    rows = read_rows(amended)
    for row in rows:
        source = canonical.get(row["entry"])
        if row["split"] not in {"train", "val"} or source is None or any(row[k] != v for k, v in source.items()):
            raise ValueError("AMENDED_ROW_NOT_AN_UNCHANGED_CANONICAL_DEVELOPMENT_ROW")
    kept = {row["entry"] for row in rows}
    excluded = {item["entry"] for item in record["excluded_validation"]}
    if len(kept) != len(rows) or kept & excluded:
        raise ValueError("AMENDMENT_ENTRIES_INCONSISTENT")
    expected = {entry for entry, row in canonical.items() if row["split"] in {"train", "val"}}
    if kept | excluded != expected or any(canonical[e]["split"] != "val" for e in excluded):
        raise ValueError("AMENDMENT_MUST_KEEP_ALL_TRAIN_AND_EXCLUDE_ONLY_VALIDATION")
    return amended, rows, {"record": str(Path(record_path).resolve()), "record_sha256": sha256_file(record_path),
                           "excluded_validation": len(excluded), "status": record["status"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-manifest", type=Path, required=True)
    parser.add_argument("--record", type=Path, required=True)
    args = parser.parse_args(argv)
    record = audit(args.manifest, args.output_manifest, args.record)
    print(json.dumps({"status": record["status"], "excluded_validation": len(record["excluded_validation"]),
                      "relation_pair_counts": record["relation_pair_counts"], "cross_split_components": record["cross_split_components"],
                      "validation_coverage": record["validation_coverage"]["checks"]}))
    return 0 if record["status"] == "PASSED" else 1


if __name__ == "__main__":
    raise SystemExit(main())
