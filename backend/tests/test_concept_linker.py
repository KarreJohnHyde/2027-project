"""Open concept linking: the Mondo/Uberon index, mention matching, ambiguity, context and failure isolation.

The ontologies here are small synthetic OBO files that copy the structure of the real releases, so these tests check
software behaviour only. Linking accuracy is measured on annotated text by scripts/evaluate_concept_linker.py.
"""

import hashlib
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from app.services import concept_index, concept_linker, nlp_processor

from scripts import build_concept_index as builder

MONDO = """format-version: 1.2
data-version: releases/2026-12-01

[Term]
id: MONDO:0000001
name: disease

[Term]
id: MONDO:0700096
name: human disease
synonym: "disease" EXACT []
is_a: MONDO:0000001 ! disease

[Term]
id: MONDO:0005583
name: non-human animal disease
is_a: MONDO:0000001 ! disease

[Term]
id: MONDO:0000010
name: lung disorder
is_a: MONDO:0700096 ! human disease
intersection_of: MONDO:0700096 ! human disease
intersection_of: disease_has_location UBERON:0002048 ! lung

[Term]
id: MONDO:0000011
name: lung adenocarcinoma
synonym: "adenocarcinoma of lung" EXACT [NCIT:C3512]
synonym: "LUAD" EXACT ABBREVIATION [NCIT:C3512]
synonym: "pulmonary glandular tumor" RELATED []
xref: MESH:C538231 {source="MONDO:equivalentTo", source="DOID:3910"}
xref: OMIM:211980 {source="MONDO:relatedTo"}
xref: SCTID:254626006 {source="MONDO:equivalentTo"}
xref: UMLS:C0152013 {source="MONDO:equivalentTo"}
is_a: MONDO:0000010 {source="DOID:3910"} ! lung disorder

[Term]
id: MONDO:0000012
name: multiple sclerosis
synonym: "MS" EXACT ABBREVIATION []
synonym: "disseminated sclerosis" EXACT []
xref: MESH:D009103 {source="MONDO:equivalentTo"}
is_a: MONDO:0700096 ! human disease
relationship: disease_has_location UBERON:0001016 ! nervous system

[Term]
id: MONDO:0000013
name: mitral valve stenosis
synonym: "MS" EXACT ABBREVIATION []
synonym: "mitral stenosis" EXACT []
is_a: MONDO:0700096 ! human disease
relationship: disease_has_location UBERON:0002135 ! mitral valve

[Term]
id: MONDO:0000014
name: alpha storage disorder
synonym: "shared name disease" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000015
name: beta storage disorder
synonym: "shared name disease" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000016
name: Alzheimer disease
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000017
name: diabetes mellitus type 2
synonym: "diabetes mellitus, type II" EXACT []
synonym: "type 2 diabetes mellitus" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000018
name: hepatorenal syndrome
is_a: MONDO:0700096 ! human disease
relationship: disease_has_location UBERON:0002107 ! liver
relationship: disease_has_location UBERON:0002113 ! kidney

[Term]
id: MONDO:0000019
name: anemia
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000020
name: canine lung adenocarcinoma
synonym: "lung adenocarcinoma" EXACT [https://example.org]
is_a: MONDO:0005583 ! non-human animal disease

[Term]
id: MONDO:0000021
name: obsolete wandering spleen disease
is_obsolete: true

[Term]
id: MONDO:0000022
name: human immunodeficiency virus infection
synonym: "HIV infection" EXACT []
synonym: "HIV disease misspeled" EXACT MISSPELLING []
synonym: "doubtful name" EXACT DUBIOUS []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000023
name: hypertensive disorder
synonym: "high blood pressure" EXACT []
xref: DOID:10763 {source="MONDO:equivalentTo"}
xref: DOID:0000001 {source="MONDO:relatedTo"}
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000024
name: gamma storage disorder
synonym: "Gk" EXACT [OMIM:1]
synonym: "bronchus" EXACT [NCIT:C1]
synonym: "type 4a" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000025
name: AIDS
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000026
name: kidney papillary necrosis
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000027
name: aortic valve stenosis
synonym: "aortic stenosis" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000028
name: acne
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000029
name: hypophysitis
synonym: "hypophysis" EXACT [NCIT:C12399]
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000030
name: optic papillitis
synonym: "optic disc edema" EXACT []
synonym: "papilledema" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000031
name: adult acute lymphoblastic leukemia
synonym: "adult ALL" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000032
name: systemic-onset juvenile idiopathic arthritis
synonym: "Still disease" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000033
name: glycogen storage disease VI
synonym: "hers disease" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000034
name: Graves disease
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000035
name: depressive disorder
synonym: "depression" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000036
name: mitochondrial disease
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000037
name: chromosome disorder
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000038
name: polyposis coli
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000039
name: pulmonary emphysema
synonym: "emphysema" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000040
name: allergic disease
synonym: "allergy" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000041
name: hepatic vein thrombosis
xref: DOID:0000002 {source="MONDO:equivalentTo"}
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000042
name: hepatic veno-occlusive disease
synonym: "Budd-Chiari syndrome" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000043
name: goiter
synonym: "thyroid swelling" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000044
name: nodular goiter
xref: DOID:0000003 {source="MONDO:equivalentTo"}
is_a: MONDO:0000043 ! goiter

[Term]
id: MONDO:0000045
name: neutrophil actin dysfunction
synonym: "dysplastic nevus" EXACT []
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0000046
name: blue nevus
xref: DOID:0000004 {source="MONDO:equivalentTo"}
is_a: MONDO:0700096 ! human disease

[Term]
id: MONDO:0012833
name: Crouzon syndrome-acanthosis nigricans syndrome
synonym: "chronic allograft nephropathy" EXACT [NCIT:C38145]
is_a: MONDO:0700096 ! human disease
"""

