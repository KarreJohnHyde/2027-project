"""Double annotation and adjudication for medtwin.review-document-annotation.v1 references.

Two annotators label the same page inventory independently, each blind to MedTwin output and to the other.
This tool then:

  compare  pairs their fields (same page, same analyte, overlapping source boxes), writes aggregate agreement
           (no values) and a private disagreement worksheet (values included, for the adjudicator);
  merge    applies the adjudicator's decision for every worksheet item and writes a merged DRAFT bundle, which
           is finalized with scripts/review_document_annotations.py --finalize by a distinct final reviewer.

No OCR, extractor or model output is read; nothing is decided automatically. Worksheets and merged bundles hold
transcribed values, so they must be written outside the repository or under a git-ignored directory.

    python scripts/adjudicate_document_annotations.py compare --a A.json --b B.json --out DIR
    python scripts/adjudicate_document_annotations.py merge --a A.json --b B.json --worksheet DIR/worksheet.json \
        --decisions decisions.json --out merged.json
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.review_document_annotations import ID, validate  # noqa: E402

WORKSHEET = "medtwin.annotation-adjudication-worksheet.v1"
DECISIONS = "medtwin.annotation-adjudication-decisions.v1"
AGREEMENT = "medtwin.annotation-agreement.v1"
FIELD_ATTRIBUTES = ("value_state", "value", "unit", "comparator", "specimen", "collection_date", "report_date",
                    "reference_interval", "assertion", "negation", "temporality")
CATEGORICAL = ("value_state", "comparator", "assertion", "negation", "temporality")
MIN_OVERLAP = 0.5


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def canonical(value) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")


def load(path: Path) -> tuple[dict, str]:
    raw = path.read_bytes()
    bundle = json.loads(raw.decode("utf-8-sig"))
    validate(bundle)  # schema and content checks; drafts are accepted for comparison
    return bundle, digest(raw)


def private_output(path: Path) -> bool:
    """Outside the repository, or under a git-ignored path inside it."""
    target = path.resolve()
    if not target.is_relative_to(ROOT):
        return True
    relative = target.relative_to(ROOT).as_posix()
    probe = relative if target.suffix else relative + "/probe"
    return subprocess.run(["git", "check-ignore", "-q", "--", probe], cwd=ROOT, capture_output=True, timeout=10).returncode == 0


def _norm(value):
    if value is None:
        return None
    return " ".join(str(value).casefold().split())


def _analyte(value) -> str:
    return "".join(character for character in str(value or "").casefold() if character.isalnum())


def _same(attribute: str, a, b) -> bool:
    if attribute == "value":
        if a is None or b is None:
            return a is None and b is None
        try:
            return Decimal(a) == Decimal(b)
        except InvalidOperation:
            return False
    if attribute == "reference_interval":
        if a is None or b is None:
            return a is None and b is None
        return all(_same("value", a.get(bound), b.get(bound)) for bound in ("low", "high"))
    if attribute == "comparator":
        return (a or "=") == (b or "=")
    return _norm(a) == _norm(b)


def _overlap(a, b) -> float:
    """Intersection over the smaller box: tolerant of value-only versus whole-row box conventions."""
    width = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    height = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    smaller = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return width * height / smaller if smaller > 0 else 0.0


def pair_fields(fields_a: list[dict], fields_b: list[dict]) -> list[tuple[int, int]]:
    """Greedy one-to-one pairing by descending box overlap among same-analyte fields; values are never used."""
    candidates = sorted((-_overlap(a["source_bbox"], b["source_bbox"]), i, j)
                        for i, a in enumerate(fields_a) for j, b in enumerate(fields_b)
                        if _analyte(a["analyte"]) == _analyte(b["analyte"]) and _overlap(a["source_bbox"], b["source_bbox"]) >= MIN_OVERLAP)
    used_a, used_b, pairs = set(), set(), []
    for _score, i, j in candidates:
        if i not in used_a and j not in used_b:
            used_a.add(i)
            used_b.add(j)
            pairs.append((i, j))
    return sorted(pairs)


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, char_a in enumerate(a, 1):
        current = [i]
        for j, char_b in enumerate(b, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (char_a != char_b)))
        previous = current
    return previous[-1]


def _kappa(pairs: list[tuple]) -> float | None:
    """Cohen's kappa for paired categorical labels; None when undefined (no pairs or a single shared category)."""
    if not pairs:
        return None
    observed = sum(a == b for a, b in pairs) / len(pairs)
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum(left[label] * right[label] for label in set(left) | set(right)) / len(pairs) ** 2
    return None if expected == 1 else round((observed - expected) / (1 - expected), 4)


