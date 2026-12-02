"""Readers for the BiomedBERT Phase 1 corpora (protocol docs/validation/protocols/biomedbert-phase1-v1.json).

NCBI Disease and BC5CDR use the PubTator format; BioScope is XML with nested negation and speculation scopes. Every gold
mention is checked against the source text it claims to cover. Files under a ``sealed`` folder are refused here: the
held-out evaluation opens them through its own guarded path, once, after a candidate is frozen.
"""
from __future__ import annotations

import hashlib
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from defusedxml import ElementTree

NCBI_LABELS = {"SpecificDisease": "DISEASE", "DiseaseClass": "DISEASE", "Modifier": "DISEASE", "CompositeMention": "DISEASE"}
CDR_LABELS = {"Chemical": "CHEMICAL", "Disease": "DISEASE"}
CUE_LABELS = {"negation": "NEGATION_CUE", "speculation": "SPECULATION_CUE"}


class SealedFileError(PermissionError):
    pass


@dataclass(frozen=True)
class Span:
    start: int
    end: int
    label: str


@dataclass
class Document:
    document_id: str
    text: str
    spans: list[Span] = field(default_factory=list)
    sentences: list[tuple[int, int]] = field(default_factory=list)
    # BioScope only: each cue with the character span of its scope (None when the corpus gives the cue no scope)
    cue_scopes: list[tuple[Span, tuple[int, int] | None]] = field(default_factory=list)


@dataclass
class Integrity:
    documents: int = 0
    mentions: int = 0
    mention_text_mismatch: int = 0
    unmapped_types: int = 0
    overlapping_mentions: int = 0
    relations_ignored: int = 0


def ensure_not_sealed(path: Path) -> Path:
    if "sealed" in {part.lower() for part in Path(path).parts}:
        raise SealedFileError(f"{path} is sealed until the registered held-out evaluation of a frozen candidate")
    return Path(path)


def read_pubtator(content: str, labels: dict[str, str]) -> tuple[list[Document], Integrity]:
    """Parse PubTator blocks: 'id|t|title', 'id|a|abstract', then tab-separated mentions (and relations, ignored)."""
    documents, integrity = [], Integrity()
    for block in content.replace("\r\n", "\n").strip().split("\n\n"):
        lines = [line for line in block.split("\n") if line.strip()]
        if not lines:
            continue
        title_id, _, title = lines[0].partition("|t|")
        abstract_id, _, abstract = lines[1].partition("|a|")
        if not title_id or title_id != abstract_id:
            raise ValueError(f"Malformed PubTator block starting {lines[0][:40]!r}")
        document = Document(title_id, f"{title} {abstract}")
        for line in lines[2:]:
            cells = line.split("\t")
            if len(cells) >= 4 and cells[1] in ("CID",):
                integrity.relations_ignored += 1
                continue
            if len(cells) < 5 or cells[0] != title_id:
                raise ValueError(f"Malformed mention line in document {title_id}")
            start, end, mention, kind = int(cells[1]), int(cells[2]), cells[3], cells[4]
            integrity.mentions += 1
            if document.text[start:end] != mention:
                integrity.mention_text_mismatch += 1
                continue
            if kind not in labels:
                integrity.unmapped_types += 1
                continue
            document.spans.append(Span(start, end, labels[kind]))
        ordered = sorted(document.spans, key=lambda span: (span.start, -span.end))
        integrity.overlapping_mentions += sum(1 for left, right in zip(ordered, ordered[1:]) if right.start < left.end)
        document.spans = ordered
        integrity.documents += 1
        documents.append(document)
    return documents, integrity


def read_pubtator_file(path: Path, labels: dict[str, str]) -> tuple[list[Document], Integrity]:
    path = ensure_not_sealed(path)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path) as archive:
            members = [name for name in archive.namelist() if name.endswith(".txt")]
            if len(members) != 1:
                raise ValueError(f"Expected one text member in {path.name}")
            return read_pubtator(archive.read(members[0]).decode("utf-8"), labels)
    return read_pubtator(path.read_text(encoding="utf-8"), labels)


def bioscope_bucket(document_id: str) -> int:
    """Registered document-level split: 0 = held-out, 1 = selection, 2-9 = train."""
    return int(hashlib.sha256(f"bioscope:{document_id}".encode()).hexdigest(), 16) % 10


