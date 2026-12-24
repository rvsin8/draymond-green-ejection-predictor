"""The calibration selection must not see the future or the test seasons."""

import importlib.util
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import polars as pl
import pytest
from threadpoolctl import threadpool_limits

from ejection_lab import calibration

path = Path(__file__).resolve().parents[1] / "verification/select_calibration.py"
spec = importlib.util.spec_from_file_location("select_calibration", path)
cal = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cal)

DAYS, PER_DAY = 30, 50


@pytest.fixture(autouse=True)
def one_thread():
    with threadpool_limits(1):  # tiny fits spend their time on thread hand-offs otherwise
        yield


@pytest.fixture(scope="module")
def preds():
    """2000 to 2023, true rate 4%, model says 2%."""
    rng = np.random.default_rng(0)
    seasons = np.repeat(np.arange(2000, 2024), DAYS * PER_DAY)
    day = np.tile(np.repeat(np.arange(DAYS), PER_DAY), 24)
    return pl.DataFrame(
        {
            "game_id": np.arange(len(seasons)),
            "season": seasons,
            "date": [
                date(int(s), 11, 1) + timedelta(int(d)) for s, d in zip(seasons, day, strict=True)
            ],
            "label_status": "recorded",
            "y_ejection": (rng.random(len(seasons)) < 0.04).astype(int),
            "raw_lightgbm": np.clip(rng.normal(0.02, 0.004, len(seasons)), 0.004, 0.1),
        }
    )


@pytest.mark.parametrize("method", cal.CANDIDATES)
def test_adjustments_ignore_their_own_date_and_later(preds, method):
    cutoff = date(2010, 11, 20)
    changed = preds.with_columns(
        y_ejection=pl.when(pl.col("date") >= cutoff)
        .then(1 - pl.col("y_ejection"))
        .otherwise("y_ejection")
    )
    seen = (preds["date"] <= cutoff).to_numpy()
    before, after = (cal.apply(d, "ejection", "lightgbm", method)[0] for d in (preds, changed))
    np.testing.assert_array_equal(before[seen], after[seen])
    if method != "raw":
        assert np.abs(before[~seen] - after[~seen]).max() > 0.001


def test_selection_corrects_a_known_bias_and_ignores_test_seasons(preds):
    rows = [cal.score(preds, "ejection", m) for m in cal.CANDIDATES]
    assert rows[0]["verdict"] == "too low"
    assert cal.choose(rows) not in (None, "raw")
    assert all(0.9 < r["ratio"] < 1.1 for r in rows[1:])
    garbage = preds.with_columns(
        y_ejection=pl.when(pl.col("season") > 2020).then(1).otherwise("y_ejection")
    )
    assert [cal.score(garbage, "ejection", m) for m in cal.CANDIDATES] == rows


def test_nothing_is_chosen_when_every_candidate_misses():
    assert cal.choose([{"method": "raw", "verdict": "too low", "log_loss": 0.1}]) is None


def test_daily_update_is_added_only_for_ejection_targets(preds):
    out = calibration.add_daily(preds, "ejection")
    expected, _ = calibration.apply_daily(preds, "ejection", "lightgbm", 80)
    np.testing.assert_array_equal(out["day_lightgbm"].to_numpy(), expected)
    late = out.filter(pl.col("season") >= 2005)
    assert late["raw_lightgbm"].sum() / late["y_ejection"].sum() < 0.6
    assert 0.95 < late["day_lightgbm"].sum() / late["y_ejection"].sum() < 1.05
    assert calibration.add_daily(preds, "technical").columns == preds.columns


def test_daily_update_ignores_unverified_labels(preds):
    hidden = preds.with_columns(
        label_status=pl.when(pl.col("game_id") % 7 == 0)
        .then(pl.lit("unverified"))
        .otherwise("label_status")
    )
    flipped = hidden.with_columns(
        y_ejection=pl.when(pl.col("label_status") == "unverified").then(1).otherwise("y_ejection")
    )
    a, b = (calibration.apply_daily(d, "ejection", "lightgbm", 80) for d in (hidden, flipped))
    np.testing.assert_array_equal(a[0], b[0])
    assert a[1] == b[1]
