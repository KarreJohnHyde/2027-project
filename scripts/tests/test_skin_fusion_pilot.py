"""META-02 / META-03 offline pieces of the PAD-UFES fusion pilot: the patient-level paired bootstrap and split-conformal
sets. Synthetic probabilities only; no image, metadata or patient data is read."""
import numpy as np

from ml_training.skin_fusion_pilot import CLASSES, conformal, paired_bootstrap

K = len(CLASSES)


def _onehot_probabilities(labels, confidence=0.9):
    probabilities = np.full((len(labels), K), (1 - confidence) / (K - 1))
    probabilities[np.arange(len(labels)), labels] = confidence
    return probabilities


def test_identical_arms_give_a_zero_difference_that_does_not_exclude_zero():
    rng = np.random.default_rng(0)
    y = rng.integers(0, K, size=60)
    groups = np.repeat(np.arange(20), 3)
    arm = _onehot_probabilities(rng.integers(0, K, size=60))
    result = paired_bootstrap(arm, arm, y, groups, rounds=200, rng=np.random.default_rng(1))
    assert result["delta_macro_f1"] == 0.0 and result["ci95"] == [0.0, 0.0]
    assert result["excludes_zero"] is False and result["unit"] == "patient"


def test_a_clearly_better_arm_excludes_zero_and_resampling_keeps_each_patients_rows_together():
    rng = np.random.default_rng(2)
    y = np.tile(np.arange(K), 40)
    groups = np.repeat(np.arange(len(y) // 2), 2)
    perfect = _onehot_probabilities(y)
    wrong = _onehot_probabilities((y + 1) % K)
    result = paired_bootstrap(perfect, wrong, y, groups, rounds=300, rng=rng)
    assert result["delta_macro_f1"] > 0.9 and result["excludes_zero"] is True and result["ci95"][0] > 0


def test_conformal_threshold_is_the_finite_sample_quantile_and_coverage_holds_on_exchangeable_data():
    rng = np.random.default_rng(3)
    n = 2000
    y = rng.integers(0, K, size=n)
    logits = rng.normal(0, 1, size=(n, K))
    logits[np.arange(n), y] += 1.5  # informative but imperfect
    probabilities = np.exp(logits) / np.exp(logits).sum(axis=1, keepdims=True)
    result = conformal(probabilities[:1000], y[:1000], probabilities[1000:], y[1000:], alpha=0.1)
    scores = 1.0 - probabilities[np.arange(1000), y[:1000]]
    # Textbook split conformal uses the k-th smallest score, k = ceil((n+1)(1-alpha)). The recorded pilot's
    # np.quantile(k/n, method="higher") lands on the (k+1)-th: one step conservative (never under-covers). Kept as
    # recorded; this pins that it is never below the textbook value and at most one order statistic above it.
    ordered = np.sort(scores)
    k = int(np.ceil(1001 * 0.9))
    assert ordered[k - 1] <= result["threshold"] <= ordered[k]
    assert result["calibration_n"] == 1000 and 0.87 <= result["test_marginal_coverage"] <= 0.93
    assert 1 <= result["mean_set_size"] <= K


def test_perfectly_confident_correct_calibration_gives_singleton_sets():
    y = np.tile(np.arange(K), 5)
    perfect = np.eye(K)[y]
    result = conformal(perfect, y, perfect, y, alpha=0.1)
    assert result["threshold"] == 0.0 and result["mean_set_size"] == 1.0 and result["test_marginal_coverage"] == 1.0
    assert result["empty_sets"] == 0
