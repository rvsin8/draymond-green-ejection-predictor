import json

import numpy as np
import polars as pl
import pytest

from ejection_lab import backtest, config, export, metrics
from ejection_lab.evaluate import verdict
from ejection_lab.features import build_pregame, eligible
from ejection_lab.models import (
    Imbalance,
    LogitPlayer,
    Platt,
    PlayerEB,
    PlayerRate,
    build_model,
    logit,
    sigmoid,
)


@pytest.fixture(scope="module")
def rows(league):
    return build_pregame(league)


@pytest.fixture(scope="module")
def split(rows):
    return eligible(rows, range(1997, 2002)), eligible(rows, [2002])


@pytest.mark.parametrize("kind", ["balanced", "downsample"])
def test_imbalance_correction_restores_the_base_rate(kind):
    """Resampling must not leave inflated probabilities behind."""
    rng = np.random.default_rng(0)
    y = (rng.random(200_000) < 0.02).astype(int)
    kept, weight, offset = Imbalance(kind, keep=0.1).apply(y, seed=1)
    distorted = np.average(y[kept], weights=weight)
    assert distorted > 0.1
    assert sigmoid(logit(np.array([distorted]))[0] - offset) == pytest.approx(y.mean(), rel=0.03)


def test_downsampling_keeps_every_positive():
    y = np.r_[np.ones(30, int), np.zeros(970, int)]
    kept, _, _ = Imbalance("downsample", keep=0.1).apply(y, seed=0)
    assert y[kept].sum() == 30


def test_shrinkage_lies_between_player_and_league(split):
    train, test = split
    model = PlayerEB("technical").fit(train)
    eb = model.predict(test)
    raw = PlayerRate("technical").fit(train).predict(test)
    mu = test["mu_tech"].to_numpy()
    assert np.all(eb >= np.minimum(raw, mu) - 1e-12)
    assert np.all(eb <= np.maximum(raw, mu) + 1e-12)


@pytest.mark.parametrize("name", ["logit", "logit_context", "logit_player", "lightgbm"])
def test_models_give_reasonable_probabilities(split, name):
    train, test = split
    tuned = {"lightgbm": {"params": {"min_data_in_leaf": 50}, "rounds": 30}}
    p = build_model(name, "technical", tuned).fit(train).predict(test)
    assert p.shape == (test.height,) and np.all((p > 0) & (p < 1))
    assert p.mean() == pytest.approx(test["y_technical"].mean(), abs=0.05)


def test_training_is_deterministic(split):
    train, test = split
    tuned = {"lightgbm": {"params": {"min_data_in_leaf": 50}, "rounds": 30}}
    a, b = (build_model("lightgbm", "technical", tuned).fit(train).predict(test) for _ in range(2))
    assert np.array_equal(a, b)


def test_platt_recovers_a_known_distortion():
    rng = np.random.default_rng(0)
    truth = rng.beta(1, 10, 100_000)
    y = (rng.random(truth.size) < truth).astype(int)
    distorted = sigmoid(0.5 * logit(truth) + 1)
    fixed = Platt().fit(y, distorted).predict(distorted)
    assert np.abs(fixed - truth).mean() < 0.01


def test_calibrator_converges_on_rare_events():
    """Regression: the default tolerance stopped early at a 0.3% base rate."""
    rng = np.random.default_rng(0)
    truth = rng.beta(0.5, 150, 200_000)
    y = (rng.random(truth.size) < truth).astype(int)
    distorted = sigmoid(0.7 * logit(truth) + 0.5)
    assert Platt().fit(y, distorted).predict(distorted).mean() == pytest.approx(y.mean(), rel=1e-4)


def test_player_effects_are_learned_for_rare_events():
    """Regression: every per-player effect used to stay at ~0."""
    rng = np.random.default_rng(0)
    n_players, games = 500, 400
    pid = np.repeat(np.arange(1, n_players + 1), games)
    p = np.where(pid <= 10, 0.03, 0.002)
    train = pl.DataFrame({"person_id": pid, "x": rng.normal(size=pid.size),
                          "y_ejection": (rng.random(pid.size) < p).astype(int)})  # fmt: skip
    one_each = train.unique("person_id").sort("person_id").with_columns(x=pl.lit(0.0))
    fitted = LogitPlayer("ejection", ["x"], C=1.0).fit(train).predict(one_each)
    assert fitted[:10].mean() > 5 * fitted[10:].mean()


