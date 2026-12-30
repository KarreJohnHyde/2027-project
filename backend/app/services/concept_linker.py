"""Open concept linking: disease and anatomy names in a report, linked to Mondo and Uberon concepts.

A secondary reading, like the NER models: it never changes a rule statement or the report label. Matching is by name
(longest first, then the same name reworded), so every link can be traced to a published name or synonym. In "mitral and
aortic stenosis" the word "mitral" links too, because the phrase names both.
Nothing is forced:
- a name two concepts share is AMBIGUOUS and lists both;
- a name the terminologies only call related, narrower or broader is UNLINKED with those concepts as candidates;
- an abbreviation links only where the text itself spells it out; otherwise it is listed as unresolved;
- a concept is placed in a MedTwin anatomy system only when its definition names organs of exactly one.

MEDTWIN_CONCEPT_LINKER: "auto" (default) runs it wherever the index exists (scripts/build_concept_index.py), "off" turns
it off. docs/validation/OPEN_CONCEPT_LINKING.md holds its measured accuracy and limits.
"""
from __future__ import annotations

import os
import re
from collections.abc import Iterable
from itertools import pairwise
from typing import Any

from app.services import concept_index
from app.services.concept_index import (
    ORDER_FREE,
    WORD,
    Token,
    head,
    order_key,
    phrase_key,
    tokens,
)

VALIDATION_STATUS = "EVALUATED_ON_PUBMED_ABSTRACTS_NOT_ON_CLINICAL_REPORTS"
MAX_WORDS = 12
MAX_CANDIDATES = 5
MAX_LISTED = 200
# Names of the whole category. They appear in most reports and say nothing about which disease is meant.
GENERIC = {phrase_key(token.key for token in tokens(name)) for name in (
    "disease", "diseases", "disorder", "condition", "medical condition", "human disease", "syndrome", "illness", "disease or disorder")}
GENERIC_ORDERS = {order_key(key.split()) for key in GENERIC} - {""}
# Ordinary words that are also an eponym or an acronym: "Still disease", "adult ALL", "ADULT syndrome", "Hers disease".
ORDINARY_WORDS = {"adult", "all", "as", "best", "cap", "charge", "child", "cousin", "cross", "good", "grave", "helix", "her", "image",
                  "linked", "little", "mass", "master", "mind", "minor", "pass", "pen", "short", "still", "well", "wild", "young"}
# A sentence that uses the word in its other sense ("ST depression", "subcutaneous emphysema", the heading "Allergies:").
OTHER_SENSE = {
    "emphysema": re.compile(r"\b(?:subcutaneous|surgical|mediastinal|orbital|soft[- ]tissue)\b", re.IGNORECASE),
    "allergy": re.compile(r"\ballerg(?:y|ies)\s*:", re.IGNORECASE),
    "depression": re.compile(
    r"\b(?:ST|PR|J|T|V[1-6]|CNS|mm|(?i:segments?|waves?|leads?|respiratory|respiration|cardiovascular|cardiac|myocardial|circulatory|"
    r"marrow|consciousness|skull|fracture|reflex\w*))\b")}
GENE = re.compile(r"\)?\s+(?:tumou?r[- ]suppressor\s+)?(?:genes?|proteins?|m?RNA|cDNA|locus|loci|promoters?|transcripts?|alleles?)\b", re.IGNORECASE)
ADJECTIVE = re.compile(r"(?:al|ic|ar|ous|ary)$")
PHRASE_GOES_ON = re.compile(r"\s+(?!(?:and|or|with|without|in|of|at|on|to|for|from|by|is|was|are|were|has|had|that|which|who|as|due)\b)[^\W\d_]")
# "anemia-free" and "non-anemia" name the concept without asserting it, and the sentence rules do not read inside a word.
PREFIXES, SUFFIXES = {"non", "anti"}, {"free", "like", "negative", "naive"}
MATCHES = {"NAME": "NAME", "EXACT": "EXACT_SYNONYM", "EQUIVALENT": "EQUIVALENT_CONCEPT_NAME"}
MAX_SHARED_HEAD_WORDS = 3
JOIN = re.compile(r"[^\S\n]*(?:\n[^\S\n]*)?|\s?[-\u2010\u2011\u2013/]\s?|,[^\S\n]*(?:\n[^\S\n]*)?")
SHORT_FORM = re.compile(r"\(\s*([A-Za-z0-9][\w/-]{1,9})\s*\)")


