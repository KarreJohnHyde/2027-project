# Open concept linking: method, measured accuracy and limits

MedTwin links disease and anatomy names in a report to concepts in three open terminologies. The link is a secondary
reading: it says which published concept a phrase names. It is not a diagnosis, it never changes a rule statement or the
report label, and it has **not been validated on clinical reports**.

It replaces the role of the MedCAT example pack, which holds two concepts and was never a usable linker.

## Terminologies

| Terminology | Release | Licence, as stated in the release file | Used for |
| --- | --- | --- | --- |
| Mondo Disease Ontology | 2026-12-01 | CC BY 4.0 | disease names, synonyms, parents, locations |
| Uberon | 2026-11-05 | CC BY 3.0 | anatomical names and their organ system |
| Human Disease Ontology | 2026-11-30 | CC0 1.0 | preferred names that Mondo lacks ("hypertension") |

Hash-bound licence evidence is in `rights_registry/open_licence_evidence.json`. The rights rows stay `REVIEW_REQUIRED` until
someone other than their author has reviewed them. SNOMED CT, UMLS and MeSH names are not used. MeSH identifiers appear only
as the cross-references Mondo publishes.

`scripts/build_concept_index.py` builds a local SQLite index from those exact files and refuses any other digest. The index
(29,529 concepts) is not tracked in Git. Without it the report pipeline says `OPEN_CONCEPT_INDEX_UNAVAILABLE` and carries on.

## How a name is matched

1. Longest published name first, after normalising case, accents, UK/US spelling, plurals, possessives and Roman numerals.
2. Then the same words in another order ("adenocarcinoma of the lung"), if the head word is the same.
3. In "mitral and aortic stenosis", the first word is read with the shared head.
4. An abbreviation links only where the report spells it out. Otherwise it is listed as unresolved, with candidates.

Nothing is forced. A name that two concepts share is `AMBIGUOUS` and lists both, including names that Mondo and the Disease
Ontology give to unrelated diseases. A name listed only as related, broader or narrower is `UNLINKED` with candidates.

Some published synonyms would mislead in a report. Mondo lists "hypophysis" (an organ) under hypophysitis, "papilledema"
under optic papillitis and "dysplastic nevus" under neutrophil actin dysfunction. These are left out by hand, and the
index manifest gives the reason for each. Words with a second meaning need context: "ST depression" and "subcutaneous
emphysema" do not link.

Each link keeps its quotation and offsets, how the name matched, and the negation, certainty, time and experiencer that the
rule extractor reads from the sentence. A MedTwin organ system is set only when the concept's definition names organs of
exactly one system and no rule statement already covers the phrase.

## Measured accuracy

Corpora: the NCBI Disease Corpus and BC5CDR, which are PubMed abstracts annotated by people with MeSH or OMIM identifiers.
The rules were tuned on the training parts. The development parts were read once, on 15 December 2026, after commit
`0c4d68987b` froze the code. The test parts remain sealed and unread.

A link counts as correct only if the concept carries the annotated identifier. Scores are strict, with no credit for a
broader or narrower concept.

| Development part | Precision | Recall | F1 (95% interval) |
| --- | --- | --- | --- |
| NCBI, concepts per document (100 documents) | 0.569 | 0.492 | **0.527** (0.482–0.575) |
| BC5CDR, concepts per document (500 documents) | 0.701 | 0.359 | **0.475** (0.448–0.500) |
| NCBI, every mention in the text | 0.477 | 0.383 | 0.425 |
| BC5CDR, every mention in the text | 0.705 | 0.345 | 0.463 |
| NCBI, mention given, concept to find | 0.614 | 0.288 | 0.392 |
| BC5CDR, mention given, concept to find | 0.789 | 0.321 | 0.456 |

On the training parts, concepts per document scored F1 0.571 (NCBI) and 0.465 (BC5CDR).

Full results: [development](open_concept_linking_development_2026-12-15.json) and
[training](open_concept_linking_training_2026-12-15.json), with the digests of the corpora, code and index.

**This is far below the project's 0.98 target, so concept linking is not eligible for validated use.**

Where the score is lost:

- 12% (NCBI) and 35% (BC5CDR) of the annotated document concepts have no equivalent in the index, so they cannot be found.
  Many BC5CDR concepts are symptoms, which a disease ontology does not hold.
- 59 (NCBI) and 118 (BC5CDR) wrong document concepts are one level broader or narrower than the annotated one. They count as wrong.
- Adjectives ("hypertensive patients") and names without their disease word ("fragile X") are not matched.

## Limits

- Abstracts are not clinical reports. Accuracy on reports is unknown until annotated reports, cleared for this use, exist.
- Report-style sentences written for development check behaviour only. They are not evidence of accuracy.
- Findings such as "hemiparesis", "ascites" or "seizure" are mostly absent, because the terminologies hold diseases.
- The list of excluded names came from reading every one-word synonym and the short names without a disease word. Longer
  misleading names may remain.

## Reproduce

```powershell
.venv\Scripts\python.exe scripts\build_concept_index.py --mondo mondo.obo --uberon uberon-basic.obo --doid doid-base.obo --output index.sqlite3
.venv\Scripts\python.exe scripts\evaluate_concept_linker.py CORPUS --index index.sqlite3 --part development --output result.json
```

The app reads `data/external/open-concepts/index.sqlite3`, or the path in `MEDTWIN_CONCEPT_INDEX`. `MEDTWIN_CONCEPT_LINKER=off`
turns the linker off.
