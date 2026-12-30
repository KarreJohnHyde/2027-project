"""Build the local open concept index from pinned Mondo, Human Disease Ontology and Uberon releases.

Keeps current human terms only, with their names, synonyms, cross-references (MeSH, OMIM and Disease Ontology identifiers
that Mondo marks as equivalent) and the organs a disease definition names. Where Mondo names an equivalent Disease Ontology
concept, that concept's preferred name fills a gap ("hypertension"); it never takes a name away from another Mondo concept,
but a name the two ontologies give to unrelated diseases is stored for both, so it reads as ambiguous.
SNOMED CT and UMLS identifiers are left out: their terms need a licence of their own. The index is a local file (data/ is not
tracked); its manifest holds the source digests, licences, attribution and every name left out by hand.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import tempfile
from collections import defaultdict
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.concept_index import (
    DEFAULT_PATH,
    NOTICE,
    SCHEMA,
    order_key,
    phrase_key,
    tokens,
)

# Digests GitHub publishes for the release assets, checked on 15 December 2026.
EXPECTED = {"mondo": "925a531c463303ea2c00e00ba9c9b36a9651ffcea288134f0bc5c40ee50d65b9",
            "uberon": "1f119822dc2dfd7acf973fa1534e692d971064caecae6b7701d3221f1810a397",
            "doid": "a523b71c85de855451cc70f0b19a2c244af642dcfed4f22539b130df0b629438"}
SOURCES = {
    "mondo": {"name": "Mondo Disease Ontology", "licence": "CC-BY-4.0", "licence_url": "https://creativecommons.org/licenses/by/4.0/",
              "url": "https://github.com/monarch-initiative/mondo/releases/download/v2026-12-01/mondo.obo",
              "attribution": "Mondo Disease Ontology, Monarch Initiative"},
    "uberon": {"name": "Uberon", "licence": "CC-BY-3.0", "licence_url": "https://creativecommons.org/licenses/by/3.0/",
               "url": "https://github.com/obophenotype/uberon/releases/download/v2026-11-05/uberon-basic.obo",
               "attribution": "Uberon multi-species anatomy ontology"},
    "doid": {"name": "Human Disease Ontology", "licence": "CC0-1.0", "licence_url": "https://creativecommons.org/publicdomain/zero/1.0/",
             "url": "https://raw.githubusercontent.com/DiseaseOntology/HumanDiseaseOntology/15b461c7805b044064c1fa436fa90c7bfb99bc00/src/ontology/doid-base.obo",
             "attribution": "Human Disease Ontology, University of Maryland School of Medicine"},
}
HUMAN_DISEASE = "MONDO:0700096"
OPEN_XREFS = ("MESH:", "OMIM:", "DOID:")
GROUPING_SUBSETS = {"upper_level", "non_informative", "grouping_class"}
# Synonym types the three headers declare; the OMO identifiers are the same types written as ontology terms.
ABBREVIATION_TYPES = {"ABBREVIATION", "OMO:0003000", "OMO:0003012"}
REJECTED_TYPES = {"DUBIOUS", "OMO:0003002", "MISSPELLING", "OMO:0003006", "NON_HUMAN", "EXCLUDE", "INCONSISTENT", "NON_AMNIOTE",
                  "NON_MAMMAL", "BRAIN_NAME_ABV", "HOMOLOGY", "PENDING_REVIEW"}
# Synonyms Mondo calls exact that would mislead in a report, by reason. Found by reading every one-word synonym, the short ones
# without a disease word, and the linker's errors on the training corpora (15 December 2026). A preferred name is never removed.
LEFT_OUT = {
    "names an organ, tissue, cell or organism, not the disease": (
        "hypophysis", "hypophysis cerebri", "nervous system, pituitary", "epididymis", "epididymal", "subcutis", "gland, seminal vesicle",
        "seminal sacs", "reticuloendothelial cells", "branchial cleft", "homunculus", "fetal circulation", "amyloid", "Borrelia", "Pneumocystis"),
    "names a finding with other causes than this disease": (
        "papilledema", "optic disc edema", "optic disk edema", "optic papilla edema", "choked disc", "choked disk",
        "papilledema associated with increased intracranial pressure", "papilledema associated with decreased intraocular pressure",
        "increased intracranial pressure associated papilledema", "decreased intraocular pressure associated papilledema",
        "osteolysis", "osteolytic lesion", "basal ganglia calcification", "enlarged vestibular aqueduct", "calculus", "hygroma", "torticollis",
        "genu recurvatum", "short achilles tendon", "short tendo calcaneus", "plantar flexion contracture", "myonecrosis", "iron overload",
        "organizing pneumonia", "kidney cyst", "renal cyst", "keratotic plaque", "dysphasia", "cervical aortic arch", "intestinal malrotation", "secondary Raynaud phenomenon"),
    "names a different condition": (
        "chronic allograft nephropathy", "dysplastic nevus", "atypical nevus", "Clark nevus", "lentiginous nevus",
        "nevus with architectural disorder", "nevus with architectural disorder and cytologic atypia of melanocytes", "perinatal depression", "birth depression", "social cognition", "silver staining"),
    "is an everyday word or an adjective in a report": (
        "sterile", "infectious", "hyperplastic", "hypersensitive", "dependence", "drug withdrawal", "mole", "mono", "bends", "deletion 11p13"),
}
# Structure names that are everyday words in a report ("came back", "meniscal tear", "the sole finding").
EVERYDAY_WORDS = {"back", "tear", "sole"}
SHORT_NAMES = {"flu"}
# The Uberon term behind each MedTwin anatomy system. "hybrid" is a view of the whole body, so nothing maps to it.
SYSTEM_ANCHORS = {"UBERON:0000948": "heart", "UBERON:0002048": "lungs", "UBERON:0000955": "brain", "UBERON:0002107": "liver",
                  "UBERON:0001264": "pancreas", "UBERON:0000160": "intestines", "UBERON:0002113": "kidneys",
                  "UBERON:0001016": "nervous", "UBERON:0001434": "skeletal"}
REASONS = {(order_key(words) or phrase_key(words)): reason for reason, labels in LEFT_OUT.items()
           for words in ([token.key for token in tokens(label)] for label in labels)}
SCOPES = ("NAME", "EXACT", "EQUIVALENT", "NARROW", "BROAD", "RELATED")
SYNONYM = re.compile(r'"((?:[^"\\]|\\.)*)" (EXACT|NARROW|BROAD|RELATED)((?: [\w:.-]+)*) \[')
ABBREVIATION = re.compile(r"(?=(?:.*[A-Z]){2})[A-Za-z0-9][A-Za-z0-9/-]{1,6}")


def stanzas(path: Path) -> Iterator[dict[str, list[str]]]:
    term: dict[str, list[str]] | None = None
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            line = line.rstrip("\n")
            if line.startswith("["):
                if term:
                    yield term
                term = defaultdict(list) if line == "[Term]" else None
            elif term is not None and ": " in line:
                field, value = line.split(": ", 1)
                term[field].append(value)
    if term:
        yield term


def release(path: Path) -> str:
    with path.open(encoding="utf-8") as stream:
        for line in stream:
            if line.startswith("data-version: ") and (found := re.search(r"\d{4}-\d\d-\d\d", line)):
                return found.group()
            if line.startswith("["):
                break
    raise ValueError(f"No data-version in {path.name}")


def related(term: dict[str, list[str]], *relations: str) -> list[str]:
    """Targets of `is_a` and of the named relations, from relationship and intersection_of lines."""
    found = [value.split()[0] for value in term.get("is_a", [])] if "is_a" in relations else []
    for value in term.get("relationship", []) + term.get("intersection_of", []):
        parts = value.split()
        if parts[0] in relations and len(parts) > 1:
            found.append(parts[1])
    return list(dict.fromkeys(found))


def levels(start: str, parents: dict[str, list[str]]) -> Iterator[list[str]]:
    """The term itself, then its ancestors one step further away each time."""
    seen, level = {start}, [start]
    while level:
        yield level
        level = [item for item in dict.fromkeys(parent for node in level for parent in parents.get(node, [])) if item not in seen]
        seen.update(level)


def nearest_system(identifier: str, parents: dict[str, list[str]]) -> str | None:
    """The MedTwin system of the nearest anchor; two at the same distance decide nothing."""
    for level in levels(identifier, parents):
        if systems := {SYSTEM_ANCHORS[item] for item in level if item in SYSTEM_ANCHORS}:
            return systems.pop() if len(systems) == 1 else None
    return None


def is_code(label: str, *, anatomy: bool) -> bool:
    """Short codes ("Mk", "r7", "AIDS") count only in their written case; "rib" and "flu" are words."""
    if len(label) <= 3 and label not in SHORT_NAMES and not (anatomy and label.islower() and label.isalpha()):
        return True
    return len(label) <= 4 and any(letter.isdigit() for letter in label) or bool(ABBREVIATION.fullmatch(label))


def names(term: dict[str, list[str]], *, anatomy: bool) -> Iterator[tuple[str, str, bool]]:
    """(label, scope, is an abbreviation) for every name worth keeping."""
    yield term["name"][0], "NAME", is_code(term["name"][0], anatomy=anatomy)
    for value in term.get("synonym", []):
        match = SYNONYM.match(value)
        if not match:
            continue
        label, scope, types = re.sub(r"\\(.)", r"\1", match[1]), match[2], set(match[3].split())
        if types & REJECTED_TYPES:
            continue
        yield label, "RELATED" if "AMBIGUOUS" in types else scope, bool(types & ABBREVIATION_TYPES) or is_code(label, anatomy=anatomy)


def words_of(label: str) -> list[str]:
    return [token.key for token in tokens(label)]


def build(paths: dict[str, Path], output: Path, *, expected: dict[str, str] | None = None) -> dict:
    digests = {name: hashlib.sha256(path.read_bytes()).hexdigest() for name, path in paths.items()}
    if digests != (expected or EXPECTED):
        raise ValueError("A release file does not match its reviewed SHA-256; refusing to build")

    def current(name: str, prefix: str) -> dict[str, dict[str, list[str]]]:
        return {term["id"][0]: term for term in stanzas(paths[name]) if term["id"][0].startswith(prefix) and "is_obsolete" not in term}

    anatomy, diseases, equivalents = current("uberon", "UBERON:"), current("mondo", "MONDO:"), current("doid", "DOID:")
    part_parents = {key: related(term, "is_a", "part_of") for key, term in anatomy.items()}
    disease_parents = {key: related(term, "is_a") for key, term in diseases.items()}

    def locations(identifier: str) -> list[dict]:
        """Organs named by the nearest definition that names any."""
        for level in levels(identifier, disease_parents):
            found = sorted({place for item in level for place in related(diseases.get(item, {}), "disease_has_location") if place in anatomy})
            if found:
                return [{"concept_id": place, "name": anatomy[place]["name"][0], "system": nearest_system(place, part_parents)} for place in found]
        return []

    concepts: list[tuple] = []
    terms: dict[tuple[str, str, str], tuple] = {}
    structure_names: set[str] = set()
    left_out: list[dict[str, str]] = []

    def add(identifier: str, label: str, scope: str, abbreviation: bool) -> None:
        """One row per key and concept: its strongest scope, and a written-out name before an abbreviation."""
        words = words_of(label)
        row, key = (SCOPES.index(scope), abbreviation, label), (phrase_key(words), identifier, label if abbreviation else "")
        if words and (key not in terms or row < terms[key][:3]):
            terms[key] = (*row, "" if abbreviation else order_key(words), len(words))

    for identifier, term in sorted({**diseases, **anatomy}.items(), reverse=True):  # structures first: their names are reserved
        if identifier in diseases:
            if not any(HUMAN_DISEASE in level for level in levels(identifier, disease_parents)):
                continue
            parents = [item for item in disease_parents[identifier] if item in diseases]
            places = locations(identifier)
            systems = {place["system"] for place in places}
            system = systems.pop() if len(systems) == 1 else None
            xrefs = sorted({value.split()[0] for value in term.get("xref", [])
                            if value.startswith(OPEN_XREFS) and '"MONDO:equivalentTo"' in value})
            kind = "DISEASE"
        else:
            subsets = {value.split()[0] for value in term.get("subset", [])}
            human = "human_reference_atlas" in subsets or any(value.startswith("FMA:") for value in term.get("xref", []))
            if not human or subsets & GROUPING_SUBSETS:
                continue
            parents, places, system, xrefs, kind = [], [], nearest_system(identifier, part_parents), [], "ANATOMY"
        concepts.append((identifier, kind, term["name"][0], json.dumps(xrefs), json.dumps(places), system, json.dumps(parents)))
        for label, scope, abbreviation in names(term, anatomy=kind == "ANATOMY"):
            key = phrase_key(words_of(label))
            if kind == "ANATOMY":
                if key in EVERYDAY_WORDS:
                    continue
                if scope in ("NAME", "EXACT") and not abbreviation:
                    structure_names.add(key)
            elif scope != "NAME" and (reason := REASONS.get(order_key(words_of(label)) or key)):
                left_out.append({"concept_id": identifier, "name": label, "reason": reason})
                continue
            elif key in structure_names and not abbreviation:
                continue
            add(identifier, label, scope, abbreviation)
    owners: dict[str, set[str]] = defaultdict(set)
    for (key, identifier, _), (rank, abbreviation, *_) in terms.items():
        if rank <= SCOPES.index("EXACT") and not abbreviation:
            owners[key].add(identifier)

    def unrelated(one: str, other: str) -> bool:
        return not any(one in level for level in levels(other, disease_parents)) and not any(other in level for level in levels(one, disease_parents))

    for identifier, kind, _, xrefs, *_ in concepts:
        for equivalent in (equivalents[item] for item in json.loads(xrefs) if item in equivalents):
            for label, scope, abbreviation in names(equivalent, anatomy=False):
                key = phrase_key(words_of(label))
                wanted = scope == "NAME" or scope == "EXACT" and abbreviation
                if key in structure_names and not abbreviation:
                    continue
                if wanted and key not in owners and (key, identifier, label) not in terms:
                    add(identifier, label, "EQUIVALENT", abbreviation)
                elif scope == "NAME" and not abbreviation and all(unrelated(identifier, owner) for owner in owners.get(key, [identifier])):
                    add(identifier, label, "EXACT", abbreviation)
    concepts.sort()
    manifest = {"schema_version": SCHEMA, "concept_count": len(concepts), "term_count": len(terms),
                "kinds": {kind: sum(item[1] == kind for item in concepts) for kind in ("DISEASE", "ANATOMY")},
                "max_words": max(item[4] for item in terms.values()),
                "sources": [{**SOURCES[name], "version": release(paths[name]), "sha256": digests[name]} for name in paths],
                "filters": "Current human terms; no veterinary, dubious or misspelled names; SNOMED CT and UMLS identifiers left out",
                "names_left_out": sorted(left_out, key=lambda item: (item["concept_id"], item["name"])),
                "notice": NOTICE}
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output.parent, suffix=".sqlite3", delete=False) as stream:
        temporary = Path(stream.name)
    try:
        with closing(sqlite3.connect(temporary)) as db:
            db.executescript(
                "CREATE TABLE metadata(key TEXT PRIMARY KEY, value TEXT NOT NULL);"
                "CREATE TABLE concepts(id TEXT PRIMARY KEY, kind TEXT, name TEXT, xrefs TEXT, locations TEXT, system TEXT, parents TEXT) WITHOUT ROWID;"
                "CREATE TABLE terms(key TEXT, order_key TEXT, concept_id TEXT, label TEXT, scope TEXT, abbreviation INTEGER);")
            db.executemany("INSERT INTO concepts VALUES(?,?,?,?,?,?,?)", concepts)
            db.executemany("INSERT INTO terms VALUES(?,?,?,?,?,?)", [
                (key, order, identifier, label, SCOPES[rank], int(abbreviation))
                for (key, identifier, _), (rank, abbreviation, label, order, _) in sorted(terms.items())])
            db.execute("CREATE INDEX terms_key ON terms(key)")
            db.execute("CREATE INDEX terms_order ON terms(order_key)")
            db.execute("INSERT INTO metadata VALUES('manifest', ?)", (json.dumps(manifest, sort_keys=True),))
            db.commit()
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in EXPECTED:
        parser.add_argument(f"--{option}", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=DEFAULT_PATH)
    arguments = parser.parse_args()
    if arguments.output.exists():
        raise SystemExit("The output exists; choose a new file, then replace the old index once it has been reviewed.")
    print(json.dumps(build({name: getattr(arguments, name) for name in EXPECTED}, arguments.output), indent=2))
