"""BiomedBERT Phase 1 runner on a tiny random BERT and synthetic documents (no real model, corpus or sealed data)."""
import json

import pytest
import torch
from transformers import BertConfig, BertModel, BertTokenizerFast

from ml_training.biomed_corpora import Document, Span
from ml_training.biomedbert_phase1 import (IGNORE, BudgetExceeded, Ledger, bio_targets, encode, evaluate_held_out,
                                          make_head, select, span_scores, tags_for, train_candidate, write_freeze_record)

WORDS = ["aspirin", "caused", "asthma", "no", "evidence", "of", "renal", "failure", "patients", "took", "ibuprofen", "rash",
         "with", "and", "the", "."]
LABELS = ("CHEMICAL", "DISEASE")
TAGS = tags_for(LABELS)


@pytest.fixture(scope="module")
def tiny(tmp_path_factory):
    vocab = tmp_path_factory.mktemp("vocab") / "vocab.txt"
    vocab.write_text("\n".join(["[PAD]", "[UNK]", "[CLS]", "[SEP]", "[MASK]", *WORDS]) + "\n", encoding="utf-8")
    tokenizer = BertTokenizerFast(vocab_file=str(vocab), do_lower_case=True)
    torch.manual_seed(0)
    model = BertModel(BertConfig(vocab_size=len(WORDS) + 5, hidden_size=16, num_hidden_layers=1, num_attention_heads=2,
                                 intermediate_size=32, max_position_embeddings=64), add_pooling_layer=False)
    return model, tokenizer


def document(doc_id, text, spans=()):
    return Document(doc_id, text, [Span(*s) for s in spans])


def labelled(doc_id, chemical, disease):
    text = f"patients took {chemical} and the {chemical} caused {disease} ."
    first = text.index(chemical)
    second = text.index(chemical, first + 1)
    d = text.index(disease)
    return document(doc_id, text, [(first, first + len(chemical), "CHEMICAL"), (second, second + len(chemical), "CHEMICAL"),
                                   (d, d + len(disease), "DISEASE")])


def test_every_source_token_gets_one_cached_feature_row(tiny):
    model, tokenizer = tiny
    (item,) = encode(model, tokenizer, [document("d", "aspirin caused asthma . " * 6)], max_tokens=10)
    assert item.features.shape == (len(item.offsets), 16) and item.features.dtype == torch.float16
    assert [item.document.text[a:b] for a, b in item.offsets[:3]] == ["aspirin", "caused", "asthma"]


def test_misaligned_gold_spans_are_ignored_and_counted_not_moved(tiny):
    model, tokenizer = tiny
    (item,) = encode(model, tokenizer, [document("d", "aspirin caused asthma .", [(0, 7, "CHEMICAL"), (16, 19, "DISEASE")])])
    target, counts = bio_targets(item, TAGS)
    assert target.tolist()[:3] == [TAGS.index("B:CHEMICAL"), 0, IGNORE] and counts["misaligned"] == 1


def test_exact_match_scoring_counts_partial_overlap_as_both_errors_and_keeps_undefined_as_none():
    gold = [[Span(0, 12, "DISEASE")]]
    scores = span_scores(gold, [[Span(0, 5, "DISEASE")]], ("DISEASE", "CHEMICAL"))
    assert (scores["DISEASE"]["tp"], scores["DISEASE"]["fp"], scores["DISEASE"]["fn"]) == (0, 1, 1)
    assert scores["CHEMICAL"]["precision"] is None and scores["CHEMICAL"]["f1"] is None


def test_a_head_learns_a_separable_task_and_every_epoch_is_charged_to_the_ledger(tiny, tmp_path):
    model, tokenizer = tiny
    train = encode(model, tokenizer, [labelled(f"t{i}", c, d) for i, (c, d) in
                                      enumerate([("aspirin", "asthma"), ("ibuprofen", "rash"), ("aspirin", "rash"),
                                                 ("ibuprofen", "asthma")] * 4)])
    selection = encode(model, tokenizer, [labelled("s0", "aspirin", "rash"), labelled("s1", "ibuprofen", "asthma")])
    ledger = Ledger(tmp_path / "ledger.json")
    head, result = train_candidate(train, selection, TAGS, LABELS, {"head": "linear", "learning_rate": 0.05}, ledger,
                                   max_epochs=40, patience=40)
    assert result["selection_micro_f1"] == 1.0
    assert len(ledger.entries) == len(result["history"]) and ledger.used >= 0
    assert json.loads((tmp_path / "ledger.json").read_text())[0]["step"].startswith("train linear")


