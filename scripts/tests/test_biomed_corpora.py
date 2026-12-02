"""Corpus readers for BiomedBERT Phase 1, on synthetic fixtures only (no corpus file is read here)."""
import zipfile

import pytest

from ml_training.biomed_corpora import (CDR_LABELS, NCBI_LABELS, SealedFileError, Span, bioscope_bucket, read_bioscope,
                                        read_bioscope_split, read_pubtator, read_pubtator_file)

PUBTATOR = (
    "111|t|Aspirin and asthma\n"
    "111|a|Aspirin induced asthma was not seen.\n"
    "111\t0\t7\tAspirin\tChemical\tD001241\n"
    "111\t12\t18\tasthma\tDisease\tD001249\n"
    "111\t19\t26\tAspirin\tChemical\tD001241\n"
    "111\t27\t34\tinducing\tDisease\tD000000\n"  # the text at 27-34 is "induced": a mismatch, counted, not used
    "111\tCID\tD001241\tD001249\n\n"
    "222|t|Renal failure\n"
    "222|a|Acute renal failure.\n"
    "222\t0\t13\tRenal failure\tDisease\tD051437\n"
    "222\t6\t13\tfailure\tDisease\tD000001\n"
    "222\t14\t19\tAcute\tGene\tX\n"
)


def test_pubtator_spans_are_checked_against_the_text_and_mapped():
    documents, integrity = read_pubtator(PUBTATOR, CDR_LABELS)
    first, second = documents
    assert first.text == "Aspirin and asthma Aspirin induced asthma was not seen."
    assert [(s.start, s.end, s.label) for s in first.spans] == [(0, 7, "CHEMICAL"), (12, 18, "DISEASE"), (19, 26, "CHEMICAL")]
    assert integrity.mention_text_mismatch == 1 and integrity.relations_ignored == 1
    assert integrity.unmapped_types == 1  # "Gene" is not part of the label scheme
    assert integrity.overlapping_mentions == 1  # "failure" inside "Renal failure"
    assert [s.label for s in second.spans] == ["DISEASE", "DISEASE"]


def test_ncbi_mention_classes_all_map_to_disease():
    content = "9|t|Colon cancer\n9|a|Rare.\n9\t0\t12\tColon cancer\tSpecificDisease\tD003110\n"
    documents, _ = read_pubtator(content, NCBI_LABELS)
    assert documents[0].spans == [Span(0, 12, "DISEASE")]


def test_malformed_blocks_are_refused():
    with pytest.raises(ValueError, match="Malformed"):
        read_pubtator("1|t|A\n2|a|B\n", CDR_LABELS)


def test_sealed_files_cannot_be_opened_by_the_development_readers(tmp_path):
    sealed = tmp_path / "corpus" / "sealed" / "test.txt"
    sealed.parent.mkdir(parents=True)
    sealed.write_text(PUBTATOR, encoding="utf-8")
    with pytest.raises(SealedFileError):
        read_pubtator_file(sealed, CDR_LABELS)


BIOSCOPE = b"""<?xml version="1.0"?>
<Annotation><DocumentSet>
<Document type="Biological abstract"><DocID type="PMID">1001</DocID><DocumentPart type="AbstractText">
<sentence id="S1.1">We found <xcope id="X1.1.1"><cue type="negation" ref="X1.1.1">no</cue> evidence of <xcope id="X1.1.2"><cue type="speculation" ref="X1.1.2">possible</cue> infection</xcope></xcope>.</sentence>
<sentence id="S1.2">Results are clear.</sentence>
</DocumentPart></Document>
</DocumentSet></Annotation>"""


def test_bioscope_text_cues_and_nested_scopes_keep_exact_offsets():
    (document,), integrity = read_bioscope(BIOSCOPE)
    assert document.text == "We found no evidence of possible infection. Results are clear."
    negation, speculation = document.cue_scopes
    assert document.text[negation[0].start:negation[0].end] == "no" and negation[0].label == "NEGATION_CUE"
    assert document.text[slice(*negation[1])] == "no evidence of possible infection"
    assert document.text[slice(*speculation[1])] == "possible infection" and speculation[0].label == "SPECULATION_CUE"
    assert [document.text[a:b] for a, b in document.sentences] == ["We found no evidence of possible infection.", "Results are clear."]
    assert integrity.mentions == 2


def test_bioscope_split_is_fixed_by_document_id_and_held_out_stays_unreturned(tmp_path):
    assert bioscope_bucket("1001") == bioscope_bucket("1001") and 0 <= bioscope_bucket("1001") <= 9
    documents = "".join(f'<Document><DocID>{i}</DocID><DocumentPart><sentence id="s">Text {i}.</sentence></DocumentPart></Document>'
                        for i in range(60))
    archive = tmp_path / "bioscope.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("abstracts.xml", f"<Annotation><DocumentSet>{documents}</DocumentSet></Annotation>")
    splits, totals = read_bioscope_split(archive, ("abstracts.xml",))
    expected_held_out = sum(1 for i in range(60) if bioscope_bucket(str(i)) == 0)
    assert splits["held_out"] == [] and splits["held_out_documents"] == expected_held_out > 0
    # Since 27 Nov 2026 the totals describe only the returned documents; held-out documents are counted by ID only.
    assert len(splits["train"]) + len(splits["selection"]) == totals.documents == 60 - expected_held_out
    with_held_out, _ = read_bioscope_split(archive, ("abstracts.xml",), include_held_out=True)
    assert len(with_held_out["held_out"]) == expected_held_out
