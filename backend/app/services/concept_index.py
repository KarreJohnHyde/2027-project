"""Read-only local index of open terminologies (Mondo, Human Disease Ontology, Uberon); never a diagnosis.

scripts/build_concept_index.py builds it from pinned publisher releases. An absent, unreadable or inconsistent index is an
explicit state, and concept linking then stays off. The key functions below are shared by the builder and the linker, so a
name in the index and the same name in a report always reach the same key.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import unicodedata
from collections.abc import Iterable
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from typing import Any, NamedTuple

from app.config import PROJECT_ROOT

DEFAULT_PATH = PROJECT_ROOT / "data" / "external" / "open-concepts" / "index.sqlite3"
DB_PATH = Path(os.getenv("MEDTWIN_CONCEPT_INDEX", str(DEFAULT_PATH)))
SCHEMA = "medtwin.open-concepts.v1"
UNAVAILABLE = "OPEN_CONCEPT_INDEX_UNAVAILABLE"
NOTICE = ("Concept names and identifiers come from the Mondo Disease Ontology (CC BY 4.0), the Human Disease Ontology (CC0) and "
          "Uberon (CC BY 3.0), filtered to current human terms. A link says which concept a phrase names; it is not a diagnosis, a billing code or a location in the patient.")

WORD = re.compile(r"[^\W_]+")
POSSESSIVE = re.compile(r"['\u2019]s(?![^\W_])|(?<=s)['\u2019](?![^\W_])", re.IGNORECASE)
LIGATURES = str.maketrans({"\u00e6": "ae", "\u0153": "oe", "\u00f8": "o", "\u00df": "ss"})
SPELLINGS = (("tumour", "tumor"), ("colour", "color"), ("sulph", "sulf"), ("leuco", "leuko"))
ROMAN = {"ii": "2", "iii": "3", "iv": "4", "vi": "6", "vii": "7", "viii": "8", "ix": "9"}
ROMAN_AFTER = {"type": {"i": "1", "v": "5", "x": "10"}}
ROMAN_AFTER.update(dict.fromkeys(("grade", "stage", "class", "group"), ROMAN_AFTER["type"]))
ORDER_FREE = {"of", "the", "in", "a", "an"}
# Words that change a name's wording but not the concept it names. Used only in order_key, the second-choice key.
SAME_WORD = {"renal": "kidney", "hepatic": "liver", "cardiac": "heart", "pulmonary": "lung", "gastric": "stomach", "disorder": "disease"}


class Token(NamedTuple):
    key: str
    start: int
    end: int


def _word_key(word: str) -> str:
    """Case, accents, UK/US spelling and regular plurals removed. Both sides use it, so it only has to be consistent."""
    word = "".join(item for item in unicodedata.normalize("NFKD", word.casefold().translate(LIGATURES)) if not unicodedata.combining(item))
    for old, new in SPELLINGS:
        word = word.replace(old, new)
    if word in {"nevi", "naevi", "fungi"}:
        word = word[:-1] + "us"
    if len(word) > 5:
        if word.endswith("ae"):
            return word[:-1].replace("oe", "e").replace("ae", "e")  # vertebrae
        if word.endswith("i"):
            word = word[:-1] + "us"  # bronchi
        elif word.endswith("mata"):
            word = word[:-2]  # carcinomata
        elif word.endswith(("oses", "stases")):
            word = word[:-2] + "is"  # stenoses, metastases
        elif word.endswith(("sses", "xes", "uses")):
            word = word[:-2]  # abscesses, viruses
    if len(word) > 4 and word.endswith("ies"):
        word = word[:-3] + "y"
    elif len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "us", "is")) and word != "hers":
        word = word[:-1]
    if len(word) > 4:
        word = word.replace("ae", "e").replace("oe", "e")
    return ROMAN.get(word, word)


def tokens(text: str) -> list[Token]:
    """Word keys with their offsets; a possessive 's belongs to its word and leaves no trace in the key."""
    found: list[Token] = []
    position = 0
    while match := WORD.search(text, position):
        end = match.end()
        key = _word_key(match.group())
        if possessive := POSSESSIVE.match(text, end):
            end = possessive.end()
        if found:
            key = ROMAN_AFTER.get(found[-1].key, {}).get(key, key)
        found.append(Token(key, match.start(), end))
        position = end
    return found


