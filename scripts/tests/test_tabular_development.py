"""History protection, fold-local fitting and portable calibrated SVM scoring."""
import csv
import json

import joblib
import numpy as np
import pandas as pd
import pytest
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.svm import SVC

from ml_training import tabular, tabular_development as trainer
from app.services import tabular_inference


def test_predictor_copy_groups_do_not_consult_labels_and_join_patient_components():
    features = pd.DataFrame({'x': [1., 1., 2., 9.], 'category': ['A', 'A', 'B', 'C']})
    # Rows 0 and 1 can have conflicting targets; grouping intentionally takes no target argument.
    groups, keys = trainer.predictor_components(features, pd.Series(['p1', 'p2', 'p2', 'p3']))
    assert groups[0] == groups[1] == groups[2] and groups[2] != groups[3]
    assert keys[0] == keys[1] != keys[2]


def test_history_and_validation_component_closure_never_reassigns_test_to_development():
    original = np.array(['train', 'train', 'val', 'train', 'test', 'val', 'train'])
    components = np.array(['past', 'validation-copy', 'validation-copy', 'test-copy', 'test-copy', 'ok-val', 'ok-train'])
    parts = trainer.development_partition(original, components, {0})
    assert parts.tolist() == ['protected_historical_test', 'excluded_development', 'val',
                             'protected_historical_test', 'protected_historical_test', 'val', 'train']


def test_recorded_test_order_and_labels_identify_membership_without_rescoring(tmp_path):
    X = pd.DataFrame({'x': np.arange(84, dtype=float)})
    y = pd.Series(np.tile([0, 1], 42)); groups = pd.Series(np.arange(84).astype(str))
    parts = tabular.split(y, groups)
    folder = tmp_path / 'artifacts/training/synthetic-001'; folder.mkdir(parents=True)
    (folder / 'config.json').write_text(json.dumps({'model_id': 'synthetic', 'config': {'seed': tabular.SEED}}))
    predictions = folder / 'predictions_test.csv'
    with predictions.open('w', newline='') as handle:
        writer = csv.writer(handle); writer.writerow(['group', 'label', 'probability_calibrated'])
        writer.writerows(zip(groups[parts == 'test'], y[parts == 'test'], np.zeros(sum(parts == 'test'))))
    model = {'artifact_bundle': {'held_out_predictions_path': str(predictions.relative_to(tmp_path))}}
    current, protected, history = trainer.recorded_partitions(X, y, groups, {'model_id': 'synthetic'}, model, tmp_path)
    assert np.array_equal(current, parts) and protected == set(np.flatnonzero(parts == 'test'))
    assert history[0]['matched_protocols'] == ['original_patient_keys']


def test_grouped_selection_fits_preprocessing_on_training_only_and_reloads(tmp_path, monkeypatch):
    rng = np.random.default_rng(18)
    X = pd.DataFrame({'x': rng.normal(size=90), 'missing': [np.nan if i % 7 == 0 else float(i % 4) for i in range(90)]})
    y = pd.Series((X['x'] > 0).astype(int)); groups = np.array([f'person-{i}' for i in range(90)])
    template = Pipeline([('prepare', tabular.preprocessor(X)), ('model', SVC(C=1))])
    monkeypatch.setattr(trainer, 'candidate_models', lambda _: {'svm': template})
    checkpoint, selection = trainer.select_training_only(X, y, groups)
    assert checkpoint['raw_score_method'] == 'decision_function'
    assert not selection['validation_or_test_used_for_selection']
    assert len(selection['fold_ids']) == 90
    imputer = checkpoint['pipeline'].named_steps['prepare'].named_transformers_['numeric'].named_steps['impute']
    assert imputer.statistics_[0] == pytest.approx(X['x'].median())
    checkpoint['features'] = list(X.columns)
    validation = pd.DataFrame({'x': [10000., -10000.], 'missing': [np.nan, np.nan]})
    first = tabular_inference.score_frame(checkpoint, validation)
    path = tmp_path / 'candidate.joblib'; joblib.dump(checkpoint, path)
    assert np.array_equal(first, tabular_inference.score_frame(joblib.load(path), validation))
    assert imputer.statistics_[0] == pytest.approx(X['x'].median())


def test_legacy_api_and_cli_refuse_fixed_path_publication(monkeypatch):
    monkeypatch.setattr(tabular, 'register_dataset', lambda *_: pytest.fail('Unsafe registry write was attempted'))
    with pytest.raises(RuntimeError, match='FIXED_PATH_PUBLICATION_DISABLED'):
        tabular.train_cohort('breast-cancer')
    monkeypatch.setattr('sys.argv', ['tabular', '--cohort', 'breast-cancer'])
    with pytest.raises(SystemExit) as error: tabular.main()
    assert error.value.code == 2


def test_unknown_checkpoint_score_method_is_typed_refusal():
    with pytest.raises(tabular_inference.InferenceNotPermitted, match='SCORE_METHOD_UNSUPPORTED'):
        tabular_inference.score_frame({'pipeline': None, 'features': ['x'], 'raw_score_method': 'unreviewed'}, pd.DataFrame({'x': [1.]}))


def test_perfect_cluster_scores_do_not_produce_zero_width_certification():
    labels = np.tile([0, 1], 20); scores = labels * .8 + .1
    result = trainer.diagnostics(labels, scores, np.array([f'g{i}' for i in range(40)]), .5, rounds=100)
    assert result['metrics']['accuracy'] == 1
    assert result['confidence_intervals_95']['accuracy']['status'] == 'NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL'


def test_small_class_support_withholds_macro_interval_consistently():
    labels = np.array([1] * 4 + [0] * 18)
    scores = np.linspace(.05, .95, len(labels))
    result = trainer.diagnostics(labels, scores, np.array([f'g{i}' for i in range(len(labels))]), .5, rounds=100)
    assert result['confidence_intervals_95']['status'] == 'NOT_COMPUTED_SMALL_SAMPLE'
    assert 'macro_f1' not in result['confidence_intervals_95']
