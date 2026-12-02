"""Phase 1 whole-document tokenisation: unchanged up to 32,768 characters, the same tokenizer call beyond (fake tokenizer)."""
import pytest

from ml_training import biomedbert_phase1 as phase1


class FakeFastTokenizer:
    is_fast, cls_token_id, sep_token_id = True, 101, 102

    def __init__(self):
        self.calls = []

    def __call__(self, text, **kwargs):
        self.calls.append(kwargs)
        words, offsets, position = text.split(), [], 0
        for word in words:
            start = text.index(word, position)
            offsets.append((start, start + len(word)))
            position = start + len(word)
        return {"input_ids": list(range(len(words))), "offset_mapping": offsets}


def test_documents_within_the_clinical_cap_go_through_the_original_function(monkeypatch):
    seen = []
    monkeypatch.setattr(phase1, "_tokens", lambda tokenizer, text: seen.append(text) or ([1], [(0, 1)]))
    assert phase1.document_tokens(FakeFastTokenizer(), "short text") == ([1], [(0, 1)]) and seen == ["short text"]


def test_longer_documents_get_the_same_tokenizer_call_without_the_cap():
    tokenizer = FakeFastTokenizer()
    text = "word " * 10_000  # 50,000 characters
    ids, offsets = phase1.document_tokens(tokenizer, text)
    assert len(ids) == 10_000 and offsets[-1] == (49_995, 49_999)
    assert tokenizer.calls == [{"add_special_tokens": False, "return_offsets_mapping": True, "truncation": False, "verbose": False}]


def test_empty_or_slow_tokenizer_inputs_are_still_refused():
    with pytest.raises(ValueError, match="nonempty"):
        phase1.document_tokens(FakeFastTokenizer(), "   ")
    slow = FakeFastTokenizer()
    slow.is_fast = False
    with pytest.raises(ValueError, match="fast BERT tokenizer"):
        phase1.document_tokens(slow, "word " * 10_000)
