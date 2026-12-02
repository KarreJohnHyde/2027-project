"""CPU candidate algorithms. They never publish models or alter existing artifacts."""
import numpy as np

SEED = 20261117
PENALTIES = (0.1, 1., 10., 100.)


def patient_key(record):
    # PhysioNet MIT-BIH 1.0.0: records 201 and 202 are the same individual.
    return "201-202" if int(record) in (201, 202) else str(record)


def independent_records(development, test):
    held_patients = {patient_key(r) for r in test}
    excluded = [r for r in development if patient_key(r) in held_patients]
    return [r for r in development if r not in excluded], list(test), excluded


def assert_patient_disjoint(parts):
    owners = {}
    for split, records in parts.items():
        for record in records:
            patient = patient_key(record)
            if patient in owners and owners[patient] != split:
                raise ValueError("PATIENT_SPLIT_LEAKAGE")
            owners[patient] = split


def fit_survival_development(X, time, event, feature_names):
    import importlib
    from threadpoolctl import threadpool_limits
    # Load numerical libraries before applying limits, including libraries loaded by torch/sklearn.
    importlib.import_module("sklearn.model_selection")
    importlib.import_module("ml_training.survival")
    with threadpool_limits(limits=2):
        return _fit_survival_development(X, time, event, feature_names)


def _fit_survival_development(X, time, event, feature_names):
    """Select probability skill on development folds, with fold-local scaling."""
    from sklearn.model_selection import StratifiedKFold
    from ml_training.survival import cox_fit, breslow, kaplan_meier, evaluate
    X, time, event = np.asarray(X), np.asarray(time), np.asarray(event)
    if X.ndim != 2 or len(X) != len(time) or len(time) != len(event) or len(X) < 25:
        raise ValueError("SURVIVAL_DEVELOPMENT_ROWS_INVALID")
    if not np.isfinite(X).all() or not np.isfinite(time).all() or np.any(time <= 0) or set(event) != {0, 1}:
        raise ValueError("SURVIVAL_VALUES_INVALID")
    # Follow-up time and outcome must never enter the predictor matrix.
    if len(feature_names) != X.shape[1] or any(f.lower() in {"time", "death_event", "event", "status"} for f in feature_names):
        raise ValueError("SURVIVAL_TARGET_LEAKAGE")
    subsets = [tuple(range(X.shape[1]))]
    core = tuple(i for i, name in enumerate(feature_names) if name in {"ejection_fraction", "log_serum_creatinine"})
    if len(core) == 2 and core != subsets[0]:
        subsets.append(core)
    folds = list(StratifiedKFold(5, shuffle=True, random_state=SEED).split(X, event))
    scores = []
    for subset in subsets:
        for penalty in PENALTIES:
            losses = []
            for train, validation in folds:
                a, b = X[train][:, subset], X[validation][:, subset]
                mean, sd = a.mean(0), a.std(0) + 1e-12
                a, b = (a - mean) / sd, (b - mean) / sd
                beta = cox_fit(a, time[train], event[train], penalty)
                times, hazard = breslow(a, time[train], event[train], beta)
                # Restrict each fold's scoring grid to its censoring support.
                censor = kaplan_meier(time[train], 1 - event[train])
                from ml_training.survival import step
                upper = min(180., float(np.quantile(time[train], .85)))
                if upper <= 30 or step(*censor, upper) <= .05:
                    raise ValueError("INSUFFICIENT_FOLD_CENSORING_SUPPORT")
                grid = np.linspace(30., upper, 20)
                metric = evaluate(time[validation], event[validation], b @ beta,
                                  {"times": times, "cumhaz": hazard}, [upper], censor,
                                  kaplan_meier(time[train], event[train]), grid)
                losses.append(metric["integrated_brier_model"])
            scores.append({"columns": list(subset), "penalty": penalty, "cv_integrated_brier": float(np.mean(losses))})
    if not all(np.isfinite(r["cv_integrated_brier"]) for r in scores):
        raise ValueError("NONFINITE_CANDIDATE_SCORE")
    selected = min(scores, key=lambda r: (r["cv_integrated_brier"], len(r["columns"]), -r["penalty"]))
    columns = selected["columns"]
    development = X[:, columns]
    mean, sd = development.mean(0), development.std(0) + 1e-12
    scaled = (development - mean) / sd
    beta = cox_fit(scaled, time, event, selected["penalty"])
    times, hazard = breslow(scaled, time, event, beta)
    return {"feature_indices": columns, "feature_names": [feature_names[i] for i in columns],
            "mean": mean, "sd": sd, "beta": beta, "baseline_times": times, "baseline_hazard": hazard}, {
                "selection_metric": "DEVELOPMENT_FOLD_INTEGRATED_BRIER", "folds": 5,
                "fold_local_scaling": True, "test_used_for_selection": False, "selected": selected, "candidates": scores}


def beat_features(windows, rr):
    windows, rr = np.asarray(windows, dtype=np.float32), np.asarray(rr, dtype=np.float32)
    if windows.ndim != 2 or windows.shape[1] != 256 or rr.shape != (len(windows), 3):
        raise ValueError("BEAT_FEATURE_SHAPES_INVALID")
    if not np.isfinite(windows).all() or not np.isfinite(rr).all():
        raise ValueError("BEAT_FEATURES_NONFINITE")
    # Input windows are already normalized by the source-cohort preparation.
    morphology = windows.reshape(len(windows), 64, 4).mean(2)
    return np.column_stack([morphology, rr]).astype(np.float32)


def fit_beats_development(train_features, train_labels, validation_features, validation_labels):
    from sklearn.ensemble import HistGradientBoostingClassifier
    from sklearn.metrics import f1_score, recall_score
    from threadpoolctl import threadpool_limits
    y, vy = np.asarray(train_labels), np.asarray(validation_labels)
    if set(y) != {0, 1, 2, 3} or set(vy) != {0, 1, 2, 3}:
        raise ValueError("ALL_FOUR_CLASSES_REQUIRED_IN_DEVELOPMENT_AND_VALIDATION")
    counts = np.bincount(y, minlength=4)
    weights = len(y) / (4 * counts[y])
    selected, best, comparisons = None, None, []
    with threadpool_limits(limits=2):
        for leaves in (7, 15, 31):
            model = HistGradientBoostingClassifier(max_iter=80, max_leaf_nodes=leaves,
                learning_rate=.05, l2_regularization=1., early_stopping=False, random_state=SEED)
            model.fit(train_features, y, sample_weight=weights)
            guess = model.predict(validation_features)
            f1 = float(f1_score(vy, guess, average="macro", zero_division=0))
            recall = recall_score(vy, guess, labels=[0, 1, 2, 3], average=None, zero_division=0)
            comparisons.append({"max_leaf_nodes": leaves, "validation_macro_f1": f1, "validation_class_recall": recall.tolist()})
            key = (float(recall.min()), f1, -leaves)
            if best is None or key > best:
                selected, best = model, key
    return selected, {"selection_metric": "MINIMUM_CLASS_RECALL_THEN_MACRO_F1", "test_used_for_selection": False,
                      "cpu_threads": 2, "comparisons": comparisons}
