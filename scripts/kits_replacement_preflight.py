"""Read-only preflight for the controlled replacement of ct_kidney_tumour_segresnet (protocol kits19-tumour-replacement-v1).

Nothing is trained, registered or modified. Each check records its evidence:

  permissions    licence gate in the manifest, licence-evidence hash, rights-registry review state, registry block intact
  splits         patient uniqueness, the split recomputed from the declared policy, duplicate image/mask bytes, tumour-positive
                 patients per split
  preprocessing  every training case cached under the protocol's preprocessing key; mask labels; tumour voxels kept after
                 3 mm resampling; HU-window saturation of tumour voxels; tumour-centred patch probability
  metrics        per-class Dice recomputed from the failed run's saved held-out predictions against the reference masks,
                 and the macro score a kidney-only prediction would receive
  protocol       protocol file present, parsed, criteria declared; its SHA-256 recorded before any training

The test split's reference masks are read only to re-verify the recorded failure of the existing model, as its original
evaluation did; nothing derived from them enters the replacement's design.

    python scripts/kits_replacement_preflight.py --output artifacts/NEW-kits-preflight/preflight.json
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
PROTOCOL = ROOT / "docs/validation/protocols/kits19-tumour-replacement-v1.json"
MODEL_ID = "ct_kidney_tumour_segresnet"
TUMOUR, KIDNEY = 2, 1


def sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def check(results: list, name: str, passed: bool, **evidence) -> None:
    results.append({"check": name, "passed": bool(passed), **evidence})
    print(json.dumps({"check": name, "passed": bool(passed)}), flush=True)


def permissions(results: list, manifest: dict, registry: dict) -> None:
    provenance = manifest.get("provenance") or {}
    gate = provenance.get("license_gate") or {}
    evidence_path = Path(provenance.get("registry_path", ""))
    evidence_ok = evidence_path.is_file() and sha256(evidence_path) == provenance.get("registry_sha256")
    check(results, "licence gate recorded in manifest", gate.get("authorization_status") == "VERIFIED" and gate.get("license_name") == "CC BY-NC-SA 4.0",
          licence=gate.get("license_name"), source=gate.get("license_source"), reason=gate.get("reason"))
    check(results, "licence evidence file unchanged since manifest", evidence_ok, evidence_sha256=provenance.get("registry_sha256"))
    rights = json.loads((ROOT / "rights_registry/resources.json").read_text(encoding="utf-8"))
    entries = [r for r in (rights.get("resources") if isinstance(rights, dict) else rights) if str(r.get("name")) == "kits19-labels"]
    states = {r["resource_id"]: r.get("approval_status") for r in entries}
    check(results, "rights registry review completed for KiTS19", bool(states) and all(state == "APPROVED" for state in states.values()),
          approval_status=states, required_fields=["training_use", "model_weights_restrictions", "reviewer", "review_date"],
          note="REVIEW_REQUIRED means a rights reviewer has not yet recorded training and weight terms; training waits for it.")
    entry = next(m for m in registry["models"] if m["model_id"] == MODEL_ID)
    blocked = entry.get("status") == "FAILED" and (entry.get("research_quality_assessment") or {}).get("status") == "FAILED_DECLARED_TARGET" \
        and entry.get("validated") is False
    check(results, "failed model's activation block intact", blocked, status=entry.get("status"),
          research_quality_assessment=entry.get("research_quality_assessment"))


def splits(results: list, manifest: dict) -> dict:
    cases = manifest["cases"]
    policy = manifest["split_policy"]
    patients = Counter(case["patient_id"] for case in cases)
    per_patient = {}
    for case in cases:
        per_patient.setdefault(case["patient_id"], set()).add(case["split"])
    check(results, "one split per patient", all(len(s) == 1 for s in per_patient.values()), patients=len(patients), cases=len(cases))
    ordered = sorted(per_patient, key=lambda patient: hashlib.sha256(f"{policy['seed']}:{patient}".encode("utf-8")).hexdigest())
    n_val, n_test = max(1, round(len(ordered) * policy["val_fraction"])), max(1, round(len(ordered) * policy["test_fraction"]))
    expected = {p: "test" for p in ordered[:n_test]} | {p: "val" for p in ordered[n_test:n_test + n_val]} | {p: "train" for p in ordered[n_test + n_val:]}
    actual = {case["patient_id"]: case["split"] for case in cases}
    check(results, "split recomputed from the declared policy", expected == actual, policy=policy,
          counts=dict(Counter(actual.values())), mismatches=sum(expected[p] != actual[p] for p in actual))
    images, masks = Counter(case["image_sha256"] for case in cases), Counter(case["mask_sha256"] for case in cases)
    check(results, "no duplicate image or mask bytes across cases", max(images.values()) == 1 and max(masks.values()) == 1,
          duplicate_images=sum(v > 1 for v in images.values()), duplicate_masks=sum(v > 1 for v in masks.values()))
    positive = Counter(case["split"] for case in cases if int(case["label_voxels"].get(str(TUMOUR), 0)) > 0)
    check(results, "tumour-positive patients in every split", all(positive[s] > 0 for s in ("train", "val", "test")),
          tumour_positive=dict(positive), totals=dict(Counter(actual.values())))
    return {split: [case for case in cases if case["split"] == split] for split in ("train", "val", "test")}


def preprocessing(results: list, protocol: dict, train: list[dict]) -> None:
    sys.path.insert(0, str(ROOT))
    from ml_training.volumetric_multichannel import _spec_key

    spec = {"version": protocol["preprocessing"]["version"].split(" ")[0], "foreground_crop": False,
            "target_spacing_mm": protocol["preprocessing"]["target_spacing_mm"], "intensity": "ct_hu_window",
            "normalisation": "clip to the 0.5-99.5 percentiles of training foreground HU, then z-score with the training foreground mean and SD",
            "ct_clip_hu": protocol["preprocessing"]["ct_clip_hu"], "ct_mean": protocol["preprocessing"]["ct_mean"], "ct_std": protocol["preprocessing"]["ct_std"]}
    key = _spec_key(spec)
    cache = ROOT / "_derived/cache/kits19-3mm"
    low = (spec["ct_clip_hu"][0] - spec["ct_mean"]) / spec["ct_std"]
    high = (spec["ct_clip_hu"][1] - spec["ct_mean"]) / spec["ct_std"]
    missing, label_sets, retention, saturation, probability = [], Counter(), [], [], []
    vanished = []
    for case in train:
        stem = cache / f"{case['image_sha256'][:20]}-{case['mask_sha256'][:12]}-{key}"
        paths = [Path(f"{stem}_{suffix}") for suffix in ("img.npy", "msk.npy", "fg.npz")]
        if not all(path.is_file() for path in paths):
            missing.append(case["case_id"])
            continue
        mask = np.load(paths[1], mmap_mode="r")
        labels = tuple(int(v) for v in np.unique(mask))
        label_sets[labels] += 1
        tumour = int((mask == TUMOUR).sum())
        original = int(case["label_voxels"].get(str(TUMOUR), 0))
        if original:
            expected = original * float(np.prod(case["voxel_spacing"])) / float(np.prod(spec["target_spacing_mm"]))
            retention.append(tumour / expected if expected else 0.0)
            if tumour == 0:
                vanished.append(case["case_id"])
            image = np.load(paths[0], mmap_mode="r")
            values = np.asarray(image[0][np.asarray(mask) == TUMOUR], dtype=np.float32)
            saturation.append(float(np.mean((values <= low + 0.01) | (values >= high - 0.01))) if values.size else 0.0)
        with np.load(paths[2]) as coords:
            present = [name for name in coords.files if len(coords[name])]
        if str(TUMOUR) in present:
            probability.append(0.6 / len(present))
    check(results, "every training case cached under the protocol preprocessing key", not missing, preprocessing_key=key, cases=len(train), missing=missing)
    check(results, "cached masks hold only labels 0, 1, 2", all(set(labels) <= {0, 1, 2} for labels in label_sets),
          label_sets={str(labels): count for labels, count in label_sets.items()})
    check(results, "tumour kept after 3 mm resampling in every tumour-positive training case", not vanished, vanished=vanished,
          retention_ratio={"min": round(min(retention), 3), "median": round(float(np.median(retention)), 3), "max": round(max(retention), 3)} if retention else None,
          note="Ratio of cached tumour voxels to the voxel count expected from the original volume; near 1 means no systematic loss.")
    check(results, "tumour voxels rarely saturate the HU window", (float(np.median(saturation)) if saturation else 1.0) < 0.05,
          saturated_fraction={"median": round(float(np.median(saturation)), 4), "max": round(max(saturation), 4)} if saturation else None,
          window_hu=spec["ct_clip_hu"])
    check(results, "tumour-centred patches are sampled", bool(probability) and min(probability) > 0,
          tumour_centred_patch_probability_failed_run={"mean": round(float(np.mean(probability)), 3), "min": round(min(probability), 3)} if probability else None,
          note="0.6 foreground probability divided among the labels present (the failed run's sampler).")


def metrics(results: list, manifest: dict, test: list[dict], run_dir: Path) -> None:
    import nibabel as nib

    root = Path(manifest["dataset_root"])
    rows = []
    for case in test:
        prediction_path = run_dir / "held_out_predictions" / f"{case['case_id']}.nii.gz"
        if not prediction_path.is_file():
            rows.append({"case_id": case["case_id"], "status": "PREDICTION_MISSING"})
            continue
        reference = np.asarray(nib.load(str(root / case["mask_path"])).dataobj).round().astype(np.uint8)
        predicted = np.asarray(nib.load(str(prediction_path)).dataobj).round().astype(np.uint8)
        if predicted.shape != reference.shape:
            rows.append({"case_id": case["case_id"], "status": "SHAPE_MISMATCH"})
            continue
        row = {"case_id": case["case_id"], "status": "SCORED"}
        for label, name in ((KIDNEY, "kidney"), (TUMOUR, "renal_tumour")):
            a, b = predicted == label, reference == label
            denominator = int(a.sum()) + int(b.sum())
            row[name] = {"dice": None if denominator == 0 else round(2 * int((a & b).sum()) / denominator, 6),
                         "predicted_voxels": int(a.sum()), "reference_voxels": int(b.sum())}
        rows.append(row)
    scored = [row for row in rows if row["status"] == "SCORED"]
    tumour = [row["renal_tumour"]["dice"] for row in scored if row["renal_tumour"]["reference_voxels"] > 0]
    kidney = [row["kidney"]["dice"] for row in scored if row["kidney"]["reference_voxels"] > 0]
    recorded = json.loads((ROOT / "docs/validation/models/ct_kidney_tumour_segresnet.json").read_text(encoding="utf-8"))["metrics"]["per_structure"]
    check(results, "recorded per-class Dice reproduced from saved held-out predictions",
          len(scored) == len(test) and abs(float(np.mean(tumour)) - recorded["renal_tumour"]["mean_dice"]) < 1e-6
          and abs(float(np.mean(kidney)) - recorded["kidney"]["mean_dice"]) < 1e-4,
          scored=len(scored), tumour_mean_dice=round(float(np.mean(tumour)), 6) if tumour else None,
          kidney_mean_dice=round(float(np.mean(kidney)), 6) if kidney else None,
          tumour_positive_with_zero_predicted_voxels=sum(1 for row in scored if row["renal_tumour"]["reference_voxels"] > 0 and row["renal_tumour"]["predicted_voxels"] == 0),
          recorded={"kidney": recorded["kidney"]["mean_dice"], "renal_tumour": recorded["renal_tumour"]["mean_dice"]})
    sys.path.insert(0, str(ROOT))
    from ml_training.volumetric_multichannel import selection_score

    kidney_only = selection_score("macro", float(np.mean([np.mean([k, 0.0]) for k in kidney])), {"kidney": float(np.mean(kidney)), "renal_tumour": 0.0})
    guarded = selection_score("minimum_structure", 0.0, {"kidney": float(np.mean(kidney)), "renal_tumour": 0.0})
    check(results, "class-aware selection rejects a kidney-only model", guarded == 0.0 and kidney_only > 0.3,
          macro_score_of_kidney_only_prediction=round(kidney_only, 4), minimum_structure_score=guarded)


def protocol_check(results: list) -> dict:
    protocol = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    criteria = protocol.get("acceptance_criteria") or {}
    declared = criteria.get("status") == "PREDECLARED_RESEARCH_GATE_NOT_CLINICAL" and criteria.get("primary", {}).get("threshold") is not None \
        and protocol.get("training", {}).get("selection") == "minimum_structure" and protocol.get("state") in {"PREPARED_NOT_STARTED","BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW"}
    check(results, "protocol frozen with predeclared acceptance criteria", declared, protocol_sha256=sha256(PROTOCOL),
          primary=criteria.get("primary"), guards=criteria.get("guards"))
    return protocol


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Use a new output path.")
    results: list[dict] = []
    manifest_path = ROOT / "_derived/datasets/kits19-segmentation/manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    registry = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))
    protocol = protocol_check(results)
    from ml_training.authorization import require_training_authorization
    try:
        require_training_authorization(MODEL_ID,"kits19")
        authorized=True
    except PermissionError:
        authorized=False
    check(results,"documented rights, hardware stability and owner training authorization",authorized,
          state=protocol.get("state"),gpu_training_authorized=(protocol.get("operational_authorization") or {}).get("gpu_training_authorized",False))
    if manifest["dataset_version"] != protocol["data"]["dataset_version"]:
        check(results, "manifest is the protocol's dataset version", False, manifest_version=manifest["dataset_version"])
    permissions(results, manifest, registry)
    split_cases = splits(results, manifest)
    preprocessing(results, protocol, split_cases["train"])
    metrics(results, manifest, split_cases["test"], ROOT / "artifacts/training/ct_kidney_tumour_segresnet-20261109")
    blocking = [r["check"] for r in results if not r["passed"]]
    report = {"schema_version": "medtwin.training-preflight.v1", "protocol_id": protocol["protocol_id"], "generated_at": datetime.now(timezone.utc).isoformat(),
              "protocol_sha256": sha256(PROTOCOL), "manifest_sha256": sha256(manifest_path), "registry_sha256_before": sha256(ROOT / "model_registry/models.json"),
              "checks": results, "blocking_checks": blocking,
              "ready_to_train": not blocking, "trained": False, "registry_modified": False, "test_split_used_for_design": False,
              "scope": "Preparation only; passing checks do not authorize training, which also needs the owner's GPU/rights decisions."}
    report["registry_unchanged_after"] = sha256(ROOT / "model_registry/models.json") == report["registry_sha256_before"]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")
    print(json.dumps({"ready_to_train": report["ready_to_train"], "blocking_checks": blocking}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