def test_the_budget_stops_training_before_another_epoch(tiny, tmp_path):
    model, tokenizer = tiny
    items = encode(model, tokenizer, [labelled("t", "aspirin", "asthma")])
    with pytest.raises(BudgetExceeded):
        train_candidate(items, items, TAGS, LABELS, {"head": "linear", "learning_rate": 1e-3}, Ledger(tmp_path / "l.json", 0))


def test_selection_ties_go_to_the_earlier_registered_candidate():
    assert select([{"selection_micro_f1": 0.8}, {"selection_micro_f1": 0.9}, {"selection_micro_f1": 0.9}]) == 1
    with pytest.raises(ValueError):
        select([{"selection_micro_f1": None}])


def _approve(directory, **overrides):
    """What the driver writes only after the owner approves this frozen candidate in chat (synthetic here)."""
    import hashlib
    import json

    record = json.loads((directory / "frozen-candidate.json").read_text(encoding="utf-8"))
    report = directory / "development-report.json"
    if not report.exists():
        report.write_text('{"synthetic": true}\n', encoding="utf-8")
    approval = {key: record[key] for key in ("task_id", "protocol_sha256", "head_state_sha256")}
    approval.update(development_report_sha256=hashlib.sha256(report.read_bytes()).hexdigest(), approved_by="owner",
                    approval_source="synthetic test")
    approval.update(overrides)
    (directory / "held-out-approval.json").write_text(json.dumps(approval), encoding="utf-8")


def test_held_out_approval_binds_task_protocol_head_and_development_report():
    from ml_training.biomedbert_phase1 import held_out_refusals

    record = {"task_id": "ncbi-disease-ner", "protocol_sha256": "p" * 64, "head_state_sha256": "h" * 64}
    good = dict(record, development_report_sha256="d" * 64, approved_by="owner", approval_source="chat 2026-11-28")
    assert held_out_refusals(record, good, "d" * 64) == []
    assert held_out_refusals(record, None, "d" * 64) == ["NO_OWNER_APPROVAL"]
    assert held_out_refusals(record, dict(good, head_state_sha256="x" * 64), "d" * 64) == ["APPROVAL_HEAD_STATE_SHA256_MISMATCH"]
    assert held_out_refusals(record, dict(good, task_id="bc5cdr-ner"), "d" * 64) == ["APPROVAL_TASK_ID_MISMATCH"]
    # The development report changed after the owner saw it, or was never written.
    assert held_out_refusals(record, good, "e" * 64) == ["APPROVAL_NOT_FOR_THIS_DEVELOPMENT_REPORT"]
    assert held_out_refusals(record, good, None) == ["APPROVAL_NOT_FOR_THIS_DEVELOPMENT_REPORT"]
    assert held_out_refusals(record, dict(good, approved_by="claude"), "d" * 64) == ["APPROVAL_NOT_RECORDED_AS_THE_OWNERS"]
    assert held_out_refusals(record, dict(good, approval_source=" "), "d" * 64) == ["APPROVAL_NOT_RECORDED_AS_THE_OWNERS"]


def test_held_out_runs_once_for_the_frozen_head_only(tiny, tmp_path):
    model, tokenizer = tiny
    items = encode(model, tokenizer, [labelled("h", "aspirin", "asthma")])
    head = make_head("linear", 16, len(TAGS))
    write_freeze_record(tmp_path, "bc5cdr-ner", "f" * 64, {"candidate": {}, "best_epoch": 1, "selection_micro_f1": 0.5}, head)
    with pytest.raises(FileExistsError):
        write_freeze_record(tmp_path, "bc5cdr-ner", "f" * 64, {"candidate": {}, "best_epoch": 1, "selection_micro_f1": 0.5}, head)
    with pytest.raises(ValueError, match="not the frozen candidate"):
        evaluate_held_out(tmp_path, make_head("linear", 16, len(TAGS)), items, TAGS, LABELS)
    with pytest.raises(PermissionError, match="NO_OWNER_APPROVAL"):
        evaluate_held_out(tmp_path, head, items, TAGS, LABELS)
    _approve(tmp_path)
    report = evaluate_held_out(tmp_path, head, items, TAGS, LABELS)
    assert report["documents"] == 1 and "micro" in report["scores"]
    with pytest.raises(PermissionError, match="already opened"):
        evaluate_held_out(tmp_path, head, items, TAGS, LABELS)


# Further cases requested by the owner (26 Nov 2026), on the tiny model and synthetic text only.
from ml_training.biomedbert_phase1 import (decode, load_cache, predict_scopes, save_cache, scope_examples, scope_scores,
                                          train_scope_candidate, verify_data_files)
