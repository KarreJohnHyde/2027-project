"""Pinned TotalSegmentator v2.0.1 single-organ adapter. No downloads or implicit training.

python -m ml_training.totalseg prepare --root <extracted> --identities <csv> \
    --identity-evidence <json> --organ liver --output <new-manifest.json>
Use ml_training.volumetric train with --preprocessing ct-window-resample-v1.
"""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re
import hashlib
import zipfile

import nibabel as nib
import numpy as np

from ml_training.common import ROOT, sha256_file
from ml_training.volumetric_manifest import DEFAULT_REGISTRY, ManifestValidationError, build_manifest

PROFILE = ROOT / "dataset_registry/profiles/totalsegmentator-v2.0.1.json"


def prepare(root: Path, identities: Path, evidence: Path, organ: str = "liver", *, registry: Path = DEFAULT_REGISTRY, archive: Path | None = None) -> dict:
    profile = json.loads(PROFILE.read_text(encoding="utf-8"))
    if organ not in profile["tasks"]:
        raise ManifestValidationError("UNSUPPORTED_TOTALSEG_TASK")
    identity = json.loads(evidence.read_text(encoding="utf-8"))
    if (identity.get("publisher_record") != profile["publisher_record"]
            or identity.get("dataset_version") != profile["dataset_version"]
            or identity.get("metadata_sha256") != sha256_file(identities)
            or not isinstance(identity.get("identity_mapping_reference"), str)
            or not identity["identity_mapping_reference"].strip()
            or identity.get("patient_grouping_verified") is not True):
        raise ManifestValidationError("AUTHORITATIVE_PATIENT_MAPPING_REQUIRED")
    with identities.open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    pairs, seen = [], set()
    root = root.resolve()
    for row in rows:
        case = row.get("case_id", "")
        patient = row.get("patient_id", "").strip()
        split = row.get("split", "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", case) or case in seen or not patient or split not in {"train", "val", "test"}:
            raise ManifestValidationError("INVALID_OR_DUPLICATE_CASE_IDENTITY_OR_SPLIT")
        seen.add(case)
        image = root / case / "ct.nii.gz"
        mask = root / case / profile["tasks"][organ]["mask"]
        for path in (image, mask):
            if not path.resolve().is_relative_to(root) or not path.is_file():
                raise ManifestValidationError("MISSING_OR_ESCAPING_PUBLISHER_VOLUME")
            volume = nib.load(str(path))
            if len(volume.shape) != 3 or min(volume.shape) < 2 or volume.header.get_xyzt_units()[0] != "mm":
                raise ManifestValidationError("CODED_3D_MM_GEOMETRY_REQUIRED")
            if not (int(volume.header["qform_code"]) > 0 or int(volume.header["sform_code"]) > 0):
                raise ManifestValidationError("CODED_3D_MM_GEOMETRY_REQUIRED")
        labels = np.asanyarray(nib.load(str(mask)).dataobj)
        if not np.isin(labels, [0, 1]).all():
            raise ManifestValidationError("BINARY_PUBLISHER_ORGAN_MASK_REQUIRED")
        pairs.append({"case_id": case, "patient_id": patient, "publisher_split": split,
                      "image_path": image.relative_to(root).as_posix(), "mask_path": mask.relative_to(root).as_posix()})
    manifest = build_manifest(dataset_id=profile["dataset_id"], dataset_root=root, pairs=pairs,
                              labels={0: "background", 1: organ}, registry_path=registry,
                              seed=profile["baseline"]["seed"], discovery={"layout": "TOTALSEG_V2_0_1_BINARY_ORGAN", "profile_sha256": sha256_file(PROFILE),
                                  "identity_csv_sha256": sha256_file(identities), "identity_evidence_sha256": sha256_file(evidence),
                                  "publisher_record": profile["publisher_record"], "publisher_version": profile["dataset_version"]})
    manifest["task_profile"] = {"organ": organ, "source_label_id": profile["tasks"][organ]["source_label_id"],
                                "baseline": profile["baseline"], "atlas_mapping": "ANATOMICAL_LABEL_UNVERIFIED"}
    archive_proof = {"status": "PUBLISHER_ARCHIVE_NOT_VERIFIED", "sha256": None, "file_pairs_verified": 0}
    if archive is not None:
        with archive.open("rb") as handle:
            md5 = hashlib.file_digest(handle, "md5").hexdigest()
        if md5 != profile["publisher_md5"]: raise ManifestValidationError("PUBLISHER_ARCHIVE_CHECKSUM_MISMATCH")
        with zipfile.ZipFile(archive) as source:
            names = source.namelist()
            for case in manifest["cases"]:
                for role in ("image", "mask"):
                    path = case[f"{role}_path"]
                    matches = [n for n in names if n == path or n.endswith("/"+path)]
                    if len(matches) != 1: raise ManifestValidationError("ARCHIVE_VOLUME_NOT_UNIQUE")
                    with source.open(matches[0]) as handle:
                        if hashlib.file_digest(handle, "sha256").hexdigest() != case[f"{role}_sha256"]:
                            raise ManifestValidationError("EXTRACTED_VOLUME_DIFFERS_FROM_PUBLISHER_ARCHIVE")
        archive_proof = {"status": "VERIFIED", "sha256": sha256_file(archive), "publisher_md5": md5, "file_pairs_verified": len(manifest["cases"])}
    manifest["provenance"]["discovery"]["publisher_archive"] = archive_proof
    manifest["training_eligible"] = bool(manifest["training_eligible"] and archive_proof["status"] == "VERIFIED")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare"])
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--identities", required=True, type=Path)
    parser.add_argument("--identity-evidence", required=True, type=Path)
    parser.add_argument("--organ", default="liver")
    parser.add_argument("--registry", type=Path, default=DEFAULT_REGISTRY)
    parser.add_argument("--archive", type=Path, help="Optional original publisher ZIP; required before this profile becomes training-eligible")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--tables-dir", type=Path, help="Optional new directory for the ten versioned CSV manifest views")
    args = parser.parse_args()
    result = prepare(args.root, args.identities, args.identity_evidence, args.organ, registry=args.registry, archive=args.archive)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
    if args.tables_dir:
        from ml_training.manifest_tables import export_tables
        export_tables(result, args.tables_dir)
    print(json.dumps({"dataset_version": result["dataset_version"], "cases": len(result["cases"]), "training_eligible": result["training_eligible"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
