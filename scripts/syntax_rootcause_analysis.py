"""SYNTAX stage 1 root-cause evidence on the SELECT half (secondary descriptive; the confirm half is never read).

    python scripts/syntax_rootcause_analysis.py [--out result.json]

From each finished arm's saved select-half predictions and the cached reference masks (both 512 x 512, the native
size, so no resampling is involved), it separates two failure kinds for every segment:

- detection (vessel) errors: reference pixels of the segment predicted as background;
- labelling (branch-identity) errors: reference pixels predicted as foreground but as another segment.

For the rare target segments it also reports which segments absorb their pixels, the structures' size, and how
fragmented the predictions are (8-connected components). Descriptive only; it changes no registered rule.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
ARMS_ROOT = ROOT / "artifacts/development/syntax-imbalance-v1"
SEED = 20261122
RARE = ("10", "16c", "10a", "12b", "14a", "16a", "16b", "9a")


def _pairs(arm: str):
    run = ARMS_ROOT / f"{arm}-s{SEED}" / "run"
    names = json.loads((run / "report.json").read_text(encoding="utf-8"))["classes"]
    for path in sorted((run / "validation-masks").glob("*.png")):
        reference = run / "mask-cache" / f"val_{path.stem}.png"
        with Image.open(path) as p, Image.open(reference) as r:
            yield names, np.asarray(p, dtype=np.uint8), np.asarray(r, dtype=np.uint8)


def analyse(arm: str) -> dict:
    per: dict[str, dict[str, Any]] = {}
    sizes: dict[str, list[int]] = {}
    components: dict[str, list[int]] = {}
    for names, pred, ref in _pairs(arm):
        for k, name in enumerate(names, start=1):
            mask = ref == k
            if mask.any():
                row = per.setdefault(name, {"reference_pixels": 0, "correct": 0, "background": 0, "other": Counter()})
                hit = pred[mask]
                row["reference_pixels"] += int(mask.sum())
                row["correct"] += int((hit == k).sum())
                row["background"] += int((hit == 0).sum())
                for label, count in zip(*np.unique(hit[(hit != k) & (hit != 0)], return_counts=True)):
                    row["other"][names[int(label) - 1]] += int(count)
                if name in RARE:
                    sizes.setdefault(name, []).append(int(mask.sum()))
            if name in RARE and (pred == k).any():
                labelled, count = ndimage.label(pred == k, structure=np.ones((3, 3), dtype=int))
                components.setdefault(name, []).append(count)
    out = {}
    for name, row in per.items():
        n = row["reference_pixels"]
        out[name] = {"reference_pixels": n, "correct_share": row["correct"] / n, "missed_as_background_share": row["background"] / n,
                     "labelled_as_other_segment_share": sum(row["other"].values()) / n,
                     "top_other_segments": [[s, round(c / n, 3)] for s, c in row["other"].most_common(3)]}
        if name in RARE:
            s = sizes.get(name, [])
            out[name].update(reference_pixels_per_image={"images": len(s), "median": float(np.median(s)) if s else None,
                                                         "min": min(s) if s else None, "max": max(s) if s else None},
                             predicted_components_per_predicted_image=(float(np.median(components[name]))
                                                                       if components.get(name) else None))
    total = sum(v["reference_pixels"] for v in out.values())
    overall = {key: sum(v[key] * v["reference_pixels"] for v in out.values()) / total
               for key in ("correct_share", "missed_as_background_share", "labelled_as_other_segment_share")}
    return {"arm": arm, "overall_foreground_pixels": overall, "segments": out}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--arms", nargs="+", default=["A0", "A1", "A2", "A3"])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    result = {"analysis": "SECONDARY_DESCRIPTIVE_ROOT_CAUSE", "half": "select", "confirm_half": "NOT_OPENED",
              "arms": [analyse(a) for a in args.arms]}
    text = json.dumps(result, indent=2)
    if args.out:
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