DOID = """format-version: 1.2
data-version: doid/releases/2026-11-30/doid-base.obo

[Term]
id: DOID:10763
name: hypertension
synonym: "HTN" EXACT OMO:0003012 []
synonym: "anemia" EXACT []
synonym: "hypertensive disease" RELATED []
synonym: "large pressure" EXACT []

[Term]
id: DOID:0000001
name: merely related disease

[Term]
id: DOID:0000002
name: Budd-Chiari syndrome

[Term]
id: DOID:0000003
name: thyroid swelling

[Term]
id: DOID:0000004
name: stomach
"""

UBERON = """format-version: 1.2
data-version: releases/2026-11-05

[Term]
id: UBERON:0002048
name: lung
subset: human_reference_atlas
xref: FMA:7195

[Term]
id: UBERON:0002185
name: bronchus
synonym: "bronchi" RELATED PLURAL []
subset: human_reference_atlas
relationship: part_of UBERON:0002048 ! lung

[Term]
id: UBERON:0001016
name: nervous system
xref: FMA:7157

[Term]
id: UBERON:0000955
name: brain
xref: FMA:50801
relationship: part_of UBERON:0001016 ! nervous system

[Term]
id: UBERON:0001954
name: Ammon's horn
synonym: "hippocampus proper" EXACT []
xref: FMA:74038
relationship: part_of UBERON:0000955 ! brain

[Term]
id: UBERON:0000948
name: heart
xref: FMA:7088

[Term]
id: UBERON:0002135
name: mitral valve
xref: FMA:7235
relationship: part_of UBERON:0000948 ! heart

[Term]
id: UBERON:0002107
name: liver
xref: FMA:7197

[Term]
id: UBERON:0002113
name: kidney
xref: FMA:7203

[Term]
id: UBERON:0000945
name: stomach
xref: FMA:7148

[Term]
id: UBERON:0008897
name: fin
xref: ZFA:0000108

[Term]
id: UBERON:0001137
name: dorsum
synonym: "back" EXACT []
synonym: "dorsal doubt" EXACT OMO:0003002 []
synonym: "DR" EXACT OMO:0003000 []
xref: FMA:14181
"""


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("concepts")
    paths = {}
    for name, text in (("mondo", MONDO), ("uberon", UBERON), ("doid", DOID)):
        paths[name] = root / f"{name}.obo"
        paths[name].write_text(text, encoding="utf-8")
    index = root / "index.sqlite3"
    return index, builder.build(paths, index, expected={name: _sha(path) for name, path in paths.items()}), paths