from scripts import biomedbert_bundle as bundle


def test_multi_token_entities_round_trip_through_bio_targets_and_decoding(tiny):
    model, tokenizer = tiny
    text = "patients took aspirin and renal failure ."
    gold = [Span(14, 21, "CHEMICAL"), Span(26, 39, "DISEASE")]
    (item,) = encode(model, tokenizer, [Document("d", text, gold)])
    target, counts = bio_targets(item, TAGS)
    assert target.tolist()[4:6] == [TAGS.index("B:DISEASE"), TAGS.index("I:DISEASE")] and counts["misaligned"] == 0
    assert decode(item.document, item.offsets, target.tolist(), TAGS) == gold


def test_overlapping_gold_spans_keep_the_longer_span_and_are_counted(tiny):
    model, tokenizer = tiny
    (item,) = encode(model, tokenizer, [Document("d", "renal failure .", [Span(0, 13, "DISEASE"), Span(6, 13, "DISEASE")])])
    target, counts = bio_targets(item, TAGS)
    assert counts["overlapping"] == 1 and target.tolist()[:2] == [TAGS.index("B:DISEASE"), TAGS.index("I:DISEASE")]


def test_spans_crossing_window_boundaries_survive_truncation_into_windows(tiny):
    model, tokenizer = tiny
    text = " ".join(["patients took aspirin and renal failure ."] * 6)
    gold = []
    for start in range(0, len(text), len("patients took aspirin and renal failure .") + 1):
        gold += [Span(start + 14, start + 21, "CHEMICAL"), Span(start + 26, start + 39, "DISEASE")]
    (item,) = encode(model, tokenizer, [Document("d", text, gold)], max_tokens=10)  # many short windows
    assert item.features.shape[0] == len(item.offsets) == 42
    target, _ = bio_targets(item, TAGS)
    assert decode(item.document, item.offsets, target.tolist(), TAGS) == gold


def bioscope_document():
    text = "We found no evidence of possible infection. Results are clear."
    negation, speculation = Span(9, 11, "NEGATION_CUE"), Span(24, 32, "SPECULATION_CUE")
    return Document("bs", text, [negation, speculation], sentences=[(0, 43), (44, 62)],
                    cue_scopes=[(negation, (9, 42)), (speculation, (24, 42))])


def test_negation_and_speculation_cue_boundaries_are_exact(tiny):
    model, tokenizer = tiny
    tags = tags_for(("NEGATION_CUE", "SPECULATION_CUE"))
    (item,) = encode(model, tokenizer, [bioscope_document()])
    target, counts = bio_targets(item, tags)
    assert counts == {"misaligned": 0, "overlapping": 0}
    assert decode(item.document, item.offsets, target.tolist(), tags) == item.document.spans


def test_scope_labels_follow_nested_scope_boundaries_and_pcs_is_exact(tiny):
    model, tokenizer = tiny
    (item,) = encode(model, tokenizer, [bioscope_document()])
    (negation, speculation), counts = scope_examples(item)
    words = [item.document.text[a:b] for a, b in item.offsets]
    assert [w for w, inside in zip(words, negation.labels.tolist()) if inside] == ["no", "evidence", "of", "possible", "infection"]
    assert [w for w, inside in zip(words, speculation.labels.tolist()) if inside] == ["possible", "infection"]
    # sentence 1 only: 7 words plus its full stop, which lies just outside both scopes
    assert len(negation.tokens) == 8 and negation.labels.tolist()[-1] == 0
    assert counts == {"cues_without_scope": 0, "cue_outside_sentence": 0}
    perfect = scope_scores([negation, speculation], [negation.labels, speculation.labels])
    assert perfect["pcs"] == 1.0 and perfect["f1"] == 1.0
    one_wrong = speculation.labels.clone()
    one_wrong[0] = 1
    assert scope_scores([negation, speculation], [negation.labels, one_wrong])["pcs"] == 0.5


def test_the_scope_head_trains_under_the_ledger(tiny, tmp_path):
    model, tokenizer = tiny
    examples, _ = scope_examples(encode(model, tokenizer, [bioscope_document()])[0])
    head, result = train_scope_candidate(examples * 8, examples, {"head": "linear", "learning_rate": 0.05},
                                         Ledger(tmp_path / "l.json"), max_epochs=60, patience=60)
    assert result["selection_pcs"] == 1.0 and len(predict_scopes(head, examples)) == 2


