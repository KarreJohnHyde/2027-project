"""Prepare BiElast-CTS (Zenodo 10.5281/zenodo.20271226, CC BY 4.0): median-nerve B-mode ultrasound with radiologist masks.

Extracts only the B-mode images, the masks and the feature spreadsheet. The 'FusedB'/'FusedE' files are the image
multiplied by the mask (they contain the label) and the MATLAB scripts are not data, so neither is extracted.
Writes a wrist-level train/val/test samples.csv for `ml_training.research_2d segment`.

The release has no patient identifier or side, so both wrists of one person may fall in different partitions; exact
duplicate images across wrists are detected and merged into one group so they can never straddle a split.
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

MEMBER = re.compile(r"^Final/(CTS|Control)/(\d+) (B-mode|Mask)\.bmp$")
KEEP = {"Final/Fetures.xlsx"}


def digest(path: Path, algorithm: str) -> str:
    h = hashlib.new(algorithm)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def safe_target(base: Path, member: str) -> Path:
    parts = PurePosixPath(member).parts
    if member.startswith(("/", "\\")) or ".." in parts or any(":" in part for part in parts):
        raise SystemExit(f"UNSAFE_ARCHIVE_PATH {member}")
    target = (base / Path(*parts)).resolve()
    if base.resolve() not in target.parents:
        raise SystemExit(f"UNSAFE_ARCHIVE_PATH {member}")
    return target


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--expected-md5", required=True, help="Checksum published on the Zenodo record.")
    parser.add_argument("--extract-to", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=20261119)
    parser.add_argument("--val-fraction", type=float, default=0.2)
    parser.add_argument("--test-fraction", type=float, default=0.2)
    args = parser.parse_args(argv)

    md5 = digest(args.archive, "md5")
    if md5 != args.expected_md5:
        raise SystemExit(f"ARCHIVE_MD5_MISMATCH {md5}")
    if (args.output_dir / "samples.csv").exists():
        raise SystemExit("samples.csv already exists; a prepared split is never overwritten.")
    if args.extract_to.exists() and any(args.extract_to.iterdir()):
        raise SystemExit(f"Destination {args.extract_to} is not empty; earlier extractions are never overwritten.")
    args.extract_to.mkdir(parents=True, exist_ok=True)
    written = 0
    with zipfile.ZipFile(args.archive) as zf:
        for info in zf.infolist():
            if info.is_dir() or not (MEMBER.match(info.filename) or info.filename in KEEP):
                continue
            target = safe_target(args.extract_to, info.filename)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(zf.read(info))
            written += 1

    base = args.extract_to.resolve() / "Final"
    rows, problems, image_hash = [], Counter(), {}
    foreground_share = []
    for group in ("Control", "CTS"):
        for image in sorted((base / group).glob("* B-mode.bmp"), key=lambda p: int(p.name.split(" ")[0])):
            number = int(image.name.split(" ")[0])
            mask = image.with_name(f"{number} Mask.bmp")
            if not mask.is_file():
                problems["missing_mask"] += 1
                continue
            with Image.open(image) as picture, Image.open(mask) as target:
                if picture.size != target.size:
                    problems["size_mismatch"] += 1
                    continue
                values = np.asarray(target.convert("L"))
                size = picture.size
            foreground = int((values > 0).sum())
            if foreground == 0:
                problems["empty_mask"] += 1
                continue
            foreground_share.append(foreground / values.size)
            wrist = f"{group}_{number:03d}"
            image_hash.setdefault(digest(image, "sha256"), []).append(wrist)
            rows.append({"path": str(image), "mask_path": str(mask), "wrist": wrist, "stratum": group, "width": size[0], "height": size[1]})

    # Exact duplicate images across wrists share one group, so they can never sit on both sides of a split.
    duplicates = [w for w in image_hash.values() if len(w) > 1]
    group_of = {w: w for row in rows for w in [row["wrist"]]}
    for members in duplicates:
        for w in members:
            group_of[w] = members[0]
    for row in rows:
        row["group_id"] = group_of[row["wrist"]]

    rng = random.Random(args.seed)
    assignment = {}
    for stratum in ("Control", "CTS"):
        groups = sorted({r["group_id"] for r in rows if r["stratum"] == stratum})
        rng.shuffle(groups)
        n_test, n_val = round(len(groups) * args.test_fraction), round(len(groups) * args.val_fraction)
        for index, g in enumerate(groups):
            assignment[g] = "test" if index < n_test else "val" if index < n_test + n_val else "train"
    for row in rows:
        row["split"] = assignment[row["group_id"]]
    by_split = defaultdict(set)
    for row in rows:
        by_split[row["split"]].add(row["group_id"])
    leaked = sum(len(by_split[a] & by_split[b]) for a, b in (("train", "val"), ("train", "test"), ("val", "test")))
    if leaked:
        raise SystemExit(f"GROUP_LEAKAGE {leaked}")

    args.output_dir.mkdir(parents=True, exist_ok=True)
    fields = ["path", "mask_path", "split", "group_id", "stratum", "wrist", "width", "height"]
    with (args.output_dir / "samples.csv").open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows({k: r[k] for k in fields} for r in rows)
    share = np.array(foreground_share)
    summary = {
        "dataset_id": "bielast-cts-median-nerve",
        "source": "Zenodo record 20271226 (doi:10.5281/zenodo.20271226); Mohebbi A, Mohebbi S, Mohammadi A, Research Square preprint doi:10.21203/rs.3.rs-9750461/v1 (not peer reviewed)",
        "licence": "CC BY 4.0 (Zenodo record metadata), open access; citation required",
        "archive": str(args.archive), "archive_md5": md5, "archive_sha256": digest(args.archive, "sha256"), "files_extracted": written,
        "not_extracted": "FusedB/FusedE (image x mask: contain the label), elastograms, MATLAB scripts",
        "wrists": len(rows), "problems": dict(problems),
        "exact_duplicate_image_groups": duplicates,
        "image_sizes": dict(Counter(f"{r['width']}x{r['height']}" for r in rows).most_common(10)),
        "mask_foreground_share_of_image": {"min": float(share.min()), "median": float(np.median(share)), "max": float(share.max())},
        "split_rule": f"wrist-level, stratified Control/CTS, seed {args.seed}, val {args.val_fraction}, test {args.test_fraction}",
        "known_limitation": "No patient identifier or side is published, so the two wrists of one person can fall in different partitions.",
        "per_split": dict(Counter(r["split"] for r in rows)),
        "per_split_per_stratum": {s: dict(Counter(r["stratum"] for r in rows if r["split"] == s)) for s in ("train", "val", "test")},
        "script_sha256": digest(Path(__file__), "sha256"),
    }
    (args.output_dir / "preparation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("wrists", "problems", "exact_duplicate_image_groups", "image_sizes", "mask_foreground_share_of_image", "per_split", "per_split_per_stratum")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