@pytest.fixture
def linker(built, monkeypatch):
    monkeypatch.setattr(concept_index, "DB_PATH", built[0])
    monkeypatch.setenv("MEDTWIN_CONCEPT_LINKER", "auto")
    return concept_linker


# ---------------------------------------------------------------- index

def test_the_index_holds_current_human_concepts_and_their_attribution(built):
    index, manifest, *_ = built
    with closing(sqlite3.connect(index)) as db:
        stored = {row[0] for row in db.execute("SELECT id FROM concepts")}
    assert "MONDO:0000011" in stored and "UBERON:0002048" in stored
    assert not stored & {"MONDO:0000020", "MONDO:0005583"}, "a veterinary disease is not a human one"
    assert "MONDO:0000021" not in stored, "obsolete"
    assert "UBERON:0008897" not in stored, "no evidence that the structure is human"
    assert {item["name"]: item["licence"] for item in manifest["sources"]} == {
        "Mondo Disease Ontology": "CC-BY-4.0", "Uberon": "CC-BY-3.0", "Human Disease Ontology": "CC0-1.0"}
    assert all(item["sha256"] and item["version"] and item["url"] and item["attribution"] for item in manifest["sources"])


def test_only_equivalent_open_identifiers_are_kept(linker):
    assert concept_index.concept("MONDO:0000011")["xrefs"] == ["MESH:C538231"], "no related, SNOMED CT or UMLS identifier"


def test_a_changed_release_is_refused(built, tmp_path):
    paths = built[2]
    with pytest.raises(ValueError, match="SHA-256"):
        builder.build(paths, tmp_path / "index.sqlite3", expected={**{name: _sha(path) for name, path in paths.items()}, "mondo": "0" * 64})
    assert not (tmp_path / "index.sqlite3").exists()


def test_a_missing_or_damaged_index_is_an_explicit_state(built, tmp_path, monkeypatch):
    monkeypatch.setenv("MEDTWIN_CONCEPT_LINKER", "auto")
    monkeypatch.setattr(concept_index, "DB_PATH", tmp_path / "absent.sqlite3")
    assert concept_index.status()["state"] == "OPEN_CONCEPT_INDEX_UNAVAILABLE"
    assert concept_linker.enabled() is False
    damaged = tmp_path / "damaged.sqlite3"
    damaged.write_bytes(built[0].read_bytes())
    with closing(sqlite3.connect(damaged)) as db:
        db.execute("DELETE FROM concepts WHERE id='MONDO:0000016'")
        db.commit()
    monkeypatch.setattr(concept_index, "DB_PATH", damaged)
    assert concept_index.status()["available"] is False, "the manifest's counts must match the file"


def test_an_equivalent_ontology_fills_missing_names_but_takes_none_away(linker):
    """Mondo has no plain "hypertension"; the Disease Ontology concept it calls equivalent does."""
    link = linker.link_mention("hypertension")
    assert (link["concept_id"], link["match"]) == ("MONDO:0000023", "EQUIVALENT_CONCEPT_NAME")
    assert linker.link_mention("anemia")["concept_id"] == "MONDO:0000019", "a name Mondo gives to another concept stays there"
    assert linker.link_mention("merely related disease")["status"] == "UNLINKED"


def test_a_name_the_two_ontologies_give_to_unrelated_diseases_is_ambiguous(linker):
    link = linker.link_mention("Budd-Chiari syndrome")
    assert link["status"] == "AMBIGUOUS" and [item["concept_id"] for item in link["candidates"]] == ["MONDO:0000041", "MONDO:0000042"]
    assert linker.link_mention("thyroid swelling")["concept_id"] == "MONDO:0000043", "a broader or narrower concept is no conflict"


def test_an_equivalent_ontology_adds_its_preferred_name_but_not_its_synonyms(linker):
    """The Disease Ontology calls "large breast" and "colonic mass" exact synonyms of diseases."""
    assert linker.link_mention("large pressure") == {"status": "UNLINKED", "concept_id": None, "candidates": []}


@pytest.mark.parametrize("name", ["chronic allograft nephropathy", "dorsal doubt", "dysplastic naevi", "hypophysis", "papilledema", "optic disc oedema", "edema of the optic disc"])
def test_a_name_known_to_be_wrong_upstream_is_left_out(built, linker, name):
    """Mondo gives "chronic allograft nephropathy" (CAN) to a craniofacial syndrome, and an organ's name to its inflammation."""
    assert linker.link_mention(name) == {"status": "UNLINKED", "concept_id": None, "candidates": []}
    assert all(item["reason"] for item in built[1]["names_left_out"])