def _item(kind: str, page_key: tuple, **content) -> dict:
    identity = {"kind": kind, "document_id": page_key[0], "page": page_key[1], **{k: v for k, v in content.items() if k in ("index_a", "index_b", "attribute")}}
    return {"item_id": digest(canonical(identity))[:20], "kind": kind, "document_id": page_key[0], "page": page_key[1], **content}


def compare(bundle_a: dict, bundle_b: dict, sha_a: str, sha_b: str, annotator_a: str, annotator_b: str) -> tuple[dict, dict]:
    for name in (annotator_a, annotator_b):
        if not isinstance(name, str) or not ID.fullmatch(name):
            raise ValueError("Annotator identifiers must be pseudonymous identifiers.")
    if annotator_a.casefold() == annotator_b.casefold():
        raise ValueError("Double annotation needs two distinct annotators.")
    pages_a = {(p["document_id"], p["page"]): p for p in bundle_a["pages"]}
    pages_b = {(p["document_id"], p["page"]): p for p in bundle_b["pages"]}
    if pages_a.keys() != pages_b.keys():
        raise ValueError("Both annotators must label exactly the same page inventory.")
    for key in pages_a:
        if pages_a[key]["source_image_sha256"] != pages_b[key]["source_image_sha256"]:
            raise ValueError("Source image hashes differ between the two annotation bundles.")
    items, attribute_pairs = [], {name: [] for name in FIELD_ATTRIBUTES}
    counts = Counter()
    text_distance = text_length = 0
    for key in sorted(pages_a):
        a, b = pages_a[key], pages_b[key]
        counts["pages"] += 1
        if a["readability"] != b["readability"]:
            counts["readability_disagreements"] += 1
            items.append(_item("PAGE_READABILITY", key, value_a=a["readability"], value_b=b["readability"]))
        if a["readability"] == b["readability"] == "READABLE":
            distance = _levenshtein(a["gold_text"], b["gold_text"])
            text_distance += distance
            text_length += max(len(a["gold_text"]), len(b["gold_text"]))
            if distance:
                items.append(_item("PAGE_TEXT", key, value_a=a["gold_text"], value_b=b["gold_text"], edit_distance=distance))
        if len(a["entities"]) != len(b["entities"]) or Counter((e["label"], e["negation"], e["assertion"], e["temporality"]) for e in a["entities"]) \
                != Counter((e["label"], e["negation"], e["assertion"], e["temporality"]) for e in b["entities"]):
            counts["entity_set_disagreements"] += 1
            items.append(_item("PAGE_ENTITIES", key, value_a=a["entities"], value_b=b["entities"],
                               note="Entities follow the transcription chosen for the page (their offsets refer to it)."))
        pairs = pair_fields(a["fields"], b["fields"])
        counts["fields_a"] += len(a["fields"])
        counts["fields_b"] += len(b["fields"])
        counts["fields_paired"] += len(pairs)
        for i, j in pairs:
            for attribute in FIELD_ATTRIBUTES:
                left, right = a["fields"][i].get(attribute), b["fields"][j].get(attribute)
                agree = _same(attribute, left, right)
                attribute_pairs[attribute].append((agree, _norm(left) if attribute in CATEGORICAL else None, _norm(right) if attribute in CATEGORICAL else None))
                if not agree:
                    items.append(_item("FIELD_ATTRIBUTE", key, index_a=i, index_b=j, attribute=attribute, analyte=a["fields"][i]["analyte"],
                                       value_a=left, value_b=right))
        paired_a, paired_b = {i for i, _ in pairs}, {j for _, j in pairs}
        for i, field in enumerate(a["fields"]):
            if i not in paired_a:
                items.append(_item("FIELD_ONLY_A", key, index_a=i, analyte=field["analyte"], value_a=field))
        for j, field in enumerate(b["fields"]):
            if j not in paired_b:
                items.append(_item("FIELD_ONLY_B", key, index_b=j, analyte=field["analyte"], value_b=field))
    paired = counts["fields_paired"]
    presence_f1 = round(2 * paired / (counts["fields_a"] + counts["fields_b"]), 4) if counts["fields_a"] + counts["fields_b"] else None
    agreement = {
        "schema_version": AGREEMENT, "generated_at": datetime.now(timezone.utc).isoformat(), "annotations_a_sha256": sha_a, "annotations_b_sha256": sha_b,
        "pages": counts["pages"], "readability_disagreements": counts["readability_disagreements"],
        "transcription_character_disagreement_rate": round(text_distance / text_length, 6) if text_length else None,
        "fields_a": counts["fields_a"], "fields_b": counts["fields_b"], "fields_paired": paired, "field_presence_f1": presence_f1,
        "attribute_agreement": {name: round(sum(p[0] for p in rows) / len(rows), 4) if rows else None for name, rows in attribute_pairs.items()},
        "cohen_kappa": {name: _kappa([(p[1], p[2]) for p in attribute_pairs[name]]) for name in CATEGORICAL},
        "entity_set_disagreement_pages": counts["entity_set_disagreements"], "worksheet_items": len(items),
        "values_included": False,
        "notes": ["Fields are paired by page, analyte and source-box overlap (intersection over the smaller box >= 0.5); values never choose a pair.",
                  "Agreement describes the two annotators, not MedTwin; it is reported before any system prediction is scored."]}
    agreement["annotators"] = [annotator_a, annotator_b]
    worksheet = {"schema_version": WORKSHEET, "annotations_a_sha256": sha_a, "annotations_b_sha256": sha_b,
                 "annotator_a": [annotator_a], "annotator_b": [annotator_b],
                 "items": items, "values_included": True, "handling": "PRIVATE: contains transcribed report values."}
    return agreement, worksheet