def test_the_scope_held_out_pass_uses_the_same_once_only_owner_gate(tiny, tmp_path):
    from ml_training.biomedbert_phase1 import evaluate_held_out_scope

    model, tokenizer = tiny
    examples, _ = scope_examples(encode(model, tokenizer, [bioscope_document()])[0])
    head = make_head("linear", 3 * 16, 2)
    write_freeze_record(tmp_path, "bioscope-scope", "f" * 64, {"candidate": {}, "best_epoch": 1, "selection_pcs": 0.5}, head)
    with pytest.raises(PermissionError, match="NO_OWNER_APPROVAL"):
        evaluate_held_out_scope(tmp_path, head, examples)
    assert not (tmp_path / "held-out-started.json").exists()  # a refusal opens nothing
    _approve(tmp_path)
    (tmp_path / "development-report.json").write_text('{"changed": true}\n', encoding="utf-8")
    with pytest.raises(PermissionError, match="APPROVAL_NOT_FOR_THIS_DEVELOPMENT_REPORT"):
        evaluate_held_out_scope(tmp_path, head, examples)
    _approve(tmp_path)
    assert evaluate_held_out_scope(tmp_path, head, examples)["cues"] == 2
    with pytest.raises(PermissionError, match="already opened"):
        evaluate_held_out_scope(tmp_path, head, examples)


def test_held_out_span_report_keeps_the_registered_fields_and_adds_labelled_descriptive_outputs(tiny, tmp_path):
    model, tokenizer = tiny
    items = encode(model, tokenizer, [labelled("h", "aspirin", "asthma")])
    head = make_head("linear", 16, len(TAGS))
    write_freeze_record(tmp_path, "bc5cdr-ner", "f" * 64, {"candidate": {}, "best_epoch": 1, "selection_micro_f1": 0.5}, head)
    _approve(tmp_path)
    report = evaluate_held_out(tmp_path, head, items, TAGS, LABELS)
    assert {"task_id", "documents", "scores", "micro_f1_ci95", "predictions"} <= set(report)
    descriptive = report["descriptive"]
    gold = items[0].document.spans
    assert descriptive["label"] == "DESCRIPTIVE_NOT_REGISTERED"
    assert descriptive["support"] == {label: sum(s.label == label for s in gold) for label in LABELS}
    assert set(descriptive["confusion"]) == {"CHEMICAL", "DISEASE", "NONE"} and "all" in descriptive["boundaries"]
    assert report["document_ids"] == ["h"]


def test_descriptive_macro_is_undefined_when_any_label_is():
    from ml_training.biomedbert_phase1 import descriptive_spans

    gold = [[Span(0, 3, "CHEMICAL")]]
    result = descriptive_spans(gold, [[Span(0, 3, "CHEMICAL")]], ("CHEMICAL", "DISEASE"))
    assert result["macro"] == {"precision": None, "recall": None, "f1": None}  # DISEASE has no gold and no prediction
    assert descriptive_spans(gold, [[Span(0, 3, "CHEMICAL")]], ("CHEMICAL",))["macro"]["f1"] == 1.0


def test_the_scope_bootstrap_resamples_documents_and_is_exact_on_a_perfect_head():
    import torch

    from ml_training.biomedbert_phase1 import ScopeExample, bootstrap_scope

    def example(document_id, labels):
        tensor = torch.tensor(labels)
        return ScopeExample(document_id, Span(0, 1, "NEGATION_CUE"), list(range(len(labels))), torch.zeros(len(labels), 2),
                            torch.zeros(2), tensor)

    examples = [example("a", [1, 1, 0]), example("a", [0, 1, 1]), example("b", [1, 0, 0])]
    perfect = bootstrap_scope(examples, [e.labels for e in examples], resamples=200)
    assert perfect["documents"] == 2 and perfect["token_f1"] == {"status": "COMPUTED", "low": 1.0, "high": 1.0}
    assert perfect["pcs"]["low"] == perfect["pcs"]["high"] == 1.0 and perfect["unit"] == "document"
    noisy = bootstrap_scope(examples, [torch.tensor([1, 1, 0]), torch.tensor([0, 0, 0]), torch.tensor([1, 0, 0])], resamples=500)
    assert 0 <= noisy["pcs"]["low"] <= noisy["pcs"]["high"] <= 1 and noisy["pcs"]["low"] < 1
    assert bootstrap_scope([], []) == {"status": "NOT_ESTIMABLE"}