def test_no_rule_for_wrong_names_can_remove_a_preferred_name(linker):
    assert linker.link_mention("optic papillitis")["concept_id"] == "MONDO:0000030"


def test_a_disease_never_takes_the_name_of_a_structure(linker):
    link = linker.link_mention("bronchus")
    assert link["concept_id"] == "UBERON:0002185"
    assert [item["kind"] for item in linker.find_mentions("The bronchus is patent.")] == ["ANATOMY"]
    assert linker.link_mention("stomach")["concept_id"] == "UBERON:0000945", "nor through the equivalent ontology"


# ---------------------------------------------------------------- one mention

@pytest.mark.parametrize(("mention", "concept"), [
    ("lung adenocarcinoma", "MONDO:0000011"), ("Lung adenocarcinomas", "MONDO:0000011"),
    ("adenocarcinoma of the lung", "MONDO:0000011"), ("Alzheimer's disease", "MONDO:0000016"),
    ("type II diabetes mellitus", "MONDO:0000017"), ("anaemia", "MONDO:0000019"), ("Anæmia", "MONDO:0000019"),
    ("mitral stenoses", "MONDO:0000013"), ("blue naevi", "MONDO:0000046")])
def test_spelling_order_and_inflection_do_not_hide_a_concept(linker, mention, concept):
    link = linker.link_mention(mention)
    assert (link["status"], link["concept_id"]) == ("LINKED", concept)


def test_one_name_for_two_concepts_stays_ambiguous(linker):
    link = linker.link_mention("shared name disease")
    assert link["status"] == "AMBIGUOUS" and link["concept_id"] is None
    assert [(item["concept_id"], item["name"]) for item in link["candidates"]] == [
        ("MONDO:0000014", "alpha storage disorder"), ("MONDO:0000015", "beta storage disorder")], "two concepts a reader can tell apart"


def test_a_related_synonym_is_a_candidate_not_a_link(linker):
    link = linker.link_mention("pulmonary glandular tumor")
    assert link["status"] == "UNLINKED" and link["concept_id"] is None
    assert [(item["concept_id"], item["scope"]) for item in link["candidates"]] == [("MONDO:0000011", "RELATED")]


@pytest.mark.parametrize("mention", ["quantum flux", "", "HIV disease misspeled", "doubtful name", "disease", "lung carcinoma"])
def test_an_unknown_rejected_or_generic_name_is_not_forced_onto_a_concept(linker, mention):
    assert linker.link_mention(mention) == {"status": "UNLINKED", "concept_id": None, "candidates": []}


def test_a_preferred_name_written_in_capitals_links_only_as_written(linker):
    assert linker.link_mention("AIDS")["concept_id"] == "MONDO:0000025"
    assert _concepts(linker, "AIDS was diagnosed.") == [("AIDS", "MONDO:0000025")]
    assert _concepts(linker, "First aid was given; hearing aids work.") == []
    assert _concepts(linker, "PATIENT USES HEARING AIDS AT HOME.") == []


@pytest.mark.parametrize(("mention", "concept"), [
    ("renal papillary necrosis", "MONDO:0000026"), ("pulmonary disease", "MONDO:0000010"), ("hypertensive disease", "MONDO:0000023")])
def test_an_organ_adjective_or_disorder_for_disease_is_the_same_name(linker, mention, concept):
    link = linker.link_mention(mention)
    assert (link["concept_id"], link["match"]) == (concept, "REWORDED")


@pytest.mark.parametrize("mention", ["MS", "LUAD", "Gk", "HTN"])
def test_an_abbreviation_alone_never_links(linker, mention):
    """Even one candidate is not proof: the same letters can mean something this index does not know."""
    link = linker.link_mention(mention)
    assert link["status"] == "AMBIGUOUS" and link["concept_id"] is None and link["candidates"]


# ---------------------------------------------------------------- mentions in text

def _concepts(linker, text):
    return [(item["text"], item["link"]["concept_id"]) for item in linker.find_mentions(text) if item["kind"] == "DISEASE"]