def merge(bundle_a: dict, bundle_b: dict, worksheet: dict, decisions: dict, sha_a: str, sha_b: str, worksheet_sha: str) -> dict:
    if decisions.get("schema_version") != DECISIONS or decisions.get("worksheet_sha256") != worksheet_sha:
        raise ValueError("Decisions must use the decision schema and name the exact worksheet they resolve.")
    if (worksheet.get("annotations_a_sha256"), worksheet.get("annotations_b_sha256")) != (sha_a, sha_b):
        raise ValueError("The worksheet was produced from different annotation bundles.")
    adjudicator = decisions.get("adjudicator_id")
    if not isinstance(adjudicator, str) or not ID.fullmatch(adjudicator):
        raise ValueError("adjudicator_id must be a pseudonymous identifier.")
    annotators = {name.casefold() for name in worksheet.get("annotator_a", []) + worksheet.get("annotator_b", [])}
    if adjudicator.casefold() in annotators:
        raise ValueError("The adjudicator must be distinct from both annotators.")
    chosen = {entry.get("item_id"): entry for entry in decisions.get("decisions", [])}
    items = {item["item_id"]: item for item in worksheet["items"]}
    if set(chosen) != set(items):
        raise ValueError("Every worksheet item needs exactly one decision, and no decision may name an unknown item.")
    allowed = {"PAGE_READABILITY": {"A", "B"}, "PAGE_TEXT": {"A", "B", "EDIT"}, "PAGE_ENTITIES": {"FOLLOW_TEXT"},
               "FIELD_ATTRIBUTE": {"A", "B", "EDIT"}, "FIELD_ONLY_A": {"KEEP", "DROP"}, "FIELD_ONLY_B": {"KEEP", "DROP"}}
    for item_id, entry in chosen.items():
        if entry.get("choice") not in allowed[items[item_id]["kind"]]:
            raise ValueError(f"Decision {item_id}: choice must be one of {sorted(allowed[items[item_id]['kind']])}.")
        if not isinstance(entry.get("rationale"), str) or not entry["rationale"].strip():
            raise ValueError(f"Decision {item_id}: a written rationale is required.")
    pages_b = {(p["document_id"], p["page"]): p for p in bundle_b["pages"]}
    merged = {"schema_version": bundle_a["schema_version"], "pages": []}
    for page_a in bundle_a["pages"]:
        key = (page_a["document_id"], page_a["page"])
        page_b = pages_b[key]
        page = copy.deepcopy(page_a)
        page_items = [items[i] for i in items if (items[i]["document_id"], items[i]["page"]) == key]
        for item in page_items:
            decision = chosen[item["item_id"]]
            if item["kind"] == "PAGE_READABILITY" and decision["choice"] == "B":
                page.update({name: copy.deepcopy(page_b[name]) for name in ("readability", "gold_text", "unreadable_reason", "fields", "entities")})
            elif item["kind"] == "PAGE_TEXT":
                if decision["choice"] == "B":
                    page["gold_text"], page["entities"] = page_b["gold_text"], copy.deepcopy(page_b["entities"])
                elif decision["choice"] == "EDIT":
                    if not isinstance(decision.get("edit"), str) or not decision["edit"].strip():
                        raise ValueError("An EDIT of page text needs the adjudicated transcription.")
                    page["gold_text"], page["entities"] = decision["edit"], []  # entity offsets must be re-annotated on edited text
        if page["readability"] == page_a["readability"]:  # field decisions apply when A's page structure was kept
            fields = copy.deepcopy(page_a["fields"])
            drop = set()
            for item in page_items:
                decision = chosen[item["item_id"]]
                if item["kind"] == "FIELD_ATTRIBUTE":
                    if decision["choice"] == "B":
                        fields[item["index_a"]][item["attribute"]] = copy.deepcopy(page_b["fields"][item["index_b"]][item["attribute"]])
                    elif decision["choice"] == "EDIT":
                        if "edit" not in decision:
                            raise ValueError("An EDIT of a field attribute needs the adjudicated value.")
                        fields[item["index_a"]][item["attribute"]] = decision["edit"]
                elif item["kind"] == "FIELD_ONLY_A" and decision["choice"] == "DROP":
                    drop.add(item["index_a"])
                elif item["kind"] == "FIELD_ONLY_B" and decision["choice"] == "KEEP":
                    fields.append(copy.deepcopy(page_b["fields"][item["index_b"]]))
            page["fields"] = [field for index, field in enumerate(fields) if index not in drop]
        page["review"] = {"status": "DRAFT", "annotator_id": None, "reviewer_id": None, "independently_transcribed": False,
                          "critical_fields_checked": False, "reviewed_at": None, "reviewed_content_sha256": None}
        merged["pages"].append(page)
    merged["adjudication"] = {"schema_version": "medtwin.annotation-adjudication-record.v1", "annotations_a_sha256": sha_a,
                              "annotations_b_sha256": sha_b, "worksheet_sha256": worksheet_sha,
                              "decisions_sha256": digest(canonical(decisions)), "adjudicator_id": adjudicator,
                              "annotators": sorted(annotators), "decided_items": len(items),
                              "next_step": "Finalize with review_document_annotations.py --finalize by a final reviewer distinct from the adjudicator."}
    validate(merged)
    return merged