def read_bioscope(xml: bytes, keep=None) -> tuple[list[Document], Integrity]:
    """Rebuild each document's text from its sentences, keeping cue and nested-scope character offsets.

    ``keep(doc_id)`` is asked before a document's sentences are walked; a document it rejects contributes nothing:
    no text, no cue, no scope and no count in the returned ``Integrity``. The XML parser still decompresses and
    tokenises the whole member, so this is logical separation inside one archive, not physical sealing."""
    root = ElementTree.fromstring(xml)
    documents, integrity = [], Integrity()
    for element in root.iter("Document"):
        doc_id = (element.findtext("DocID") or "").strip()
        if not doc_id:
            raise ValueError("BioScope document without DocID")
        if keep is not None and not keep(doc_id):
            continue
        parts: list[str] = []
        cursor = 0
        cues: list[tuple[Span, str | None]] = []
        scopes: dict[str, tuple[int, int]] = {}
        sentences: list[tuple[int, int]] = []

        def walk(node, position: int) -> int:
            if node.text:
                parts.append(node.text)
                position += len(node.text)
            for child in node:
                start = position
                position = walk(child, position)
                if child.tag == "cue":
                    kind = child.get("type")
                    if kind in CUE_LABELS:
                        cues.append((Span(start, position, CUE_LABELS[kind]), child.get("ref")))
                    else:
                        integrity.unmapped_types += 1
                elif child.tag == "xcope" and child.get("id"):
                    scopes[child.get("id")] = (start, position)
                if child.tail:
                    parts.append(child.tail)
                    position += len(child.tail)
            return position

        for sentence in element.iter("sentence"):
            if parts:
                parts.append(" ")
                cursor += 1
            start = cursor
            cursor = walk(sentence, cursor)
            sentences.append((start, cursor))
        text = "".join(parts)
        if len(text) != cursor:
            raise ValueError(f"Offset reconstruction failed for {doc_id}")
        document = Document(doc_id, text, sentences=sentences)
        for span, ref in cues:
            integrity.mentions += 1
            document.spans.append(span)
            document.cue_scopes.append((span, scopes.get(ref) if ref else None))
        document.spans.sort(key=lambda span: (span.start, -span.end))
        integrity.documents += 1
        documents.append(document)
    return documents, integrity


def read_bioscope_split(archive_path: Path, members: tuple[str, ...] = ("abstracts.xml", "full_papers.xml"), *,
                        include_held_out: bool = False):
    """Literature subcorpora only; the clinical_merger folder and its tools are never opened or run.

    Bucket 0 is the registered held-out set. Unless the guarded evaluation asks for it, a held-out document is
    identified by its DocID and skipped before its sentences are read: its text and annotations are never built, never
    returned and never counted in ``totals`` (which therefore describe only the returned documents). Only the number of
    held-out documents (``held_out_documents``, a count of IDs) is reported.

    This is logical, document-level separation inside one archive, not physical sealing: the archive member is still
    decompressed and XML-parsed as a whole. Fixed on 27 Nov 2026, before any Phase 1 training: earlier, held-out
    documents were fully parsed and their cue counts were included in ``totals`` (the development pipeline discarded
    ``totals``; the returned train and selection documents are byte-for-byte unchanged by the fix)."""
    archive_path = ensure_not_sealed(archive_path)
    splits: dict[str, Any] = {"train": [], "selection": [], "held_out": [], "held_out_documents": 0}
    totals = Integrity()

    def keep(doc_id: str) -> bool:
        if bioscope_bucket(doc_id) == 0:
            splits["held_out_documents"] += 1
            return include_held_out
        return True

    with zipfile.ZipFile(archive_path) as archive:
        for member in members:
            documents, integrity = read_bioscope(archive.read(member), keep=keep)
            for name in ("documents", "mentions", "unmapped_types"):
                setattr(totals, name, getattr(totals, name) + getattr(integrity, name))
            for document in documents:
                bucket = bioscope_bucket(document.document_id)
                if bucket == 0:
                    splits["held_out"].append(document)  # only reached when the guarded evaluation asked for it
                else:
                    splits["selection" if bucket == 1 else "train"].append(document)
    return splits, totals
