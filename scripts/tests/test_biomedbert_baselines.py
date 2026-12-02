"""Comparator mappings for BiomedBERT Phase 1 (no WSL call: synthetic worker replies, offline tokenizer)."""
import pytest
from transformers import BertTokenizerFast

from ml_training.biomed_corpora import Document, Span
from ml_training.biomedbert_baselines import context_cue_spans, context_scope_predictions, offsets_only, scispacy_spans
from ml_training.biomedbert_phase1 import scope_scores

WORDS = ["we", "found", "no", "evidence", "of", "possible", "infection", "results", "are", "clear", "."]


@pytest.fixture(scope="module")
def tokenizer(tmp_path_factory):
    vocab = tmp_path_factory.mktemp("vocab") / "vocab.txt"
    vocab.write_text("\n".join(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *WORDS]) + "\n", encoding="utf-8")
    return BertTokenizerFast(vocab_file=str(vocab), do_lower_case=True)


def bioscope():
    text = "We found no evidence of possible infection. Results are clear."
    negation, speculation = Span(9, 11, "NEGATION_CUE"), Span(24, 32, "SPECULATION_CUE")
    return Document("bs", text, [negation, speculation], sentences=[(0, 43), (44, 62)],
                    cue_scopes=[(negation, (9, 42)), (speculation, (24, 42))])


# The reply medSpaCy 1.3.1 actually gave for this sentence through scripts/nlp_baselines/medspacy_cue_worker.py.
CONTEXT_REPLY = {"documents": [{"id": "bs", "modifiers": [
    {"category": "NEGATED_EXISTENCE", "start": 9, "end": 23, "scope_start": 24, "scope_end": 43},
    {"category": "POSSIBLE_EXISTENCE", "start": 24, "end": 32, "scope_start": 33, "scope_end": 43}]}]}


def test_scispacy_entities_are_filtered_to_the_task_labels():
    documents = [Document("a", "Aspirin induced asthma.")]
    reply = {"documents": [{"id": "a", "entities": [{"label": "DISEASE", "start": 16, "end": 22},
                                                    {"label": "CHEMICAL", "start": 0, "end": 7}]}]}
    assert scispacy_spans(reply, documents, ("DISEASE",)) == [[Span(16, 22, "DISEASE")]]
    assert scispacy_spans(reply, documents, ("CHEMICAL", "DISEASE"))[0][0] == Span(0, 7, "CHEMICAL")


def test_context_cues_keep_their_phrase_boundaries_so_exact_match_shows_the_scheme_difference():
    cues = context_cue_spans(CONTEXT_REPLY, [bioscope()])[0]
    assert cues == [Span(9, 23, "NEGATION_CUE"), Span(24, 32, "SPECULATION_CUE")]
    assert Span(9, 11, "NEGATION_CUE") not in cues  # BioScope's "no" against ConText's "no evidence of"


def test_context_scope_is_the_cue_phrase_plus_its_window_and_a_missing_cue_predicts_nothing(tokenizer):
    items = offsets_only(tokenizer, [bioscope()])
    examples, predicted = context_scope_predictions(CONTEXT_REPLY, items)
    words = [items[0].document.text[a:b] for a, b in items[0].offsets]
    negation_words = [w for w, inside in zip(words, predicted[0].tolist()) if inside]
    assert negation_words == ["no", "evidence", "of", "possible", "infection", "."]  # ConText's window includes the full stop
    scores = scope_scores(examples, predicted)
    assert scores["cues"] == 2 and scores["pcs"] == 0.0  # the full stop makes neither scope exactly BioScope's
    empty = {"documents": [{"id": "bs", "modifiers": []}]}
    _, nothing = context_scope_predictions(empty, items)
    assert all(int(p.sum()) == 0 for p in nothing)
