"""BioScope held-out isolation is logical (a document-level hash bucket inside one archive), not physical. These tests
check that logical protection end to end on a synthetic archive, and that no production code path can request held-out
or sealed data except the approval-gated held-out functions. No real BioScope document is opened."""
import ast
import zipfile
from pathlib import Path

from ml_training import biomedbert_phase1 as phase1
from ml_training.biomed_corpora import bioscope_bucket
from scripts import run_biomedbert_phase1 as runner

ROOT = Path(__file__).resolve().parents[2]
HELD_OUT_MARKER = "HELDOUTMARKER"  # sentinel text placed only in held-out documents


def synthetic_archive(directory: Path) -> tuple[Path, set[str]]:
    documents, held_out = [], set()
    for i in range(80):
        doc_id = f"9{i:03d}"
        marker = f"{HELD_OUT_MARKER}{i}" if bioscope_bucket(doc_id) == 0 else f"visible{i}"
        if bioscope_bucket(doc_id) == 0:
            held_out.add(doc_id)
        documents.append(f'<Document><DocID>{doc_id}</DocID><DocumentPart><sentence id="s{i}">We saw '
                         f'<xcope id="X{i}"><cue type="negation" ref="X{i}">no</cue> {marker}</xcope>.</sentence>'
                         f"</DocumentPart></Document>")
    archive = directory / "bioscope" / "download" / "bioscope.zip"
    archive.parent.mkdir(parents=True)
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("abstracts.xml", f"<Annotation><DocumentSet>{''.join(documents)}</DocumentSet></Annotation>")
        handle.writestr("full_papers.xml", "<Annotation><DocumentSet></DocumentSet></Annotation>")
    return archive, held_out


def test_the_development_path_returns_no_held_out_document_text_or_label_and_prints_none(tmp_path, monkeypatch, capsys):
    _, held_out = synthetic_archive(tmp_path)
    assert held_out, "the fixture must contain held-out documents"
    monkeypatch.setattr(runner, "CORPORA", tmp_path)
    train, selection = runner._documents("bioscope-cues", held_out=False, protocol={})
    returned = train + selection
    assert {d.document_id for d in returned}.isdisjoint(held_out)
    assert all(HELD_OUT_MARKER not in d.text for d in returned)
    assert len(returned) + len(held_out) == 80
    out = capsys.readouterr()
    assert HELD_OUT_MARKER not in out.out + out.err
    (held,) = runner._documents("bioscope-cues", held_out=True, protocol={})  # the guarded path, called directly here
    assert {d.document_id for d in held} == held_out


def test_scope_examples_built_for_development_never_contain_held_out_text(tmp_path, monkeypatch):
    import torch

    _, held_out = synthetic_archive(tmp_path)
    monkeypatch.setattr(runner, "CORPORA", tmp_path)
    train, selection = runner._documents("bioscope-cues", held_out=False, protocol={})
    returned = train + selection
    assert {d.document_id for d in returned}.isdisjoint(held_out)
    examples = 0
    for document in returned:
        item = phase1.Encoded(document, [(0, len(document.text))], torch.zeros(1, 4))
        built, _ = phase1.scope_examples(item)
        examples += len(built)
        assert HELD_OUT_MARKER not in document.text
    # every development example comes from a returned document's own cues; none can come from a held-out document
    assert examples <= sum(len(d.cue_scopes) for d in returned)


