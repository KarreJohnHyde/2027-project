"""Scoring of the open concept linker: corpus parsing, exact counts and the refusal of sealed test sets."""

import pytest

from scripts import evaluate_concept_linker as ev

PUBTATOR = """10|t|Lung cancer and gout.
10|a|Gout is not breast and lung cancer.
10\t0\t11\tLung cancer\tSpecificDisease\tD008175
10\t16\t20\tgout\tDisease\tD006073
10\t22\t26\tGout\tDisease\tD006073
10\t34\t56\tbreast and lung cancer\tCompositeMention\tD001943|D008175
10\t0\t4\tLung\tChemical\tD000000
10\tCID\tD1\tD2

11|t|Unknown disorder.
11|a|
11\t0\t16\tUnknown disorder\tDisease\t-1
"""


def _link(text, *identifiers):
    return {"status": "LINKED", "concept_id": f"MONDO:{text}", "xrefs": list(identifiers), "candidates": []}


@pytest.fixture
def documents(tmp_path):
    path = tmp_path / "train.txt"
    path.write_text(PUBTATOR, encoding="utf-8")
    return ev.read_documents(path)


def test_only_disease_mentions_are_read_and_offsets_quote_the_text(documents):
    assert [doc["id"] for doc in documents] == ["10", "11"]
    first = documents[0]
    assert [item["text"] for item in first["mentions"]] == ["Lung cancer", "gout", "Gout", "breast and lung cancer"]
    assert all(first["text"][item["start"]:item["end"]] == item["text"] for item in first["mentions"])
    assert first["mentions"][3]["ids"] == {"MESH:D001943", "MESH:D008175"}
    assert documents[1]["mentions"][0]["ids"] == set(), "-1 means the annotators found no concept"


def test_a_shifted_annotation_is_an_error_not_a_miss(tmp_path):
    path = tmp_path / "train.txt"
    path.write_text(PUBTATOR.replace("10\t16\t20\tgout", "10\t15\t19\tgout"), encoding="utf-8")
    with pytest.raises(ValueError, match="OFFSET_MISMATCH:10"):
        ev.read_documents(path)


def test_the_two_quirks_of_the_published_file_are_read_as_they_are(tmp_path):
    """NCBI's training file prints one annotation without its quotation marks and holds one abstract twice."""
    path = tmp_path / "train.txt"
    path.write_text('7|t|Severe "plus" gout\n7|a|\n7\t7\t13\t plus \tDisease\tD1\n\n7|t|Severe "plus" gout\n7|a|\n7\t14\t18\tgout\tDisease\tD2\n', encoding="utf-8")
    documents = ev.read_documents(path)
    assert [[item["text"] for item in doc["mentions"]] for doc in documents] == [['"plus"'], ["gout"]]


@pytest.mark.parametrize("name", ["sealed/train.txt", "CDR_TestSet.PubTator.txt", "NCBItestset_corpus.txt"])
def test_a_sealed_or_test_file_is_never_opened(tmp_path, name):
    path = tmp_path / name
    path.parent.mkdir(exist_ok=True)
    path.write_text("not read", encoding="utf-8")
    with pytest.raises(ValueError, match="SEALED_TEST_SET"):
        ev.read_documents(path)


def test_counts_are_exact(documents):
    """Two correct links, one wrong link and one gold concept outside the terminology."""
    found = {
        "10": [{"start": 0, "end": 11, "text": "Lung cancer", "kind": "DISEASE", "link": _link("1", "MESH:D008175")},
               {"start": 16, "end": 20, "text": "gout", "kind": "DISEASE", "link": _link("2", "MESH:D006073", "OMIM:1")},
               {"start": 34, "end": 40, "text": "breast", "kind": "DISEASE", "link": _link("3", "MESH:D999999")},
               {"start": 22, "end": 26, "text": "Gout", "kind": "DISEASE", "link": {"status": "AMBIGUOUS", "concept_id": None, "candidates": []}}],
        "11": []}
    isolated = {"Lung cancer": _link("1", "MESH:D008175"), "gout": _link("2", "MESH:D006073"), "Gout": _link("2", "MESH:D006073")}
    unlinked = {"status": "UNLINKED", "concept_id": None, "candidates": []}
    result = ev.score(documents, find=lambda text: found["10" if text.startswith("Lung") else "11"],
                      link=lambda mention: isolated.get(mention, unlinked), covered={"MESH:D008175", "MESH:D006073"},
                      neighbours={"MONDO:3": {"MESH:D001943"}})
    assert result["documents"] == 2
    assert result["gold"] == {"mentions": 5, "mentions_with_a_concept": 4, "mentions_whose_concept_is_in_the_terminology": 4,
                              "distinct_document_concepts": 3, "document_concepts_in_the_terminology": 2}
    assert result["given_mentions"] == {"linked": 3, "correct": 3, "ambiguous": 0, "precision": 1.0, "recall": 0.75, "f1": 0.8571}
    assert result["mentions_in_text"] == {"linked": 3, "correct": 2, "ambiguous": 1, "precision": 0.6667, "recall": 0.5, "f1": 0.5714}
    assert result["document_concepts"] == {"predicted": 3, "correct": 2, "gold_found": 2, "precision": 0.6667, "recall": 0.6667, "f1": 0.6667}
    assert result["document_concepts_one_level_away"] == 1, "reported beside the score, never added to it"


def test_bootstrap_resamples_documents_and_is_repeatable(documents):
    counts = [{"predicted": 2, "correct": 2, "gold": 2, "gold_found": 2}, {"predicted": 2, "correct": 0, "gold": 2, "gold_found": 0}] * 20
    first = ev.bootstrap_f1(counts, repeats=200, seed=7)
    assert first == ev.bootstrap_f1(counts, repeats=200, seed=7) and 0 < first[0] < 0.5 < first[1] < 1
