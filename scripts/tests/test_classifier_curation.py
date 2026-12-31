"""Generated software controls for pixel-audit curation of classifier manifests; never medical performance evidence."""
import csv
import json

import pytest

from ml_training import classification_development as trainer
from ml_training import classifier_curation as curation
from ml_training.common import read_samples, sha256_file


def build(tmp_path, specs):
    """specs: (split, label, pixel id) per row; rows with the same pixel id are identical images."""
    rows, records = [], []
    for index, (split, label, pixel) in enumerate(specs):
        row = {"entry": f"img{index}.png", "path": str(tmp_path / f"img{index}.png"), "split": split, "group_id": f"g{index}", "label": label}
        rows.append(row)
        records.append({"row_index": index, "entry": row["entry"], "path": row["path"], "split": split, "group_id": row["group_id"],
                        "label": label, "bytes": 10, "source_sha256": f"s{index}", "width": 8, "height": 8, "status": "DECODED",
                        "training_rgb_sha256": f"p{pixel}"})
    manifest = tmp_path / "samples.csv"
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]), lineterminator="\n"); writer.writeheader(); writer.writerows(rows)
    records_path = tmp_path / "records.jsonl"
    records_path.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
    findings = tmp_path / "findings.json"; findings.write_text("{}", encoding="utf-8")
    audit = tmp_path / "audit.json"
    audit.write_text(json.dumps({"schema_version": curation.SCHEMA, "manifests": [{
        "manifest": str(manifest), "manifest_sha256": sha256_file(manifest), "source_manifest_unchanged": True, "rows": len(rows),
        "statuses": {"DECODED": len(rows)}, "failed_or_deferred_rows": [], "records_path": str(records_path),
        "records_sha256": sha256_file(records_path), "identity_findings_path": str(findings),
        "identity_findings_sha256": sha256_file(findings),
        "cross_split_pixel_duplicate_sets": len(curation.summarize(records)["cross_split_sets"]),
        "within_task_label_conflict_sets": len(curation.summarize(records)["within_task_label_conflicts"])}]}), encoding="utf-8")
    return manifest, audit


SPECS = [("train", "a", 1), ("val", "a", 1),        # identical image across train and validation
         ("train", "a", 2), ("train", "b", 2),      # identical image, two labels
         ("val", "b", 3), ("test", "a", 3),         # identical image across validation and test
         ("test", "a", 4), ("test", "b", 4),        # conflict inside the sealed test split only
         ("train", "a", 5), ("train", "b", 6), ("val", "a", 7), ("val", "b", 8)]


def test_curation_drops_only_development_rows_of_flagged_sets_and_passes_the_gate(tmp_path):
    manifest, audit = build(tmp_path, SPECS)
    result = curation.curate(audit, manifest, tmp_path / "curated.csv", tmp_path / "curated-audit")
    assert result["removed_rows"] == 5 and result["removed_by_split"] == {"train": 3, "val": 2}
    assert result["remaining_cross_split_sets"] == 0 and result["remaining_label_conflict_sets"] == 1
    curated = read_samples(tmp_path / "curated.csv")
    assert [row["entry"] for row in curated] == ["img5.png", "img6.png", "img7.png", "img8.png", "img9.png", "img10.png", "img11.png"]
    original = read_samples(manifest)
    assert [r for r in curated if r["split"] == "test"] == [r for r in original if r["split"] == "test"]
    assert trainer.bind_curated(original, curated) == {"removed_rows": 5, "test_rows": 3}
    evidence = trainer.pixel_evidence(tmp_path / "curated-audit/report.json", tmp_path / "curated.csv", curated, verify_bytes=False)
    assert evidence["blockers"] == [] and evidence["test_only_label_conflict_sets"] == 1
    original_evidence = trainer.pixel_evidence(audit, manifest, original, verify_bytes=False)
    assert set(original_evidence["blockers"]) == {"CROSS_SPLIT_NATIVE_RGB_COPIES_REQUIRE_CURATION",
                                                  "IDENTICAL_RGB_LABEL_CONFLICTS_REQUIRE_ANNOTATION_REVIEW"}


def test_curation_never_overwrites_its_outputs(tmp_path):
    manifest, audit = build(tmp_path, SPECS)
    (tmp_path / "curated.csv").write_text("x", encoding="utf-8")
    with pytest.raises(FileExistsError, match="CURATION_OUTPUT_EXISTS"):
        curation.curate(audit, manifest, tmp_path / "curated.csv", tmp_path / "curated-audit")


@pytest.mark.parametrize("change, code", [
    (lambda rows: [r for r in rows if r["entry"] != "img6.png"], "TEST_ROWS"),
    (lambda rows: [{**r, "label": "b"} if r["entry"] == "img6.png" else r for r in rows], "TEST_ROWS"),
    (lambda rows: [{**r, "label": "b"} if r["entry"] == "img8.png" else r for r in rows], "ORDERED_SUBSET"),
    (lambda rows: list(reversed(rows)), "TEST_ROWS"),
    (lambda rows: rows, "REMOVES_NO_ROWS"),
])
def test_bind_curated_refuses_anything_but_dropped_development_rows(tmp_path, change, code):
    manifest, _ = build(tmp_path, SPECS)
    rows = read_samples(manifest)
    with pytest.raises(ValueError, match=code):
        trainer.bind_curated(rows, change(rows))
