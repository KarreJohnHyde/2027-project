"""Prepare the Marzola et al. 2021 transverse muscle ultrasound dataset (Mendeley 10.17632/3jykz7wz8d.1, CC BY 4.0).

Extracts only the original image/mask folders (never the bundled code, weights or preprocessed copies), checks every
pair, and writes a subject-disjoint train/val/test samples.csv for `ml_training.research_2d segment`.

Subject grouping is deliberately conservative: an anonymised subject id is kept in one partition across all three
muscles and both conditions, because the publisher's own split separates muscle+subject, not subject (ids recur
across its train and test folders with different muscles).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
import re
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import numpy as np
from PIL import Image

ROOT = "Polito-Radboud-DeepLearningUS/"
PAIR = re.compile(r"^" + re.escape(ROOT) + r"(BB|GM|TA)/(Healthy|Pathological)/(Images|Masks)/anon_(\d+)_(\d+)\.png$")
KEEP_DOCS = {ROOT + "readme.txt", ROOT + "BB/characteristics.xlsx", ROOT + "GM/characteristics.xlsx", ROOT + "TA/characteristics.xlsx"}
MUSCLES = {"BB": "biceps brachii", "GM": "gastrocnemius medialis", "TA": "tibialis anterior"}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_target(base: Path, member: str) -> Path:
    parts = PurePosixPath(member).parts
    if member.startswith(("/", "\\")) or ".." in parts or any(":" in part for part in parts):
        raise SystemExit(f"UNSAFE_ARCHIVE_PATH {member}")
    target = (base / Path(*parts)).resolve()
    if base.resolve() not in target.parents:
        raise SystemExit(f"UNSAFE_ARCHIVE_PATH {member}")
    return target


def extract(archive: Path, destination: Path) -> int:
    if destination.exists() and any(destination.iterdir()):
        raise SystemExit(f"Destination {destination} is not empty; earlier extractions are never overwritten.")
    destination.mkdir(parents=True, exist_ok=True)
    written = 0
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir() or not (PAIR.match(info.filename) or info.filename in KEEP_DOCS):
                continue
            target = safe_target(destination, info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as source, target.open("wb") as sink:
                while block := source.read(1 << 20):
                    sink.write(block)
            written += 1
    return written


def split_subjects(subjects: dict[str, set], seed: int, val: float, test: float) -> dict[str, str]:
    """Shuffle subjects within two strata (any pathological image or not) and cut 70/15/15 in each."""
    assignment = {}
    rng = random.Random(seed)
    for has_pathology in (True, False):
        members = sorted(s for s, conditions in subjects.items() if ("Pathological" in conditions) == has_pathology)
        rng.shuffle(members)
        n_test, n_val = round(len(members) * test), round(len(members) * val)
        for index, subject in enumerate(members):
            assignment[subject] = "test" if index < n_test else "val" if index < n_test + n_val else "train"
    return assignment


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--extract-to", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--val-fraction", type=float, default=0.15)
    parser.add_argument("--test-fraction", type=float, default=0.15)
    args = parser.parse_args(argv)

    archive_sha = sha256(args.archive)
    if archive_sha != args.expected_sha256:
        raise SystemExit(f"ARCHIVE_SHA256_MISMATCH {archive_sha}")
    if (args.output_dir / "samples.csv").exists():
        raise SystemExit("samples.csv already exists; a prepared split is never overwritten.")
    written = extract(args.archive, args.extract_to)

    base = args.extract_to.resolve()
    pairs, problems, colour_images, empty_masks = [], Counter(), 0, 0
    for image in sorted(base.glob("Polito-Radboud-DeepLearningUS/*/*/Images/*.png")):
        muscle, condition = image.parts[-4], image.parts[-3]
        mask = image.parent.parent / "Masks" / image.name
        if not mask.is_file():
            problems["missing_mask"] += 1
            continue
        with Image.open(image) as picture, Image.open(mask) as target:
            if picture.size != target.size:
                problems["size_mismatch"] += 1
                continue
            if picture.mode == "RGB":
                channels = np.asarray(picture, dtype=np.int16)
                colour_images += int(np.abs(channels[..., 0] - channels[..., 1]).max() > 8 or np.abs(channels[..., 1] - channels[..., 2]).max() > 8)
            foreground = int((np.asarray(target.convert("L")) > 0).sum())
        if foreground == 0:
            # An empty reference mask would score Dice 1.0 for an empty prediction; such images are excluded and counted.
            empty_masks += 1
            continue
        subject = image.stem.split("_")[1]
        pairs.append({"path": str(image), "mask_path": str(mask), "group_id": f"subject_{subject}", "stratum": f"{muscle}-{condition}",
                      "muscle": muscle, "condition": condition})

    subjects = defaultdict(set)
    for row in pairs:
        subjects[row["group_id"]].add(row["condition"])
    assignment = split_subjects(subjects, args.seed, args.val_fraction, args.test_fraction)
    for row in pairs:
        row["split"] = assignment[row["group_id"]]
    groups_by_split = defaultdict(set)
    for row in pairs:
        groups_by_split[row["split"]].add(row["group_id"])
    leaked = sum(len(groups_by_split[a] & groups_by_split[b]) for a, b in (("train", "val"), ("train", "test"), ("val", "test")))
    if leaked:
        raise SystemExit(f"GROUP_LEAKAGE {leaked}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    fields = ["path", "mask_path", "split", "group_id", "stratum", "muscle", "condition"]
    with (args.output_dir / "samples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({key: row[key] for key in fields} for row in pairs)
    summary = {
        "dataset_id": "muscle-ultrasound-marzola-2021",
        "source": "Mendeley Data DOI 10.17632/3jykz7wz8d.1; Marzola F, van Alfen N, Doorduin J, Meiburger KM. Comput Biol Med 2021;104623. doi:10.1016/j.compbiomed.2021.104623",
        "licence": "CC BY 4.0 (Mendeley record); readme: open access, MIT licence on shared code; citation required",
        "archive": str(args.archive), "archive_sha256": archive_sha, "files_extracted": written,
        "excluded_from_extraction": "bundled Python/MATLAB code, .pth weights, the publisher's preprocessed MuscleCNN copies and Results outputs",
        "pairs": len(pairs), "problems": dict(problems), "empty_masks_excluded": empty_masks, "rgb_images_with_colour": colour_images,
        "muscles": MUSCLES, "subjects": len(subjects),
        "subjects_with_pathological_and_healthy_images": sum(len(v) > 1 for v in subjects.values()),
        "split_rule": f"subject-disjoint across all muscles and conditions; stratified by whether a subject has any pathological image; seed {args.seed}; val {args.val_fraction}, test {args.test_fraction}",
        "publisher_split_not_used": "Segmentation_models/data/MuscleCNN separates muscle+subject, so 76 subject ids occur in both its train and test folders; its images are preprocessed copies, not the originals",
        "per_split": dict(Counter(row["split"] for row in pairs)),
        "subjects_per_split": {split: len(groups) for split, groups in sorted(groups_by_split.items())},
        "per_split_per_stratum": {split: dict(sorted(Counter(r["stratum"] for r in pairs if r["split"] == split).items())) for split in ("train", "val", "test")},
        "subjects_in_more_than_one_split": leaked,
        "seed": args.seed,
        "script_sha256": sha256(Path(__file__)),
    }
    (args.output_dir / "preparation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({key: summary[key] for key in ("pairs", "problems", "empty_masks_excluded", "rgb_images_with_colour", "subjects", "per_split", "subjects_per_split")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