def write_new(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as handle:
        json.dump(value, handle, indent=2, ensure_ascii=False, allow_nan=False)
        handle.write("\n")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("compare", "merge"):
        command = commands.add_parser(name)
        command.add_argument("--a", type=Path, required=True)
        command.add_argument("--b", type=Path, required=True)
        command.add_argument("--out", type=Path, required=True)
        if name == "compare":
            command.add_argument("--annotator-a", required=True)
            command.add_argument("--annotator-b", required=True)
        if name == "merge":
            command.add_argument("--worksheet", type=Path, required=True)
            command.add_argument("--decisions", type=Path, required=True)
    args = parser.parse_args(argv)
    if not private_output(args.out):
        parser.error("Outputs hold transcribed values: write outside the repository or under a git-ignored directory.")
    bundle_a, sha_a = load(args.a)
    bundle_b, sha_b = load(args.b)
    if args.command == "compare":
        agreement, worksheet = compare(bundle_a, bundle_b, sha_a, sha_b, args.annotator_a, args.annotator_b)
        write_new(args.out / "agreement.json", agreement)
        write_new(args.out / "worksheet.json", worksheet)
        print(json.dumps({"worksheet_items": agreement["worksheet_items"], "field_presence_f1": agreement["field_presence_f1"],
                          "worksheet_sha256": digest((args.out / "worksheet.json").read_bytes())}))
        return 0
    worksheet_raw = args.worksheet.read_bytes()
    merged = merge(bundle_a, bundle_b, json.loads(worksheet_raw), json.loads(args.decisions.read_text(encoding="utf-8")),
                   sha_a, sha_b, digest(worksheet_raw))
    write_new(args.out, merged)
    print(json.dumps({"merged_pages": len(merged["pages"]), "decided_items": merged["adjudication"]["decided_items"]}))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        raise SystemExit(f"Adjudication refused: {exc}")
    except OSError:
        raise SystemExit("Adjudication refused: an input was unreadable or the output already exists. Nothing was overwritten.")