def test_the_longest_name_wins_and_offsets_quote_the_text(linker):
    text = "Known lung adenocarcinoma, with mitral stenosis."
    found = [item for item in linker.find_mentions(text) if item["kind"] == "DISEASE"]
    assert [text[item["start"]:item["end"]] for item in found] == ["lung adenocarcinoma", "mitral stenosis"]
    assert not [item for item in linker.find_mentions(text) if item["kind"] == "ANATOMY"], "lung is part of the disease name"


def test_a_name_may_contain_a_comma_or_wrap_a_line_but_not_cross_a_sentence(linker):
    assert _concepts(linker, "Diabetes mellitus, type 2 is documented.") == [("Diabetes mellitus, type 2", "MONDO:0000017")]
    assert _concepts(linker, "Shows lung\nadenocarcinoma.") == [("lung\nadenocarcinoma", "MONDO:0000011")]
    assert _concepts(linker, "Imaging of the lung. Adenocarcinoma elsewhere.") == []
    assert _concepts(linker, "Type 2; diabetes mellitus") == []


def test_a_shared_head_names_two_diseases(linker):
    text = "Severe mitral and aortic stenosis."
    assert _concepts(linker, text) == [("mitral", "MONDO:0000013"), ("aortic stenosis", "MONDO:0000027")]
    assert linker.find_mentions(text)[0]["link"]["match"] == "SHARED_HEAD"
    assert _concepts(linker, "Pain of the mitral or aortic stenosis.") == [("aortic stenosis", "MONDO:0000027")], "its own phrase"
    assert _concepts(linker, "Fever and aortic stenosis.") == [("aortic stenosis", "MONDO:0000027")]


@pytest.mark.parametrize("text", ["Gk was low.", "gk cells", "He came back.", "acne-X1 cells", "DR is normal"])
def test_short_codes_and_everyday_words_are_not_mentions(linker, text):
    assert [item for item in linker.find_mentions(text) if item["link"]["status"] == "LINKED"] == []


@pytest.mark.parametrize("text", [
    "There is still disease in the pelvis.", "Her disease progressed.", "It is a grave disease.", "We treated adult all day.",
    "In all adult patients.", "A human disorder.", "The disorder of the human."])
def test_an_ordinary_phrase_that_resembles_a_name_is_not_a_mention(linker, text):
    assert _concepts(linker, text) == []


@pytest.mark.parametrize(("text", "concept"), [
    ("Still disease was confirmed.", "MONDO:0000032"), ("Hers' disease was confirmed.", "MONDO:0000033"), ("known graves disease", "MONDO:0000034"),
    ("Graves' disease", "MONDO:0000034"), ("relapse of adult ALL", "MONDO:0000031")])
def test_the_same_names_link_as_they_are_written(linker, text, concept):
    assert [item[1] for item in _concepts(linker, text)] == [concept]


@pytest.mark.parametrize("text", ["a disorder of mitochondrial fatty acid oxidation", "the disease chromosome was sequenced"])
def test_a_reworded_name_keeps_its_head_and_ends_where_the_phrase_ends(linker, text):
    assert _concepts(linker, text) == []
    assert _concepts(linker, "a disorder of chromosomes") == [("disorder of chromosomes", "MONDO:0000037")]


@pytest.mark.parametrize("text", [
    "ST depression in V4-V6.", "2 mm horizontal depression in lead II.", "Depression of the ST segment.", "Respiratory depression after morphine.",
    "Bone marrow depression.", "Depressed skull fracture with 5 mm depression."])
def test_depression_of_something_else_is_not_the_mood_disorder(linker, text):
    assert _concepts(linker, text) == []
    assert _concepts(linker, f"{text} History of depression.") == [("depression", "MONDO:0000035")], "read sentence by sentence"


@pytest.mark.parametrize(("text", "found"), [
    ("Subcutaneous emphysema of the chest wall.", []), ("Surgical emphysema has resolved.", []), ("Severe emphysema of both lungs.", ["emphysema"]),
    ("Allergies: none known.", []), ("Seasonal allergy since childhood.", ["allergy"])])
def test_another_sense_of_a_name_is_read_from_its_sentence(linker, text, found):
    assert [item[0] for item in _concepts(linker, text)] == found


