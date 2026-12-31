"""Rebuild a registered checkpoint from the code and data that made it, and compare every parameter.

A clean commit hash or a framework name does not show where a checkpoint's parameters came from. A rebuild does: the
historical code, read from git and started from new parameters, must give the registered checkpoint with a difference of
exactly zero. A receipt is written only then. Training and validation rows are used as in the original run; the held-out
test rows are never predicted, scored or fitted.

  python scripts/reproduce_checkpoint_lineage.py tabular  --model ID --commit SHA
  python scripts/reproduce_checkpoint_lineage.py survival --model ID --commit SHA
  python scripts/reproduce_checkpoint_lineage.py replay   --model ID --commit SHA --workdir SCRATCH   (CPU, long)

`replay` repeats a seeded CPU run of ml_training.volumetric_multichannel with its recorded resume points and stops after
the selected epoch, before the code that evaluates the test split. Everything it writes stays under --workdir.
Receipts go to rights_registry/weight_lineage/reproduction/ and feed
`scripts/open_resource_audit.py record-from-scratch --reproduction`.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import tarfile
import types
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import numpy as np

RECEIPTS = Path("rights_registry/weight_lineage/reproduction")


@dataclass
class Comparison:
    parameters_compared: int = 0
    max_absolute_difference: float = 0.0
    parameters_differing: list[str] = field(default_factory=list)
    settings_differing: list[str] = field(default_factory=list)

    @property
    def identical(self) -> bool:
        return self.parameters_compared > 0 and not self.parameters_differing


@dataclass
class Rebuilt:
    checkpoint: dict[str, Any]
    facts: dict[str, Any]


def _leaves(value: Any, name: str = "", setting: bool = False, seen: set[int] | None = None) -> Iterator[tuple[str, bool, Any]]:
    """(name, is a constructor setting, numeric array or text) for everything a fitted object holds."""
    seen = set() if seen is None else seen
    if value is None or isinstance(value, (type, types.FunctionType, types.BuiltinFunctionType, np.dtype, np.random.Generator)):
        return
    if isinstance(value, (str, bytes)):
        yield name, setting, str(value)
        return
    if hasattr(value, "detach"):  # torch tensor
        value = value.detach().cpu().numpy()
    if isinstance(value, (bool, int, float, np.generic)):
        yield name, setting, np.asarray(value)
        return
    if isinstance(value, np.ndarray):
        if value.dtype.names:
            for column in value.dtype.names:
                yield f"{name}.{column}", setting, value[column]
        elif value.dtype == object:
            yield f"{name}.shape", setting, str(value.shape)
            for index, item in enumerate(value.ravel()):
                yield from _leaves(item, f"{name}[{index}]", setting, seen)
        else:
            yield name, setting, value
        return
    if id(value) in seen:
        return
    seen.add(id(value))
    if isinstance(value, dict):
        for key, item in value.items():
            yield from _leaves(item, f"{name}.{key}", setting, seen)
    elif isinstance(value, (list, tuple, set)):
        for index, item in enumerate(sorted(value, key=repr) if isinstance(value, set) else value):
            yield from _leaves(item, f"{name}[{index}]", setting, seen)
    elif hasattr(value, "__dict__"):
        own = set(value.get_params(deep=False)) if hasattr(value, "get_params") else set()
        yield f"{name}.type", False, type(value).__name__
        for key, item in vars(value).items():
            yield from _leaves(item, f"{name}.{key}", key in own and not hasattr(item, "fit"), seen)


def _difference(left: Any, right: Any) -> float:
    """0.0 only when both hold the same values; matching NaN markers are equal."""
    if isinstance(left, str) or isinstance(right, str):
        return 0.0 if isinstance(left, str) and isinstance(right, str) and left == right else float("inf")
    if left.shape != right.shape:
        return float("inf")
    if left.dtype.kind not in "fiub" or right.dtype.kind not in "fiub":
        return 0.0 if np.array_equal(left, right) else float("inf")
    left, right = left.astype(np.float64), right.astype(np.float64)
    same = (left == right) | (np.isnan(left) & np.isnan(right))
    if same.all():
        return 0.0
    gap = np.abs(left - right)[~same]
    return float("inf") if np.isnan(gap).any() else float(gap.max())


def compare(registered: dict[str, Any], rebuilt: dict[str, Any]) -> Comparison:
    left = {name: (setting, value) for name, setting, value in _leaves(registered)}
    right = {name: (setting, value) for name, setting, value in _leaves(rebuilt)}
    result = Comparison()
    for name in sorted(left.keys() | right.keys()):
        present = left.get(name) or right.get(name)
        gap = _difference(left[name][1], right[name][1]) if name in left and name in right else float("inf")
        if present[0]:  # constructor arguments shape the fit; a difference is reported, the learned values decide
            if gap:
                result.settings_differing.append(name)
            continue
        result.parameters_compared += 1
        if gap:
            result.parameters_differing.append(name)
            result.max_absolute_difference = max(result.max_absolute_difference, gap)
    return result


def _cohort(module: Any, model_id: str) -> tuple[str, dict]:
    for name, spec in module.COHORTS.items():
        if spec["model_id"] == model_id:
            return name, spec
    raise SystemExit(f"NO_COHORT_FOR:{model_id}")


def rebuild_tabular(module: Any, model_id: str) -> Rebuilt:
    """The fitting part of the historical `train_cohort`: candidates, selection, Platt scaling and threshold."""
    import pandas as pd
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score

    _, spec = _cohort(module, model_id)
    features, y, groups, target = spec["load"]()
    groups = groups.astype(str)
    if hasattr(module, "merge_duplicate_records"):
        groups = module.merge_duplicate_records(features, y, groups)
    parts = module.split(y, groups)
    train, val = parts == "train", parts == "val"
    validation, fitted = {}, {}
    for name, pipeline in module.candidates(features).items():
        pipeline.fit(features[train], y[train])
        validation[name] = float(roc_auc_score(y[val], pipeline.predict_proba(features[val])[:, 1]))
        fitted[name] = pipeline
    best = max(validation, key=lambda key: (round(validation[key], 6), key.startswith("logistic")))
    raw = fitted[best].predict_proba(features[val])[:, 1]
    platt = LogisticRegression(C=1e6, max_iter=5000).fit(module._logit(raw).reshape(-1, 1), y[val])
    calibrated = platt.predict_proba(module._logit(raw).reshape(-1, 1))[:, 1]
    youden = [(np.mean(calibrated[y[val] == 1] >= t) + np.mean(calibrated[y[val] == 0] < t) - 1, t) for t in np.unique(calibrated)]
    version = hashlib.sha256(pd.util.hash_pandas_object(pd.concat([features, y], axis=1), index=False).values.tobytes()).hexdigest()
    return Rebuilt(
        {"kind": "tabular_binary_classifier", "pipeline": fitted[best], "platt": platt, "threshold": float(max(youden)[1]),
         "features": list(features.columns), "target": target, "selected": best},
        {"dataset_version": version, "validation_auroc": validation, "rows_fitted": {"train": int(train.sum()), "val": int(val.sum())}})


def rebuild_survival(module: Any, model_id: str) -> Rebuilt:
    """The fitting part of the historical `ml_training.survival` main: standardisation, penalty, Cox fit and baseline."""
    name, spec = _cohort(module, model_id)
    raw, time, event, features, split, _ = module.load_cohort(name)
    train = split == "train"
    mean, std = raw[train].mean(0), raw[train].std(0) + 1e-12
    x = (raw[train] - mean) / std
    penalty = 0.0 if name == "pbc" else module.choose_penalty(x, time[train], event[train])[0]
    beta = module.cox_fit(x, time[train], event[train], penalty)
    times, hazard = module.breslow(x, time[train], event[train], beta)
    version = _sha256(module.ROOT / spec["file"])
    return Rebuilt(
        {"kind": "cox_proportional_hazards", "features": features, "feature_mean": mean.tolist(), "feature_sd": std.tolist(),
         "coefficients": beta.tolist(), "baseline_times": times.tolist(), "baseline_cumulative_hazard": hazard.tolist(),
         "penalty": penalty, "dataset_version": version, "time_unit": spec["time_unit"],
         "transforms": {"log_*": "natural log of the raw value"}},
        {"dataset_version": version, "rows_fitted": {"train": int(train.sum())}})


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _git(*arguments: str) -> bytes:
    return subprocess.run(["git", *arguments], cwd=ROOT, capture_output=True, check=True).stdout


def historical_module(commit: str, path: str, data_root: Path) -> tuple[Any, str]:
    """One module of this repository as it was at `commit`, with the data paths of `data_root`."""
    source = _git("show", f"{commit}:{path}")
    module = types.ModuleType(Path(path).stem + "_" + commit[:10])
    module.__file__ = str(data_root / path)
    exec(compile(source, f"{commit[:10]}:{path}", "exec"), module.__dict__)  # noqa: S102 - this repository's own committed code
    module.ROOT = data_root
    return module, hashlib.sha256(source).hexdigest()


def _registered(data_root: Path, model_id: str) -> tuple[dict, Path]:
    models = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))["models"]
    model = next((item for item in models if item["model_id"] == model_id), None)
    if model is None:
        raise SystemExit(f"MODEL_NOT_REGISTERED:{model_id}")
    bundle = model["artifact_bundle"]
    checkpoint = data_root / bundle["checkpoint_path"]
    if _sha256(checkpoint) != bundle["checkpoint_sha256"]:  # checked before anything is unpickled
        raise SystemExit("REGISTERED_CHECKPOINT_HASH_MISMATCH")
    return bundle, checkpoint


def write_receipt(target: Path, result: Comparison, **facts: Any) -> dict:
    if not result.identical:
        raise SystemExit(f"NOT_REPRODUCED:{len(result.parameters_differing)} of {result.parameters_compared} differ, "
                         f"largest {result.max_absolute_difference}: {result.parameters_differing[:5]}")
    receipt = {"schema": "medtwin.checkpoint-reproduction.v1", **facts, "parameters_compared": result.parameters_compared,
               "max_absolute_difference": result.max_absolute_difference, "settings_differing": result.settings_differing,
               "held_out_test_evaluated": False}
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(receipt, indent=1) + "\n")
    return receipt


def _versions() -> dict[str, str]:
    from importlib.metadata import version
    return {"python": sys.version.split()[0], **{name: version(name) for name in ("numpy", "pandas", "scikit-learn", "torch", "monai")}}


def replay(commit: str, run: Path, workdir: Path, resume_points: list[int]) -> tuple[dict[str, Any], dict[str, Any], dict[str, str]]:
    """Repeat a recorded seeded CPU run from the clean-commit sources; returns the best state and the epoch records."""
    recorded = json.loads((run / "execution.json").read_text(encoding="utf-8"))
    if recorded["config"]["device_effective"] != "cpu":
        raise SystemExit("ONLY_CPU_RUNS_REPLAY_EXACTLY")
    source, output = workdir / "src", workdir / "out"
    if output.exists():
        raise SystemExit(f"WORKDIR_NOT_EMPTY:{output}")
    if not source.exists():
        with tarfile.open(fileobj=io.BytesIO(_git("archive", "--format=tar", commit, "ml_training", "backend/app", "dataset_registry"))) as archive:
            archive.extractall(source, filter="data")
    for name in [item for item in sys.modules if item.split(".")[0] in {"ml_training", "app"}]:
        del sys.modules[name]
    sys.path[:0] = [str(source), str(source / "backend")]
    import ml_training.volumetric_multichannel as trainer
    if not Path(trainer.__file__).resolve().is_relative_to(source.resolve()):
        raise SystemExit("REPLAY_IMPORTED_ANOTHER_TRAINER")
    config = {key: tuple(value) if isinstance(value, list) else value
              for key, value in recorded["config"].items() if key in trainer.Config.__dataclass_fields__}
    config.update(manifest_path=Path(config["manifest_path"]), registry_path=source / "dataset_registry/tasks.json",
                  output_dir=output, cache_dir=output / "cache", development_only=True)
    cases = json.loads(config["manifest_path"].read_text(encoding="utf-8"))["cases"]
    test_images = {case["image_path"] for case in cases if case["split"] == "test"}

    class LegEnded(Exception):
        pass

    save, evaluate = trainer.save_resume, trainer.evaluate
    leg = {"last": 0}

    def save_then_stop(path: Path, identity: dict, state: dict) -> None:
        save(path, identity, state)
        if state["epoch"] == leg["last"]:
            raise LegEnded

    def evaluate_validation_only(network: Any, payload: dict, selected: list[dict], *rest: Any, **options: Any) -> Any:
        if any(case["image_path"] in test_images for case in selected):
            raise SystemExit("TEST_SPLIT_REACHED")
        return evaluate(network, payload, selected, *rest, **options)

    trainer.save_resume, trainer.evaluate = save_then_stop, evaluate_validation_only
    for leg["last"] in [*resume_points, recorded["selection"]["best_epoch"]]:
        try:
            trainer.run_training(trainer.Config(**config))
        except LegEnded:
            print(json.dumps({"leg_ended_after_epoch": leg["last"]}), flush=True)
    code = {name: hashlib.sha256(_git("show", f"{commit}:{name}")).hexdigest() for name in (
        "ml_training/volumetric_multichannel.py", "ml_training/common.py", "ml_training/volumetric.py",
        "ml_training/volumetric_manifest.py", "backend/app/services/volume_inference.py")}
    return *load_replay(output, recorded), code


TIMING = {"train_seconds", "validation_seconds"}


def load_replay(output: Path, recorded: dict) -> tuple[dict[str, Any], dict[str, Any]]:
    """The replayed best weights with their epoch records, and the recorded records they must equal."""
    import torch

    best = recorded["selection"]["best_epoch"]
    state = torch.load(output / "best.pt", map_location="cpu", weights_only=False)  # written by this replay
    replayed = json.loads((output / "execution.json").read_text(encoding="utf-8"))["epochs"]

    def records(epochs: list[dict]) -> list[dict]:
        return [{key: value for key, value in item.items() if key not in TIMING} for item in epochs if item["epoch"] <= best]

    return {"state_dict": dict(state["state_dict"]), "epochs": records(replayed)}, {"epochs": records(recorded["epochs"])}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("method", choices=("tabular", "survival", "replay"))
    parser.add_argument("--model", required=True)
    parser.add_argument("--commit", required=True, help="commit that holds the training code")
    parser.add_argument("--data-root", type=Path, default=ROOT, help="checkout that holds the private artifacts and source tables")
    parser.add_argument("--workdir", type=Path, help="scratch folder for a replay")
    parser.add_argument("--resume-after", type=int, action="append", default=[], help="epoch after which the original run resumed")
    parser.add_argument("--replayed", action="store_true", help="compare the finished replay already in --workdir")
    args = parser.parse_args(argv)
    os.environ["CUDA_VISIBLE_DEVICES"] = "-1"  # a rebuild is a CPU computation
    commit = _git("rev-parse", "--verify", f"{args.commit}^{{commit}}").decode().strip()
    bundle, checkpoint = _registered(args.data_root, args.model)
    facts: dict[str, Any] = {"model_id": args.model, "checkpoint_sha256": bundle["checkpoint_sha256"],
                             "dataset_version": bundle["dataset_version"]}
    if args.method == "replay":
        import torch

        if args.workdir is None:
            parser.error("--workdir is required")
        recorded = json.loads((checkpoint.parent / "execution.json").read_text(encoding="utf-8"))
        if args.replayed:
            rebuilt, expected = load_replay(args.workdir / "out", recorded)
            files = ("ml_training/volumetric_multichannel.py", "ml_training/common.py", "ml_training/volumetric.py",
                     "ml_training/volumetric_manifest.py", "backend/app/services/volume_inference.py")
            code = {name: hashlib.sha256(_git("show", f"{commit}:{name}")).hexdigest() for name in files}
        else:
            rebuilt, expected, code = replay(commit, checkpoint.parent, args.workdir, args.resume_after)
        registered = {"state_dict": dict(torch.load(checkpoint, map_location="cpu", weights_only=False)["state_dict"]), **expected}
        facts.update(method="REPLAY", initial_state="SEEDED_RANDOM_INITIALISATION",
                     code={"commit": commit, "files_sha256": code},
                     source_files_sha256={"manifest.json": recorded["manifest_sha256"]},
                     rebuilt={"epochs_compared": len(expected["epochs"]), "resumed_after_epochs": args.resume_after,
                              "stopped_after_selected_epoch": recorded["selection"]["best_epoch"]})
        result = compare(registered, rebuilt)
    else:
        import joblib
        import torch

        tabular = args.method == "tabular"
        path = f"ml_training/{args.method}.py"
        module, digest = historical_module(commit, path, args.data_root)
        _, spec = _cohort(module, args.model)
        source = next(module.UCI.glob(f"uci-{spec['uci']}-*.zip")) if tabular else args.data_root / spec["file"]
        fitted = (rebuild_tabular if tabular else rebuild_survival)(module, args.model)
        if fitted.facts.pop("dataset_version") != bundle["dataset_version"]:
            raise SystemExit("REGISTERED_DATASET_VERSION_MISMATCH")
        registered = joblib.load(checkpoint) if tabular else torch.load(checkpoint, map_location="cpu", weights_only=True)
        result = compare(registered, fitted.checkpoint)
        facts.update(method="REFIT", initial_state="NEW_ESTIMATOR", code={"commit": commit, "files_sha256": {path: digest}},
                     source_files_sha256={source.name: _sha256(source)}, rebuilt=fitted.facts)
    receipt = write_receipt(ROOT / RECEIPTS / f"{args.model}.json", result, **facts, environment=_versions())
    print(json.dumps({key: receipt[key] for key in ("model_id", "parameters_compared", "max_absolute_difference", "settings_differing")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())