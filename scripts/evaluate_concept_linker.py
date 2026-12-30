"""Score the open concept linker on annotated PubMed abstracts (NCBI disease corpus, BC5CDR), never on their test sets.

Gold identifiers are MeSH and OMIM. A link is correct when Mondo marks the linked concept as equivalent to a gold
identifier of the same mention or document; a broader or narrower concept is wrong. How many wrong document concepts are one
is_a step from a gold concept is counted separately, because MeSH and Mondo cut diseases at different levels. Gold concepts that the terminology does
not hold stay in every denominator, so they count as misses. These are research abstracts: the result says nothing about
accuracy on clinical reports.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
from collections.abc import Callable
from contextlib import closing
from pathlib import Path
from typing import Any

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT / "backend"))

SEALED = re.compile(r"sealed|test[-_ ]?set|testset", re.IGNORECASE)


def read_documents(path: Path) -> list[dict[str, Any]]:
    if any(SEALED.search(part) for part in (path.name, path.parent.name)):
        raise ValueError("SEALED_TEST_SET: only training and development parts may be scored")
    documents: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if match := re.match(r"(\d+)\|([ta])\|(.*)", line):
            if match[2] == "t":  # NCBI's training file holds one abstract twice; each copy keeps its own annotations
                documents.append({"id": match[1], "text": match[3], "mentions": []})
            else:
                documents[-1]["text"] += " " + match[3]
            continue
        fields = line.split("\t")
        if len(fields) < 6 or not fields[1].isdigit() or fields[4] == "Chemical":
            continue
        document, start, end = documents[-1], int(fields[1]), int(fields[2])
        surface = document["text"][start:end]
        if fields[0] != document["id"] or re.sub(r"\W", " ", surface) != re.sub(r"\W", " ", fields[3]):
            raise ValueError(f"OFFSET_MISMATCH:{fields[0]}:{start}")
        identifiers = {item.strip() for item in re.split(r"[|+]", fields[5]) if item.strip() not in {"", "-1"}}
        document["mentions"].append({"start": start, "end": end, "text": surface,
                                     "ids": {item if ":" in item else f"MESH:{item}" for item in identifiers}})
    return documents


def rates(correct: int, predicted: int, found: int, gold: int) -> dict[str, float | None]:
    precision = correct / predicted if predicted else None
    recall = found / gold if gold else None
    f1 = 2 * precision * recall / (precision + recall) if precision and recall else 0.0
    return {"precision": None if precision is None else round(precision, 4), "recall": None if recall is None else round(recall, 4), "f1": round(f1, 4)}


def score(documents: list[dict[str, Any]], *, find: Callable[[str], list[dict[str, Any]]], link: Callable[[str], dict[str, Any]],
          covered: set[str], neighbours: dict[str, set[str]] | None = None) -> dict[str, Any]:
    given = {"linked": 0, "correct": 0, "ambiguous": 0}
    in_text = {"linked": 0, "correct": 0, "ambiguous": 0}
    gold_mentions = with_concept = in_terminology = gold_covered = one_level = 0
    per_document = []
    for document in documents:
        gold = {(item["start"], item["end"]): item["ids"] for item in document["mentions"]}
        gold_mentions += len(document["mentions"])
        for item in document["mentions"]:
            with_concept += bool(item["ids"])
            in_terminology += bool(item["ids"] & covered)
            isolated = link(item["text"])
            given["linked"] += isolated["status"] == "LINKED"
            given["ambiguous"] += isolated["status"] == "AMBIGUOUS"
            given["correct"] += isolated["status"] == "LINKED" and bool(item["ids"] & set(isolated["xrefs"]))
        predicted: dict[str, set[str]] = {}
        for item in find(document["text"]):
            if item["kind"] != "DISEASE":
                continue
            in_text["ambiguous"] += item["link"]["status"] == "AMBIGUOUS"
            if item["link"]["status"] != "LINKED":
                continue
            identifiers = set(item["link"]["xrefs"])
            in_text["linked"] += 1
            in_text["correct"] += bool(gold.get((item["start"], item["end"]), set()) & identifiers)
            predicted[item["link"]["concept_id"]] = identifiers
        wanted = set().union(*gold.values()) if gold else set()
        gold_covered += len(wanted & covered)
        one_level += sum(not ids & wanted and bool((neighbours or {}).get(concept, set()) & wanted) for concept, ids in predicted.items())
        per_document.append({"predicted": len(predicted), "correct": sum(bool(ids & wanted) for ids in predicted.values()),
                             "gold": len(wanted), "gold_found": len(wanted & set().union(*predicted.values())) if predicted else 0})
    total = {key: sum(item[key] for item in per_document) for key in ("predicted", "correct", "gold", "gold_found")}
    return {
        "documents": len(documents),
        "gold": {"mentions": gold_mentions, "mentions_with_a_concept": with_concept, "mentions_whose_concept_is_in_the_terminology": in_terminology,
                 "distinct_document_concepts": total["gold"], "document_concepts_in_the_terminology": gold_covered},
        "given_mentions": {**given, **rates(given["correct"], given["linked"], given["correct"], with_concept)},
        "mentions_in_text": {**in_text, **rates(in_text["correct"], in_text["linked"], in_text["correct"], with_concept)},
        "document_concepts": {"predicted": total["predicted"], "correct": total["correct"], "gold_found": total["gold_found"],
                              **rates(total["correct"], total["predicted"], total["gold_found"], total["gold"])},
        "document_concepts_one_level_away": one_level,
        "per_document": per_document,
    }


def bootstrap_f1(counts: list[dict[str, int]], *, repeats: int = 2000, seed: int = 20261215) -> list[float]:
    """Percentile 95% interval of the document-concept F1, resampling whole documents."""
    generator = random.Random(seed)
    values = []
    for _ in range(repeats):
        sample = generator.choices(counts, k=len(counts))
        total = {key: sum(item[key] for item in sample) for key in ("predicted", "correct", "gold", "gold_found")}
        values.append(rates(total["correct"], total["predicted"], total["gold_found"], total["gold"])["f1"])
    values.sort()
    return [values[int(0.025 * repeats)], values[int(0.975 * repeats) - 1]]


def main() -> int:
    from app.services import concept_index, concept_linker

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path, nargs="+", help="PubTator file of a training or development part")
    parser.add_argument("--index", type=Path, required=True)
    parser.add_argument("--part", choices=("train", "development"), required=True)
    parser.add_argument("--output", type=Path)
    arguments = parser.parse_args()
    concept_index.DB_PATH = arguments.index
    resource = concept_index.status()
    if not resource["available"]:
        raise SystemExit(resource["reason"])
    with closing(concept_index.connect()) as db:
        concepts = {row[0]: (set(json.loads(row[1])), json.loads(row[2])) for row in db.execute("SELECT id, xrefs, parents FROM concepts")}
    covered = set().union(*(xrefs for xrefs, _ in concepts.values()))
    neighbours: dict[str, set[str]] = {}
    for identifier, (xrefs, parents) in concepts.items():
        for parent in parents:
            if parent in concepts:
                neighbours.setdefault(identifier, set()).update(concepts[parent][0])
                neighbours.setdefault(parent, set()).update(xrefs)
    services = PROJECT / "backend" / "app" / "services"
    report = {"schema": "medtwin.concept-linking-evaluation.v1", "part": arguments.part, "index_sha256": resource["index_sha256"],
              "terminologies": {item["name"]: item["version"] for item in resource["sources"]},
              "code_sha256": {name: hashlib.sha256((services / name).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
                              for name in ("concept_index.py", "concept_linker.py")},
              "corpora": {}}
    for path in arguments.corpus:
        result = score(read_documents(path), find=concept_linker.find_mentions, link=concept_linker.link_mention, covered=covered,
                       neighbours=neighbours)
        result["document_concepts"]["f1_95_interval"] = bootstrap_f1(result.pop("per_document"))
        report["corpora"][path.name] = {"sha256": hashlib.sha256(path.read_bytes()).hexdigest(), **result}
    text = json.dumps(report, indent=1) + "\n"
    if arguments.output:
        if arguments.output.exists():
            raise SystemExit("The output exists; a recorded evaluation is never overwritten.")
        arguments.output.write_text(text, encoding="utf-8", newline="\n")
    print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