def test_an_abbreviation_that_names_a_gene_is_not_the_disease(linker):
    text = "Polyposis coli (PC) runs in the family. The PC gene and PC protein were studied. PC was excluded."
    assert [item[0] for item in _concepts(linker, text)] == ["Polyposis coli", "PC", "PC"]
    assert _concepts(linker, text)[-1] == ("PC", "MONDO:0000038")


@pytest.mark.parametrize("text", ["Anemia-free interval.", "Non-anemia cohort.", "anemia-like picture", "antianemia diet"])
def test_a_name_inside_a_compound_that_changes_its_meaning_is_not_a_mention(linker, text):
    assert _concepts(linker, text) == []


def test_an_abbreviation_defined_in_the_text_carries_its_long_form(linker):
    text = "Multiple sclerosis (MS) was diagnosed in 2019. Her MS is stable."
    assert _concepts(linker, text) == [("Multiple sclerosis", "MONDO:0000012"), ("MS", "MONDO:0000012"), ("MS", "MONDO:0000012")]
    assert _concepts(linker, "Mitral stenosis (MS) is severe. MS unchanged.")[-1] == ("MS", "MONDO:0000013")


def test_an_undefined_abbreviation_is_reported_unresolved(linker):
    found = linker.find_mentions("MS is stable.")
    assert [(item["text"], item["link"]["status"], item["link"]["concept_id"]) for item in found] == [("MS", "AMBIGUOUS", None)]
    assert found[0]["abbreviation"] is True
    assert linker.find_mentions("ms is stable.") == [], "an abbreviation is matched in its written case"


# ---------------------------------------------------------------- anatomy

def test_a_disease_maps_to_the_organ_its_definition_names(linker):
    assert linker.link_mention("lung adenocarcinoma")["locations"] == [{"concept_id": "UBERON:0002048", "name": "lung", "system": "lungs"}]
    assert linker.link_mention("mitral stenosis")["system"] == "heart", "through part_of"


def test_two_organs_or_none_are_not_forced_into_one_system(linker):
    two = linker.link_mention("hepatorenal syndrome")
    assert two["system"] is None and {item["system"] for item in two["locations"]} == {"liver", "kidneys"}
    none = linker.link_mention("anemia")
    assert none["system"] is None and none["locations"] == []


def test_anatomical_names_link_to_uberon_and_the_nearest_supported_system(linker):
    found = {item["text"]: item["link"] for item in linker.find_mentions("The bronchus, hippocampus proper and stomach appear normal.")}
    assert found["bronchus"]["concept_id"] == "UBERON:0002185" and found["bronchus"]["system"] == "lungs"
    assert found["hippocampus proper"]["system"] == "brain", "the nearest ancestor wins over the nervous system"
    assert found["stomach"]["status"] == "LINKED" and found["stomach"]["system"] is None, "no MedTwin system holds the stomach"


# ---------------------------------------------------------------- statements

TEXT = ("IMPRESSION: No evidence of lung adenocarcinoma. Possible mitral stenosis. History of anemia. "
        "Mother had multiple sclerosis. Shared name disease noted.")


def test_linked_mentions_become_statements_with_rule_context(linker):
    statements, provenance = linker.concept_statements(TEXT, [])
    by_entity = {item["entity"]: item for item in statements}
    assert by_entity["lung adenocarcinoma"]["negation"] == "NEGATED"
    assert by_entity["mitral stenosis"]["certainty"] == "UNCERTAIN"
    assert by_entity["anemia"]["temporality"] == "HISTORICAL"
    assert by_entity["multiple sclerosis"]["experiencer"] == "FAMILY"
    for item in statements:
        assert item["category"] == "MODEL_CONCEPT" and item["extractor_version"].startswith("concepts:")
        assert TEXT[item["entity_start"]:item["entity_end"]] == item["entity_text"] and item["entity_text"] in item["source_span"]
        assert item["anatomical_site"] is None and item["atlas_structure_id"] is None, "a definition is not a documented site"
    link = next(cue for cue in by_entity["mitral stenosis"]["cues"] if cue["type"] == "CONCEPT_LINK")
    assert link["link"]["concept_id"] == "MONDO:0000013" and link["text"] == "MONDO:0000013 mitral valve stenosis"
    ambiguous = next(cue for cue in by_entity["shared name disease"]["cues"] if cue["type"] == "CONCEPT_LINK")
    assert ambiguous["link"]["status"] == "AMBIGUOUS" and ambiguous["text"] == "2 possible concepts"
    assert by_entity["shared name disease"]["anatomy_system"] is None
    assert provenance["status"] == "COMPLETED" and provenance["counts"] == {"linked": 4, "ambiguous": 1, "unresolved_abbreviations": 0, "anatomy": 0}
    assert {item["name"] for item in provenance["terminologies"]} == {"Mondo Disease Ontology", "Uberon", "Human Disease Ontology"}
    assert provenance["index_sha256"] and provenance["validation_status"]