def test_calibrators_only_see_earlier_seasons(monkeypatch):
    """Changing a season's labels must not change its own calibrated scores."""
    monkeypatch.setattr(backtest, "models_for", lambda target: ("m",))
    rng = np.random.default_rng(0)
    n = 4000
    base = pl.DataFrame(
        {
            "season": np.repeat([2000, 2001, 2002], n),
            "label_status": ["recorded"] * (3 * n),
            "y_ejection": (rng.random(3 * n) < 0.1).astype(int),
            "raw_m": rng.beta(1, 9, 3 * n),
        }
    )
    last = pl.col("season") == 2002
    flipped = base.with_columns(
        y_ejection=pl.when(last).then(1 - pl.col("y_ejection")).otherwise("y_ejection")
    )
    a = backtest.calibrate_rolling(base, "ejection").filter(last)["cal_m"]
    b = backtest.calibrate_rolling(flipped, "ejection").filter(last)["cal_m"]
    assert a.equals(b)
    first = backtest.calibrate_rolling(base, "ejection").filter(pl.col("season") == 2000)
    assert first["cal_m"].equals(first["raw_m"].alias("cal_m"))


@pytest.mark.parametrize("name", ["logit", "lightgbm"])
def test_exported_model_matches_training_model(split, name, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "ARTIFACT_DIR", tmp_path)
    train, test = split
    tuned = {"lightgbm": {"params": {"min_data_in_leaf": 50}, "rounds": 20}}
    model = build_model(name, "technical", tuned).fit(train)
    platt = Platt(slope=0.9, intercept=-0.1)
    export.export_model(model, "technical", platt, {})
    served = export.ServedModel.load("technical")
    p, contrib = served.explain(test)
    assert np.allclose(p, platt.predict(model.predict(test)), atol=1e-6)
    assert contrib.shape == (test.height, len(served.features))
    json.loads((tmp_path / "models" / "technical.json").read_text())


# --- metrics -----------------------------------------------------------------
def test_average_precision_matches_sklearn_with_ties_and_weights():
    from sklearn.metrics import average_precision_score

    rng = np.random.default_rng(2)
    y = (rng.random(3000) < 0.05).astype(int)
    p = np.round(rng.random(3000), 2)
    w = rng.integers(0, 4, 3000)
    ranked = metrics.RankedScores(y, p)
    assert ranked.average_precision() == pytest.approx(average_precision_score(y, p))
    assert ranked.average_precision(w) == pytest.approx(
        average_precision_score(y, p, sample_weight=w)
    )


def test_bootstrap_is_paired_and_detects_a_better_model():
    rng = np.random.default_rng(3)
    truth = rng.beta(1, 20, 20_000)
    y = (rng.random(truth.size) < truth).astype(int)
    games = np.arange(truth.size) // 20
    preds = {"truth": truth, "flat": np.full(truth.size, truth.mean()), "copy": truth.copy()}
    boot = metrics.bootstrap(y, preds, games, reference="truth", reps=100)
    assert boot["flat"]["log_loss"]["diff_vs_reference_ci95"][0] > 0
    assert boot["copy"]["log_loss"]["diff_vs_reference_ci95"] == [0, 0]


def test_splits_are_chronological_and_disjoint():
    assert max(config.BURN_IN_SEASONS) < min(config.TRAIN_SEASONS)
    assert max(config.TRAIN_SEASONS) < min(config.VALID_SEASONS)
    assert max(config.VALID_SEASONS) < min(config.TEST_SEASONS)


def test_verdict_reports_worse_as_worse():
    def model(ll, brier, ap):
        cis = {"log_loss": ll, "brier": brier, "pr_auc": ap}
        return {"m": {"intervals": {k: {"diff_vs_reference_ci95": v} for k, v in cis.items()}}}

    result = verdict(model([-2, -1], [-1, 1], [-2, -1]), "m", "ref")
    assert result["outcome"] == {"log_loss": "better", "brier": "unclear", "pr_auc": "worse"}
