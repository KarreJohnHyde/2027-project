"""BiomedBERT Phase 1 summary helpers on synthetic spans and reports (no encoder, corpus or held-out data)."""
from ml_training.biomed_corpora import Span
from scripts import biomedbert_phase1_summary as summary


def test_boundary_analysis_separates_exact_boundary_type_missed_and_spurious():
    gold = [[Span(0, 5, "DISEASE"), Span(10, 20, "DISEASE"), Span(30, 35, "CHEMICAL"), Span(50, 55, "CHEMICAL")]]
    predicted = [[Span(0, 5, "DISEASE"), Span(12, 20, "DISEASE"), Span(30, 35, "DISEASE"), Span(70, 75, "CHEMICAL")]]
    result = summary.boundary_analysis(gold, predicted, ("CHEMICAL", "DISEASE"))
    assert result["DISEASE"] == {"gold": 2, "exact": 1, "boundary": 1, "type": 0, "missed": 0, "spurious": 0}
    # CHEMICAL at 30-35 overlaps only a DISEASE prediction: a type error; 50-55 is missed; 70-75 overlaps nothing.
    assert result["CHEMICAL"] == {"gold": 2, "exact": 0, "boundary": 0, "type": 1, "missed": 1, "spurious": 1}
    assert result["all"]["gold"] == 4 and result["all"]["exact"] == 1


def test_span_confusion_counts_cross_label_matches_misses_and_unmatched_predictions():
    gold = [[Span(0, 5, "DISEASE"), Span(10, 20, "CHEMICAL"), Span(30, 35, "CHEMICAL")]]
    predicted = [[Span(0, 5, "DISEASE"), Span(12, 20, "DISEASE"), Span(40, 45, "CHEMICAL")]]
    matrix = summary.span_confusion(gold, predicted, ("CHEMICAL", "DISEASE"))
    assert matrix["DISEASE"] == {"CHEMICAL": 0, "DISEASE": 1, "MISSED": 0}
    assert matrix["CHEMICAL"] == {"CHEMICAL": 0, "DISEASE": 1, "MISSED": 1}
    assert matrix["NONE"] == {"CHEMICAL": 1, "DISEASE": 0, "MISSED": 0}


def test_candidate_rows_report_stopping_and_the_chosen_index_and_task_seconds_are_differences():
    report = {"task_id": "ncbi-disease-ner", "chosen_index": 1, "budget_seconds_used": 900.0, "candidates": [
        {"candidate": {"head": "linear", "learning_rate": 1e-3}, "best_epoch": 4, "selection_micro_f1": 0.7,
         "history": [{}] * 9},
        {"candidate": {"head": "linear", "learning_rate": 3e-4}, "best_epoch": 30, "selection_micro_f1": 0.8,
         "history": [{}] * 30},
        {"candidate": {"head": "mlp", "learning_rate": 1e-3}, "best_epoch": 0, "selection_micro_f1": None, "history": [{}] * 6}]}
    rows = summary.candidate_rows(report)
    assert [r["stopping"] for r in rows] == ["early stop (patience 5)", "max epochs", "no selection score"]
    assert [r["outcome"] for r in rows] == ["COMPLETED", "INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS", "FAILED_NO_SCORE"]
    degenerate = {**report, "candidates": [{"candidate": {"head": "linear", "learning_rate": 3e-4}, "best_epoch": 1,
                                            "selection_micro_f1": 0.004, "history": [{}] * 6},
                                           {"candidate": {"head": "mlp", "learning_rate": 1e-3}, "best_epoch": 29,
                                            "selection_micro_f1": 0.38, "history": [{}] * 30}]}
    assert [r["outcome"] for r in summary.candidate_rows(degenerate)] == [
        "FAILED_EARLY_STOP_FROM_DEGENERATE_START", "INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS"]
    assert [r["chosen"] for r in rows] == [False, True, False]
    scope = {**report, "task_id": "bioscope-scope", "candidates": [{**report["candidates"][0], "selection_pcs": 0.5}]}
    assert summary.candidate_rows(scope)[0]["metric"] == "selection_pcs"
    seconds = summary.task_seconds({"a": {"budget_seconds_used": 900.0}, "b": {"budget_seconds_used": 2000.5}})
    assert seconds == {"a": 900.0, "b": 1100.5}