def test_the_organ_comes_from_the_concept_only_where_no_rule_statement_covers_the_mention(linker):
    text = "Severe mitral stenosis."
    alone, _ = linker.concept_statements(text, [])
    assert alone[0]["anatomy_system"] == "heart"
    covered, _ = linker.concept_statements(text, [{"entity_start": 7, "entity_end": 22}])
    assert covered[0]["anatomy_system"] is None, "the rule statement already places this finding"


def test_unresolved_abbreviations_and_anatomy_stay_out_of_the_statements(linker):
    statements, provenance = linker.concept_statements("MS stable. The bronchus is patent.", [])
    assert statements == []
    assert [item["text"] for item in provenance["unresolved_abbreviations"]] == ["MS"]
    assert [(item["text"], item["concept_id"]) for item in provenance["anatomy"]] == [("bronchus", "UBERON:0002185")]


# ---------------------------------------------------------------- report pipeline

def _analyse(tmp_path, text=TEXT):
    path = tmp_path / "synthetic.txt"
    path.write_text(f"Synthetic fixture. {text}", encoding="utf-8")
    return nlp_processor.analyze_clinical_report(path, _sha(path))  # parsed text is cached by this hash


def test_the_report_pipeline_adds_links_and_leaves_rule_output_unchanged(linker, tmp_path, monkeypatch):
    linked = _analyse(tmp_path)
    monkeypatch.setenv("MEDTWIN_CONCEPT_LINKER", "off")
    plain = _analyse(tmp_path)
    assert plain["provenance"]["secondary_concept_links"] == {"status": "DISABLED"}
    assert [item for item in linked["statements"] if item["category"] != "MODEL_CONCEPT"] == plain["statements"]
    assert linked["label"] == plain["label"] and linked["measurements"] == plain["measurements"]
    assert {"lung adenocarcinoma", "mitral stenosis"} <= {item["entity"] for item in linked["statements"] if item["category"] == "MODEL_CONCEPT"}
    json.dumps(linked["provenance"])


def test_a_failing_index_never_costs_the_rule_extraction(linker, tmp_path, monkeypatch):
    def broken(*_):
        raise sqlite3.OperationalError("secret report text")

    monkeypatch.setattr(concept_index, "lookup", broken)
    result = _analyse(tmp_path)
    assert result["statements"] and result["provenance"]["secondary_concept_links"]["status"] == "UNAVAILABLE"
    assert "secret" not in json.dumps(result["provenance"]["secondary_concept_links"])


def test_switched_on_without_an_index_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(concept_index, "DB_PATH", tmp_path / "absent.sqlite3")
    monkeypatch.setenv("MEDTWIN_CONCEPT_LINKER", "auto")
    assert _analyse(tmp_path)["provenance"]["secondary_concept_links"] == {"status": "UNAVAILABLE", "reason": "OPEN_CONCEPT_INDEX_UNAVAILABLE"}


def test_capability_status_follows_the_index(linker, tmp_path, monkeypatch):
    from app.services import model_registry

    def capability():
        return {item["capability_id"]: item for item in model_registry.get_capabilities()["capabilities"]}["open_concept_linking"]

    assert capability()["operational"] is True and capability()["verification_status"] == "IMPLEMENTED_TESTED_NOT_VALIDATED"
    monkeypatch.setattr(concept_index, "DB_PATH", tmp_path / "absent.sqlite3")
    assert capability()["operational"] is False and capability()["verification_status"] == "OPEN_CONCEPT_INDEX_UNAVAILABLE"