def test_the_scope_held_out_report_has_registered_intervals_and_raw_predictions(tiny, tmp_path):
    from ml_training.biomedbert_phase1 import evaluate_held_out_scope

    model, tokenizer = tiny
    examples, counts = scope_examples(encode(model, tokenizer, [bioscope_document()])[0])
    head = make_head("linear", 3 * 16, 2)
    write_freeze_record(tmp_path, "bioscope-scope", "f" * 64, {"candidate": {}, "best_epoch": 1, "selection_pcs": 0.5}, head)
    _approve(tmp_path)
    report = evaluate_held_out_scope(tmp_path, head, examples, counts)
    assert report["ci95"]["unit"] == "document" and "token_f1" in report["ci95"] and "pcs" in report["ci95"]
    assert len(report["predictions"]) == report["cues"] == 2 and report["documents"] == 1
    assert set(report["predictions"][0]) == {"document_id", "cue", "tokens", "predicted_in_scope", "gold_in_scope"}
    assert report["cue_counts"] == counts


def test_the_feature_cache_is_refused_after_any_change(tiny, tmp_path):
    model, tokenizer = tiny
    documents = [labelled("a", "aspirin", "asthma"), labelled("b", "ibuprofen", "rash")]
    items = encode(model, tokenizer, documents)
    path = tmp_path / "cache" / "features.pt"
    save_cache(path, items, encoder_sha256="e" * 64, data_sha256={"train.txt": "d" * 64})
    loaded = load_cache(path, documents, encoder_sha256="e" * 64, data_sha256={"train.txt": "d" * 64})
    assert all(torch.equal(x.features, y.features) and x.offsets == y.offsets for x, y in zip(items, loaded))
    for kwargs, error in (({"encoder_sha256": "f" * 64, "data_sha256": {"train.txt": "d" * 64}}, "ENCODER_MISMATCH"),
                          ({"encoder_sha256": "e" * 64, "data_sha256": {"train.txt": "0" * 64}}, "DATA_MISMATCH")):
        with pytest.raises(ValueError, match=error):
            load_cache(path, documents, **kwargs)
    with pytest.raises(ValueError, match="DOCUMENTS_MISMATCH"):
        load_cache(path, documents[::-1], encoder_sha256="e" * 64, data_sha256={"train.txt": "d" * 64})
    path.write_bytes(path.read_bytes() + b"x")
    with pytest.raises(ValueError, match="FEATURE_CACHE_CHANGED"):
        load_cache(path, documents, encoder_sha256="e" * 64, data_sha256={"train.txt": "d" * 64})


def test_dataset_files_are_rehashed_and_sealed_files_are_skipped_unless_asked(tmp_path):
    (tmp_path / "c" / "download").mkdir(parents=True)
    (tmp_path / "c" / "sealed").mkdir()
    (tmp_path / "c" / "download" / "train.txt").write_bytes(b"train")
    (tmp_path / "c" / "sealed" / "test.txt").write_bytes(b"test")
    import hashlib
    expected = {"c/download/train.txt": hashlib.sha256(b"train").hexdigest(), "c/sealed/test.txt": "0" * 64}
    assert list(verify_data_files(tmp_path, expected)) == ["c/download/train.txt"]
    with pytest.raises(ValueError, match="DATA_HASH_MISMATCH: c/sealed/test.txt"):
        verify_data_files(tmp_path, expected, include_sealed=True)
    (tmp_path / "c" / "download" / "train.txt").write_bytes(b"changed")
    with pytest.raises(ValueError, match="DATA_HASH_MISMATCH: c/download/train.txt"):
        verify_data_files(tmp_path, expected)


def test_the_model_bundle_check_refuses_changed_weights(tmp_path, monkeypatch):
    import hashlib
    publisher, converted = tmp_path / "publisher", tmp_path / "safetensors"
    publisher.mkdir()
    converted.mkdir()
    (publisher / "w.bin").write_bytes(b"abc")
    (converted / "model.safetensors").write_bytes(b"xyz")
    monkeypatch.setattr(bundle, "FILES", {"w.bin": (3, hashlib.sha256(b"abc").hexdigest())})
    monkeypatch.setattr(bundle, "PUBLISHER", publisher)
    monkeypatch.setattr(bundle, "CONVERTED", converted)
    monkeypatch.setattr(bundle, "RECEIPT", tmp_path / "receipt.json")
    files = bundle._check_publisher_files()
    (tmp_path / "receipt.json").write_text(json.dumps({"publisher_files": files, "conversion": {"files": {
        "model.safetensors": {"sha256": hashlib.sha256(b"xyz").hexdigest()}}}}))
    bundle.verify()
    (converted / "model.safetensors").write_bytes(b"xyZ")
    with pytest.raises(SystemExit, match="CONVERTED_FILE_CHANGED"):
        bundle.verify()
    (publisher / "w.bin").write_bytes(b"abd")
    with pytest.raises(SystemExit, match="PUBLISHER_HASH_MISMATCH"):
        bundle.verify()