def phrase_key(words: Iterable[str]) -> str:
    return " ".join(words)


def order_key(words: Iterable[str]) -> str:
    """The same name worded differently ("adenocarcinoma of the lung", "renal" for "kidney"); empty for a single word."""
    kept = sorted(SAME_WORD.get(word, word) for word in words if word not in ORDER_FREE)
    return " ".join(kept) if len(kept) > 1 else ""


def head(phrase: str) -> str:
    """The word that says what kind of thing the phrase names: "adenocarcinoma of the lung", "diabetes mellitus, type 2"."""
    words = [token.key for token in tokens(phrase.split(",")[0])]
    filler = next((position for position, word in enumerate(words) if position and word in ORDER_FREE), len(words))
    words = words[:filler]
    while len(words) > 1 and (words[-1] in ROMAN_AFTER or len(words[-1]) == 1 or any(letter.isdigit() for letter in words[-1])):
        words.pop()
    return SAME_WORD.get(words[-1], words[-1]) if words else ""


def connect(path: Path | None = None) -> sqlite3.Connection:
    connection = sqlite3.connect((path or DB_PATH).resolve().as_uri() + "?mode=ro", uri=True, timeout=2)
    connection.row_factory = sqlite3.Row
    return connection


@lru_cache(maxsize=4)
def _manifest(path: str, size: int, mtime: int) -> dict[str, Any]:
    with closing(connect(Path(path))) as db:
        manifest = json.loads(db.execute("SELECT value FROM metadata WHERE key='manifest'").fetchone()[0])
        if manifest.get("schema_version") != SCHEMA:
            raise ValueError("Unknown concept index schema")
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Concept index integrity check failed")
        counts = {table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] for table in ("concepts", "terms")}
        if counts != {"concepts": manifest["concept_count"], "terms": manifest["term_count"]}:
            raise ValueError("Concept index count mismatch")
    with open(path, "rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    return {**manifest, "index_sha256": digest}


def status() -> dict[str, Any]:
    try:
        stat = DB_PATH.stat()
        return {"available": True, "state": "OPEN_CONCEPT_INDEX_AVAILABLE", **_manifest(str(DB_PATH), stat.st_size, stat.st_mtime_ns),
                "notice": NOTICE}
    except (OSError, ValueError, sqlite3.Error, TypeError, KeyError):
        return {"available": False, "state": UNAVAILABLE, "schema_version": SCHEMA, "concept_count": 0, "sources": [],
                "reason": "The open concept index is absent, unreadable or inconsistent.",
                "setup": "Build it with scripts/build_concept_index.py, or point MEDTWIN_CONCEPT_INDEX at a built index.", "notice": NOTICE}


def lookup(keys: Iterable[str], *, any_order: bool = False) -> dict[str, list[dict[str, Any]]]:
    """Key -> the names stored under it ({concept_id, name, label, scope, abbreviation, kind})."""
    wanted = sorted({key for key in keys if key})
    column = "order_key" if any_order else "key"
    found: dict[str, list[dict[str, Any]]] = {}
    with closing(connect()) as db:
        for first in range(0, len(wanted), 500):
            batch = wanted[first:first + 500]
            for row in db.execute(f"SELECT t.{column} AS found_key, t.concept_id, c.name, t.label, t.scope, t.abbreviation, c.kind FROM terms t "
                                  f"JOIN concepts c ON c.id = t.concept_id WHERE t.{column} IN ({','.join('?' * len(batch))}) "
                                  "ORDER BY t.concept_id, t.label", batch):
                item = dict(row)
                found.setdefault(item.pop("found_key"), []).append(item)
    return found


def concept(identifier: str) -> dict[str, Any] | None:
    with closing(connect()) as db:
        row = db.execute("SELECT * FROM concepts WHERE id=?", (identifier,)).fetchone()
    return {"concept_id": row["id"], "kind": row["kind"], "name": row["name"], "xrefs": json.loads(row["xrefs"]),
            "locations": json.loads(row["locations"]), "system": row["system"]} if row else None