def test_held_out_documents_contribute_nothing_to_the_integrity_totals(tmp_path):
    """Regression for the 27 Nov finding: held-out cue counts and unknown cue types used to enter ``totals``."""
    from ml_training.biomed_corpora import read_bioscope_split

    documents = []
    for i in range(80):
        doc_id = f"7{i:03d}"
        kind = "weirdtype" if bioscope_bucket(doc_id) == 0 else "negation"  # unknown cue types only in held-out docs
        cues = 3 if bioscope_bucket(doc_id) == 0 else 1
        body = " ".join(f'<xcope id="X{i}{k}"><cue type="{kind}" ref="X{i}{k}">no</cue> x</xcope>' for k in range(cues))
        documents.append(f'<Document><DocID>{doc_id}</DocID><DocumentPart><sentence id="s">{body}.</sentence>'
                         f"</DocumentPart></Document>")
    archive = tmp_path / "bioscope.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("abstracts.xml", f"<Annotation><DocumentSet>{''.join(documents)}</DocumentSet></Annotation>")
    splits, totals = read_bioscope_split(archive, ("abstracts.xml",))
    returned = splits["train"] + splits["selection"]
    held = sum(1 for i in range(80) if bioscope_bucket(f"7{i:03d}") == 0)
    assert held > 0 and splits["held_out_documents"] == held
    assert totals.documents == len(returned) == 80 - held
    assert totals.mentions == sum(len(d.spans) for d in returned) == len(returned)  # one cue each; held-out had three
    assert totals.unmapped_types == 0  # the unknown types exist only in held-out documents
    guarded, guarded_totals = read_bioscope_split(archive, ("abstracts.xml",), include_held_out=True)
    assert len(guarded["held_out"]) == held and guarded_totals.unmapped_types == 3 * held


def test_read_bioscope_never_builds_a_rejected_document():
    from ml_training.biomed_corpora import read_bioscope

    xml = ('<Annotation><DocumentSet>'
           f'<Document><DocID>keep</DocID><DocumentPart><sentence id="a">visible text</sentence></DocumentPart></Document>'
           f'<Document><DocID>drop</DocID><DocumentPart><sentence id="b">{HELD_OUT_MARKER} <cue type="negation">no</cue></sentence>'
           '</DocumentPart></Document></DocumentSet></Annotation>').encode()
    seen = []
    documents, integrity = read_bioscope(xml, keep=lambda doc_id: seen.append(doc_id) or doc_id == "keep")
    assert seen == ["keep", "drop"] and [d.document_id for d in documents] == ["keep"]
    assert integrity.documents == 1 and integrity.mentions == 0 and all(HELD_OUT_MARKER not in d.text for d in documents)


# Not applicable to Phase 1, recorded so the list is complete: no vocabulary is built (the pretrained tokenizer is
# fixed), no class or sampling weights and no normalisation statistics are computed from documents, and candidate
# selection reads only the selection split. Feature caches are built from the lists _documents returns (tested above).

ALLOWED = {
    ("scripts/run_biomedbert_phase1.py", "held_out"): {"held_out"},          # _documents(..., held_out=True) after approval
    ("scripts/run_biomedbert_phase1.py", "_documents"): {"include_held_out"},  # passes its own parameter through
}


def _calls_requesting_sealed_data(path: Path):
    """(innermost enclosing function, keyword) for every call that may request held-out or sealed data."""
    def visit(node, function):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            function = node.name
        if isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg in ("include_held_out", "held_out", "include_sealed"):
                    if not (isinstance(keyword.value, ast.Constant) and keyword.value.value is False):
                        yield function, keyword.arg
        for child in ast.iter_child_nodes(node):
            yield from visit(child, function)

    yield from visit(ast.parse(path.read_text(encoding="utf-8-sig")), "<module>")


def test_only_the_approval_gated_functions_can_request_held_out_or_sealed_data():
    offenders = []
    for folder in ("ml_training", "scripts"):
        for path in (ROOT / folder).rglob("*.py"):
            relative = path.relative_to(ROOT).as_posix()
            if "/tests/" in relative or relative.startswith("scripts/tests"):
                continue
            for function, keyword in set(_calls_requesting_sealed_data(path)):
                if keyword not in ALLOWED.get((relative, function), set()):
                    offenders.append(f"{relative}:{function} passes {keyword}")
    assert offenders == []


def test_the_development_summary_script_reads_the_selection_split_only():
    source = (ROOT / "scripts/biomedbert_phase1_summary.py").read_text(encoding="utf-8")
    assert "held_out=False" in source and "held_out=True" not in source and "include_held_out" not in source
