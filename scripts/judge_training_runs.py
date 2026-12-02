"""Judge a finished training run against the acceptance criteria its protocol declared before training.

    python scripts/judge_training_runs.py <run_dir> <protocol.json> [--output verdict.json]

Each criterion is resolved to an explicit computation on the run's own execution.json (and, for 3-D runs, the
manifest it names); nothing is re-estimated from new data. A run that is not COMPLETE, or a criterion whose evidence is
missing, is reported as NOT_EVALUABLE, never as passing. The verdict is a research gate, not clinical validation, and
grants no registry entry: promotion still needs sealing, independent review and an owner decision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESAMPLES, SEED = 2000, 20261119


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bootstrap_lower(values: list[float], groups: list[str] | None = None) -> float | None:
    """Patient (or group) bootstrap 2.5th percentile of the mean."""
    if not values:
        return None
    groups = groups or [str(i) for i in range(len(values))]
    by_group: dict[str, list[float]] = {}
    for value, group in zip(values, groups):
        by_group.setdefault(group, []).append(value)
    keys = sorted(by_group)
    rng = random.Random(SEED)
    means = []
    for _ in range(RESAMPLES):
        sample = [v for _ in keys for v in by_group[keys[rng.randrange(len(keys))]]]
        means.append(sum(sample) / len(sample))
    means.sort()
    return means[int(0.025 * RESAMPLES)]


def outcome(name, value, *, at_least=None, at_most=None, lower=None, lower_at_least=None, evidence=""):
    if value is None or (lower_at_least is not None and lower is None):
        return {"criterion": name, "status": "NOT_EVALUABLE", "evidence": evidence or "required evidence missing"}
    passed = (at_least is None or value >= at_least) and (at_most is None or value <= at_most) and \
             (lower_at_least is None or lower >= lower_at_least)
    row = {"criterion": name, "status": "PASS" if passed else "FAIL", "observed": round(value, 4)}
    if at_least is not None: row["threshold_at_least"] = at_least
    if at_most is not None: row["maximum"] = at_most
    if lower_at_least is not None: row.update(ci95_lower=round(lower, 4), ci95_lower_at_least=lower_at_least)
    if evidence: row["evidence"] = evidence
    return row


# ---- 3-D volumetric runs (ml_training.volumetric_multichannel) -------------------------------------------------

def volumetric(run: dict, criteria: dict) -> list[dict]:
    manifest = json.loads(Path(run["manifest_path"]).read_text(encoding="utf-8"))
    ids = {str(label["name"]).lower(): str(label["id"]) for label in manifest["labels"]}
    test = run["held_out_test"]
    cases = test["cases"]

    def label_id(name: str) -> str | None:
        name = name.lower()
        return ids.get(name) or next((i for n, i in ids.items() if n.endswith(name) or name.endswith(n)), None)

    def positive_cases(structure):
        key = label_id(structure)
        return [c for c in cases if key and (c["classes"].get(key) or {}).get("reference_voxels", 0) > 0], key

    rows = []
    items = criteria["primary"] if isinstance(criteria["primary"], list) else [criteria["primary"]]
    for item in items + criteria.get("guards", []):
        metric = item["metric"]
        lower_req = item.get("patient_bootstrap_95ci_lower_at_least", item.get("and_patient_bootstrap_95ci_lower_at_least"))
        dice = re.match(r"^(\w+) mean case Dice( over tumour-positive test patients)?$", metric)
        zero = re.match(r"^(share of )?tumour-positive test patients with zero predicted tumour voxels$", metric)
        bias = re.match(r"^absolute mean (\w+) volume bias \(ml\)$", metric)
        if dice:
            structure = dice.group(1)
            subset, key = positive_cases(structure)
            if dice.group(2) is None and key is not None:  # all scored cases, as the trainer reports them
                info = test["metrics"]["per_structure"].get(next(n for n, i in ids.items() if i == key), {})
                ci = info.get("mean_dice_95ci") or {}
                rows.append(outcome(metric, info.get("mean_dice"), at_least=item.get("threshold"), lower=ci.get("low"),
                                    lower_at_least=lower_req, evidence=f"trainer per-structure mean over {info.get('scored_cases')} scored cases"))
            else:
                values = [c["classes"][key]["dice"] for c in subset]
                rows.append(outcome(metric, sum(values) / len(values) if values else None, at_least=item.get("threshold"),
                                    lower=bootstrap_lower(values, [c["patient_id"] for c in subset]), lower_at_least=lower_req,
                                    evidence=f"{len(values)} tumour-positive test patients; patient bootstrap {RESAMPLES}x"))
        elif zero:
            tumour = next((n for n in ids if "tumour" in n or "tumor" in n), None)
            subset, key = positive_cases(tumour or "tumour")
            missed = sum(1 for c in subset if c["classes"][key].get("predicted_voxels", 0) == 0)
            value = (missed / len(subset) if subset else None) if zero.group(1) else float(missed)
            rows.append(outcome(metric, value, at_most=item.get("maximum"),
                                evidence=f"{missed} of {len(subset)} tumour-positive patients had no predicted tumour"))
        elif bias:
            index = (test.get("clinical_indices") or {}).get(f"{bias.group(1)}_volume_ml") or {}
            rows.append(outcome(metric, abs(index["bias"]) if "bias" in index else None, at_most=item.get("maximum"),
                                evidence=f"{index.get('n_patients')} patients"))
        else:
            rows.append({"criterion": metric, "status": "NOT_EVALUABLE", "evidence": "metric phrase has no defined computation"})
    return rows


# ---- 2-D runs (ml_training.research_2d) -------------------------------------------------------------------------

def segment_2d(result: dict, criteria: dict) -> list[dict]:
    test = result["test"]
    ci = test.get("mean_dice_95ci") or {}
    primary = criteria["primary"]
    lower_req = primary.get("subject_bootstrap_95ci_lower_at_least", primary.get("wrist_bootstrap_95ci_lower_at_least"))
    rows = [outcome(primary["metric"], test.get("mean_dice"), at_least=primary["threshold"], lower=ci.get("low"),
                    lower_at_least=lower_req, evidence=f"{test.get('images')} images, {test.get('groups')} groups")]
    for guard in criteria.get("guards", []):
        minimum = re.search(r"at least (\d+) test images", guard["metric"])
        floor = int(minimum.group(1)) if minimum else 0
        strata = {k: v for k, v in (test.get("by_stratum") or {}).items() if v.get("images", 0) >= floor}
        if not strata:
            rows.append({"criterion": guard["metric"], "status": "NOT_EVALUABLE", "evidence": "no stratum met the size floor"})
        for name, info in sorted(strata.items()):
            rows.append(outcome(f"{guard['metric']} [{name}]", info.get("mean_dice"), at_least=guard["threshold"],
                                evidence=f"{info.get('images')} images, {info.get('groups')} groups"))
    return rows


def classify_2d(result: dict, criteria: dict) -> list[dict]:
    rows = []
    folds = result.get("folds") or {}
    primary = criteria["primary"]
    for fold, data in sorted(folds.items()):
        test = data.get("test") or {}
        metric = primary["metric"].lower()
        if "auroc" in metric:
            auroc = test.get("auroc") or {}
            value = auroc.get("value") if isinstance(auroc, dict) else auroc
            ci = (auroc.get("ci95") or auroc.get("95ci") or {}) if isinstance(auroc, dict) else {}
            rows.append(outcome(f"{primary['metric']} [{fold}]", value, at_least=primary["threshold"], lower=ci.get("low"),
                                lower_at_least=primary.get("patient_bootstrap_95ci_lower_at_least")))
        else:
            rows.append(outcome(f"{primary['metric']} [{fold}]", test.get("balanced_accuracy"), at_least=primary["threshold"]))
        for guard in criteria.get("guards", []):
            text = guard["metric"].lower()
            if "balanced accuracy" in text:
                rows.append(outcome(f"{guard['metric']} [{fold}]", test.get("balanced_accuracy"), at_least=guard["threshold"]))
            elif "macro-f1" in text:
                rows.append(outcome(f"{guard['metric']} [{fold}]", test.get("macro_f1"), at_least=guard["threshold"]))
            elif "sensitivity" in text:
                floor = int(re.search(r"at least (\d+) test images", text).group(1))
                for name, info in sorted((test.get("per_class") or {}).items()):
                    if info.get("status") == "NOT_EVALUABLE" or name.lower() == "normal" or info.get("test_support", 0) < floor:
                        continue
                    rows.append(outcome(f"sensitivity [{fold}] {name}", info.get("sensitivity"), at_least=guard["threshold"],
                                        evidence=f"{info.get('test_support')} test images"))
            else:
                rows.append({"criterion": guard["metric"], "status": "NOT_EVALUABLE", "evidence": "metric phrase has no defined computation"})
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run_dir", type=Path)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    execution = args.run_dir / "execution.json"
    protocol = json.loads(args.protocol.read_text(encoding="utf-8"))
    criteria = protocol["acceptance_criteria"]
    verdict = {"run": str(args.run_dir), "protocol_id": protocol.get("protocol_id"), "protocol_sha256": sha256(args.protocol),
               "scope": "PREDECLARED_RESEARCH_GATE_NOT_CLINICAL", "registry_promotion": False}
    if not execution.is_file():
        verdict.update(overall="NOT_EVALUABLE", reason="execution.json missing (run not finished)", criteria=[])
    else:
        run = json.loads(execution.read_text(encoding="utf-8"))
        verdict["execution_sha256"] = sha256(execution)
        if run.get("execution_status") != "COMPLETE":
            verdict.update(overall="NOT_EVALUABLE", reason=f"execution_status={run.get('execution_status')}", criteria=[])
        else:
            if "held_out_test" in run:
                rows = volumetric(run, criteria)
            elif "test" in (run.get("result") or {}):
                rows = segment_2d(run["result"], criteria)
            else:
                rows = classify_2d(run.get("result") or {}, criteria)
            statuses = {row["status"] for row in rows}
            overall = "NOT_EVALUABLE" if not rows or "NOT_EVALUABLE" in statuses else "FAIL" if "FAIL" in statuses else "PASS"
            verdict.update(overall=overall if overall != "FAIL" else "FAILED_DECLARED_TARGET", criteria=rows)
    text = json.dumps(verdict, indent=2) + "\n"
    if args.output:
        if args.output.exists():
            raise SystemExit("Verdicts are write-once; choose a new output path.")
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