def mode() -> str:
    return os.getenv("MEDTWIN_CONCEPT_LINKER", "auto").strip().lower()


def enabled() -> bool:
    return mode() != "off" and concept_index.status()["available"]


def _candidates(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    listed: dict[str, dict[str, Any]] = {}
    for row in rows:
        listed.setdefault(row["concept_id"], {"concept_id": row["concept_id"], "name": row["name"], "scope": row["scope"]})
    return list(listed.values())[:MAX_CANDIDATES]


def _unlinked(rows: Iterable[dict[str, Any]] = ()) -> dict[str, Any]:
    return {"status": "UNLINKED", "concept_id": None, "candidates": _candidates(rows)}


def _resolve(rows: list[dict[str, Any]], match: str | None = None) -> dict[str, Any]:
    """A concept's own name outranks another concept's synonym; what is still shared stays ambiguous."""
    for scope, reason in MATCHES.items():
        best = [row for row in rows if row["scope"] == scope]
        identifiers = {row["concept_id"] for row in best}
        if len(identifiers) == 1:
            concept = concept_index.concept(identifiers.pop())
            return {"status": "LINKED", **concept, "match": match or reason, "candidates": []}
        if identifiers:
            return {"status": "AMBIGUOUS", "concept_id": None, "candidates": _candidates(best)}
    return _unlinked(rows)


def _ordinary(label: str, surface: str) -> bool:
    """The text uses an ordinary word where the name has an eponym or an acronym ("her disease", "still disease", "all adult")."""
    plain = [word for word in WORD.findall(surface) if word in ORDINARY_WORDS]
    written = WORD.findall(label) if plain else []
    return any(word not in written and not (word.capitalize() in written and len(written) > 2) for word in plain)


def _written_out(rows: Iterable[dict[str, Any]], surface: str = "") -> list[dict[str, Any]]:
    return [row for row in rows if not row["abbreviation"] and not _ordinary(row["label"], surface)]


def _reworded(rows: Iterable[dict[str, Any]], surface: str) -> list[dict[str, Any]]:
    """The same words in another order name the same thing only with the same head ("disease chromosome" is a chromosome)."""
    return [row for row in _written_out(rows, surface) if head(row["label"]) == head(surface)]


def _as_written(rows: Iterable[dict[str, Any]], surface: str) -> list[dict[str, Any]]:
    """Abbreviations count only in their written case: "MS" is not "ms" and "ALL" is not "all"."""
    return [row for row in rows if row["abbreviation"] and row["label"] == surface]


def _short_form(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Linked only where it is a concept's preferred name ("AIDS"); any other abbreviation can mean something unlisted."""
    preferred = [row for row in rows if row["scope"] == "NAME"]
    return _resolve(preferred) if preferred else {"status": "AMBIGUOUS", "concept_id": None, "candidates": _candidates(rows)}


def link_mention(mention: str) -> dict[str, Any]:
    """The concept one phrase names, read without its context."""
    words = [token.key for token in tokens(mention)]
    key = phrase_key(words)
    if not key or key in GENERIC or order_key(words) in GENERIC_ORDERS:
        return _unlinked()
    rows = concept_index.lookup([key]).get(key, [])
    link = _resolve(_written_out(rows, mention))
    if link["status"] == "UNLINKED" and (short := _as_written(rows, mention.strip())):
        return _short_form(short)
    if link["status"] == "UNLINKED" and (reordered := order_key(words)):
        moved = _resolve(_reworded(concept_index.lookup([reordered], any_order=True).get(reordered, []), mention), "REWORDED")
        if moved["status"] != "UNLINKED" or not link["candidates"]:
            return moved
    return link


def _spells(short: str, long: str) -> bool:
    """Schwartz and Hearst (2003): the short form's characters appear in order in the long form, its first one starting a word."""
    position = len(long) - 1
    for index in range(len(short) - 1, -1, -1):
        wanted = short[index].lower()
        if not wanted.isalnum():
            continue
        while position >= 0 and (long[position].lower() != wanted or (index == 0 and position > 0 and long[position - 1].isalnum())):
            position -= 1
        if position < 0:
            return False
        position -= 1
    return True


def _windows(words: list[Token], text: str, limit: int) -> list[tuple[int, int, bool]]:
    """(first word, last word, contains a comma) for every run of words one name could cover."""
    joins = [text[left.end:right.start] for left, right in pairwise(words)]
    found = []
    for first in range(len(words)):
        comma = False
        for last in range(first, min(first + limit, len(words))):
            if last > first:
                if not JOIN.fullmatch(joins[last - 1]):
                    break
                comma = comma or "," in joins[last - 1]
            found.append((first, last, comma))
    return found


def _inside_compound(words: list[Token], text: str, first: int, last: int) -> bool:
    before = first > 0 and words[first - 1].key in PREFIXES and text[words[first - 1].end:words[first].start] == "-"
    after = last + 1 < len(words) and words[last + 1].key in SUFFIXES and text[words[last].end:words[last + 1].start] == "-"
    start, end = words[first].start, words[last].end
    part_of_code = end - start <= 4 and (text[max(0, start - 1):start] == "-" or re.match(r"-[^\W_]", text[end:end + 2]) is not None)
    return before or after or part_of_code


def _other_sense(text: str, key: str, start: int, end: int) -> bool:
    pattern = OTHER_SENSE.get(key)
    if pattern is None:
        return False
    before = max(text.rfind(mark, 0, start) for mark in (". ", "\n", ";")) + 1
    after = min((position for mark in (". ", "\n", ";") if (position := text.find(mark, end)) >= 0), default=len(text))
    return pattern.search(text, before, after) is not None


def _shared_heads(words: list[Token], text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int, list[dict[str, Any]]]]:
    """"mitral and aortic stenosis": the words before the conjunction, read with the end of the name that follows it."""
    wanted: dict[tuple[int, int], list[str]] = {}
    for first, last in spans:
        conjunction = first - 1
        if conjunction > 0 and words[conjunction].key == "or" and words[conjunction - 1].key == "and":
            conjunction -= 1
        if conjunction < 1 or words[conjunction].key not in {"and", "or"} or not re.fullmatch(r"\s+", text[words[conjunction - 1].end:words[conjunction].start]):
            continue
        heads = [[word.key for word in words[cut:last + 1]] for cut in range(first + 1, last + 1)]
        for start in range(max(0, conjunction - MAX_SHARED_HEAD_WORDS), conjunction):
            own = words[start:conjunction]
            joined = all(re.fullmatch(r"\s+|-", text[left.end:right.start]) for left, right in pairwise(own))
            if joined and not (start > 0 and words[start - 1].key in ORDER_FREE):
                wanted[start, conjunction - 1] = [phrase_key([*(word.key for word in own), *head]) for head in heads]
    rows = concept_index.lookup(key for keys in wanted.values() for key in keys)
    found = []
    for span, keys in wanted.items():
        named = next((kept for key in keys if (kept := [row for row in _written_out(rows.get(key, [])) if row["scope"] in MATCHES and row["kind"] == "DISEASE"])), None)
        if named:
            found.append((*span, named))
    return found


def _definitions(text: str, mentions: list[dict[str, Any]]) -> dict[str, list[tuple[int, dict[str, Any] | None]]]:
    """Short form -> where the text defines it, and the link of its long form (None: it stands for something else)."""
    found: dict[str, list[tuple[int, dict[str, Any] | None]]] = {}
    for match in SHORT_FORM.finditer(text):
        short = match[1]
        if sum(letter.isupper() for letter in short) < 2:
            continue
        before = text[:match.start()].rstrip()
        long_form = next((item for item in mentions if item["end"] == len(before) and _spells(short, item["text"])), None)
        if long_form:
            found.setdefault(short, []).append((match.start(1), long_form["link"]))
        elif _spells(short, " ".join(re.split(r"[.;:\n]", before)[-1].split()[-min(len(short) + 5, 2 * len(short)):])):
            found.setdefault(short, []).append((match.start(1), None))
    for item in mentions:  # "MS (multiple sclerosis)"
        match = re.search(r"([A-Za-z0-9][\w/-]{1,9})\s*\(\s*$", text[max(0, item["start"] - 16):item["start"]])
        if match and text[item["end"]:item["end"] + 1] == ")" and sum(letter.isupper() for letter in match[1]) >= 2 and _spells(match[1], item["text"]):
            found.setdefault(match[1], []).append((max(0, item["start"] - 16) + match.start(1), item["link"]))
    return {short: sorted(entries, key=lambda entry: entry[0]) for short, entries in found.items()}


def _in_capitals(text: str, start: int, end: int) -> bool:
    """In a line typed in capitals, "ALL" is a word rather than an abbreviation."""
    line = text[text.rfind("\n", 0, start) + 1:(text.find("\n", end) + 1 or len(text) + 1) - 1]
    rest = [letter for letter in line.replace(text[start:end], "", 1) if letter.isalpha()]
    return bool(rest) and sum(letter.isupper() for letter in rest) > 0.6 * len(rest)


def find_mentions(text: str) -> list[dict[str, Any]]:
    """Non-overlapping names in text order: {text, start, end, kind, abbreviation, link}."""
    words = tokens(text)
    windows = _windows(words, text, min(MAX_WORDS, concept_index.status().get("max_words") or MAX_WORDS))
    keys = {(first, last): phrase_key(word.key for word in words[first:last + 1]) for first, last, _ in windows}
    orders = {(first, last): order_key(word.key for word in words[first:last + 1]) for first, last, comma in windows
              if not comma and not {words[first].key, words[last].key} & ORDER_FREE}
    exact = concept_index.lookup(keys.values())
    reordered = concept_index.lookup(orders.values(), any_order=True)

    proposals, short_forms = [], []
    for first, last, _ in windows:
        rows = exact.get(keys[first, last], [])
        start, end = words[first].start, words[last].end
        order = orders.get((first, last), "")
        if keys[first, last] in GENERIC or order in GENERIC_ORDERS or _other_sense(text, keys[first, last], start, end):
            continue
        cut_short = ADJECTIVE.search(words[last].key) and PHRASE_GOES_ON.match(text, end)
        moved = [] if cut_short else _reworded(reordered.get(order, []), text[start:end])
        for rank, found, match in ((0, _written_out(rows, text[start:end]), None), (1, moved, "REWORDED")):
            found = [row for row in found if row["scope"] in MATCHES]
            if found:
                proposals.append((first - last, rank, first, last, found, match))
                break
        if short := _as_written(rows, text[start:end]):
            short_forms.append((first, last, short))
    taken: set[int] = set()
    mentions: list[dict[str, Any]] = []

    def add(first: int, last: int, rows: list[dict[str, Any]], link: dict[str, Any], abbreviation: bool) -> None:
        taken.update(range(first, last + 1))
        start, end = words[first].start, words[last].end
        kind = link.get("kind") or ("DISEASE" if any(row["kind"] == "DISEASE" for row in rows) else "ANATOMY")
        mentions.append({"text": text[start:end], "start": start, "end": end, "kind": kind, "abbreviation": abbreviation, "link": link})

    names = []
    for _, _, first, last, found, match in sorted(proposals, key=lambda item: item[:4]):
        if taken.isdisjoint(range(first, last + 1)):
            if _inside_compound(words, text, first, last):
                taken.update(range(first, last + 1))
                continue
            add(first, last, found, _resolve(found, match), False)
            if mentions[-1]["kind"] == "DISEASE" and last > first:
                names.append((first, last))
    for first, last, found in sorted(_shared_heads(words, text, names), key=lambda item: (item[0] - item[1], item[0])):
        start, end = words[first].start, words[last].end
        inside = [item for item in mentions if item["start"] < end and item["end"] > start]
        if any(item["kind"] != "ANATOMY" or item["start"] < start or item["end"] > end for item in inside):
            continue  # "breast" alone is a structure; in "breast and ovarian cancer" it names the disease
        mentions[:] = [item for item in mentions if item not in inside]
        add(first, last, found, _resolve(found, "SHARED_HEAD"), False)

    defined = _definitions(text, mentions)
    unresolved = {(first, last): rows for first, last, rows in short_forms}
    by_start = {word.start: index for index, word in enumerate(words)}
    for short, entries in defined.items():
        for match in re.finditer(rf"(?<![^\W_]){re.escape(short)}(?:s)?(?![^\W_])", text):
            first = by_start.get(match.start())
            if first is None:
                continue
            last = first
            while last + 1 < len(words) and words[last + 1].start < match.end():
                last += 1
            earlier = [link for position, link in entries if position <= match.start()]
            link = earlier[-1] if earlier else entries[0][1] if len(entries) == 1 else None
            for span in [span for span in unresolved if span[0] <= last and span[1] >= first]:
                unresolved.pop(span)
            if link and not GENE.match(text, match.end()) and taken.isdisjoint(range(first, last + 1)) and not _inside_compound(words, text, first, last):
                add(first, last, [{"kind": "DISEASE"}], {**link, "match": "ABBREVIATION_DEFINED_IN_TEXT"}, True)
    for (first, last), rows in unresolved.items():
        if (taken.isdisjoint(range(first, last + 1)) and not _in_capitals(text, words[first].start, words[last].end)
                and not _inside_compound(words, text, first, last)):
            add(first, last, rows, _short_form(rows), True)
    return sorted(mentions, key=lambda item: item["start"])


def _link_cue(link: dict[str, Any]) -> dict[str, Any]:
    if link["status"] == "LINKED":
        text = f"{link['concept_id']} {link['name']}"
    elif link["status"] == "AMBIGUOUS":
        text = f"{len(link['candidates'])} possible concepts"
    else:
        text = "No matching concept"
    return {"type": "CONCEPT_LINK", "text": text[:128], "start": None, "end": None, "link": link}


def yield_to_rules(statements: list[dict[str, Any]], rule_statements: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drops the organ of a mention that a rule statement already covers, so one finding is not placed twice."""
    spans = [(item["entity_start"], item["entity_end"]) for item in rule_statements
             if isinstance(item.get("entity_start"), int) and isinstance(item.get("entity_end"), int)]
    for statement in statements:
        if any(start < statement["entity_end"] and end > statement["entity_start"] for start, end in spans):
            statement["anatomy_system"] = None
    return statements


def _side(text: str, start: int) -> str | None:
    match = re.search(r"\b(left|right)\s+$", text[max(0, start - 8):start], re.IGNORECASE)
    return match[1].lower() if match else None


def concept_statements(text: str, rule_statements: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """One MODEL_CONCEPT statement per disease mention, with the rule extractor's context for its sentence, and the
    provenance: terminology releases, counts, anatomical names and abbreviations the text never spells out."""
    from app.services.scispacy_adapter import entity_statements
    from app.services.terminology import resolve_atlas_structure

    resource = concept_index.status()
    versions = {item["name"]: item["version"] for item in resource["sources"]}
    mentions = find_mentions(text)
    unresolved = [item for item in mentions if item["abbreviation"] and item["link"].get("match") is None]
    anatomy = [item for item in mentions if item["kind"] == "ANATOMY" and item not in unresolved]
    diseases = [item for item in mentions if item["kind"] == "DISEASE" and item not in unresolved]
    links = {(item["start"], item["end"]): item["link"] for item in diseases}
    statements = entity_statements(text, [
        {"start": item["start"], "end": item["end"], "text": item["text"], "category": "MODEL_CONCEPT", "cue": None,
         "extra_cues": [_link_cue(item["link"])], "extractor_version": f"concepts:mondo-{versions['Mondo Disease Ontology']}"[:32]}
        for item in diseases])
    for statement in statements:
        statement["entity"] = " ".join(statement["entity"].split())
        statement["anatomy_system"] = links[statement["entity_start"], statement["entity_end"]].get("system")
    counts = {"linked": sum(link["status"] == "LINKED" for link in links.values()),
              "ambiguous": sum(link["status"] == "AMBIGUOUS" for link in links.values()),
              "unresolved_abbreviations": len(unresolved), "anatomy": len(anatomy)}

    def structure(item: dict[str, Any]) -> str | None:
        record = resolve_atlas_structure(item["link"].get("name"), _side(text, item["start"]))
        return record["id"] if record else None

    return yield_to_rules(statements, rule_statements), {
        "status": "COMPLETED", "counts": counts, "validation_status": VALIDATION_STATUS,
        "terminologies": [{key: item[key] for key in ("name", "version", "licence", "licence_url", "url", "attribution")} for item in resource["sources"]],
        "index_sha256": resource["index_sha256"],
        "anatomy": [{"text": item["text"], "start": item["start"], "end": item["end"], "status": item["link"]["status"],
                     "concept_id": item["link"]["concept_id"], "name": item["link"].get("name"), "system": item["link"].get("system"),
                     "side": _side(text, item["start"]), "atlas_structure_id": structure(item)} for item in anatomy[:MAX_LISTED]],
        "unresolved_abbreviations": [{"text": item["text"], "start": item["start"], "end": item["end"],
                                      "candidates": item["link"]["candidates"]} for item in unresolved[:MAX_LISTED]],
    }
