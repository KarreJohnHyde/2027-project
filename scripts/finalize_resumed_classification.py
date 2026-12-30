"""Finish a resumed classification development run that crashed after training (11 December 2026).

classification_development.py before the fix in the same commit as this script set ``snapshot`` only for a new run, so
a run resumed after an interruption trained every architecture, wrote model.pt and calibration.json, then failed on
report.json with UnboundLocalError. The trainer hashes its own source into the resume identity, so the fixed file can
no longer resume such a run, and DevelopmentRun.reopen refuses a directory that already holds model.pt.

This script runs the trainer's own run_development from the unedited source with one in-memory change, the same line
the fix adds: on resume, ``snapshot`` is read back from the run's source-snapshot.json. The module's ``__file__`` stays
the real file, so the resume identity must still match. The crashed run's model.pt and calibration.json are moved, not
deleted, into crash-<date>/; after finalization the new weights must equal the crashed ones exactly, every other
checkpoint field must be identical and the refitted temperature must agree within 1e-4, otherwise the script fails and says so. The comparison is written to
recovery-finalization.json in the run directory.

Usage: python scripts/finalize_resumed_classification.py --run-dir <run> --expect-trainer-sha256 <sha> -- <trainer args>
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import types
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
TRAINER = ROOT / "ml_training" / "classification_development.py"
RESUME_CHECK = '''            raise ValueError("RESUME_SPLIT_MANIFEST_CHANGED")
'''
SNAPSHOT_RELOAD = '''        snapshot = json.loads(run.child("source-snapshot.json").read_text(encoding="utf-8"))
'''


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def patched_trainer(expected_sha: str) -> types.ModuleType:
    if sha256(TRAINER) != expected_sha:
        raise SystemExit("TRAINER_CHANGED: the trainer on disk is not the one that wrote the resume state")
    source = TRAINER.read_text(encoding="utf-8")
    if source.count(RESUME_CHECK) != 1 or SNAPSHOT_RELOAD in source:
        raise SystemExit("UNEXPECTED_TRAINER_SOURCE")
    module = types.ModuleType("ml_training.classification_development")
    module.__file__ = str(TRAINER)
    sys.modules[module.__name__] = module
    exec(compile(source.replace(RESUME_CHECK, RESUME_CHECK + SNAPSHOT_RELOAD), str(TRAINER), "exec"), module.__dict__)
    return module


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--expect-trainer-sha256", required=True)
    args, trainer_args = parser.parse_known_args()
    trainer_args = [value for value in trainer_args if value != "--"]
    import torch

    run_dir = args.run_dir.resolve()
    if (run_dir / "report.json").exists() or not (run_dir / "model.pt").exists():
        raise SystemExit("NOT_A_RUN_THAT_CRASHED_AFTER_TRAINING")
    trainer = patched_trainer(args.expect_trainer_sha256)  # before anything is moved
    crash = run_dir / f"crash-{date.today().isoformat()}"
    crash.mkdir()
    moved = {}
    for name in ("model.pt", "calibration.json"):
        if (run_dir / name).exists():
            moved[name] = sha256(run_dir / name)
            shutil.move(str(run_dir / name), str(crash / name))
    code = trainer.main(trainer_args)
    old = torch.load(crash / "model.pt", map_location="cpu", weights_only=True)
    new = torch.load(run_dir / "model.pt", map_location="cpu", weights_only=True)
    same_weights = old["arch"] == new["arch"] and old["state_dict"].keys() == new["state_dict"].keys() and all(
        torch.equal(old["state_dict"][key], new["state_dict"][key]) for key in old["state_dict"])
    temperature_difference = abs(float(old["temperature"]) - float(new["temperature"]))
    # Every other checkpoint field (task, dataset version, classes, image size, normalisation) must match too, so identical
    # weights cannot hide a changed provenance (second Codex review, 11 December 2026).
    metadata_differences = sorted(key for key in set(old) | set(new)
                                  if key not in ("state_dict", "temperature") and old.get(key) != new.get(key))
    record = {"reason": "classification_development.py set snapshot only for new runs; the resumed run crashed on report.json",
              "trainer_sha256": args.expect_trainer_sha256, "in_memory_change": SNAPSHOT_RELOAD.strip(),
              "moved_from_crash": {name: {"sha256": digest, "now_at": str(crash / name)} for name, digest in moved.items()},
              "selected_architecture": new["arch"], "weights_identical_to_crashed_run": same_weights,
              "temperature_crashed": float(old["temperature"]), "temperature_final": float(new["temperature"]),
              "temperature_abs_difference": temperature_difference, "checkpoint_metadata_differences": metadata_differences,
              "trainer_exit_code": code,
              "accepted": bool(code == 0 and same_weights and temperature_difference <= 1e-4 and not metadata_differences)}
    (run_dir / "recovery-finalization.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(record, indent=2))
    return 0 if record["accepted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
