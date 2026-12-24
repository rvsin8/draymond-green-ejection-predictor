"""Rolling-origin backtest and the frozen-split check.

For every season Y from BACKTEST_FIRST_SEASON on, each model is refitted on
completed seasons before Y and scores all of Y. Calibrators for Y are fitted
on that model's own out-of-sample predictions from the preceding folds.
"""

from __future__ import annotations

import multiprocessing as mp
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import polars as pl
from threadpoolctl import threadpool_limits

from . import config
from .features import eligible
from .models import INGAME_MODELS, PREGAME_MODELS, Platt, build_model
from .tune import load_tuned

KEYS = ["game_id", "person_id", "season", "date", "label_status"]
FOLDS = tuple(range(config.BACKTEST_FIRST_SEASON, config.LAST_SEASON + 1))


def models_for(target: str) -> tuple[str, ...]:
    return INGAME_MODELS if target == config.INGAME_TARGET else PREGAME_MODELS


def _keys(target: str) -> list[str]:
    extra = ["minute"] if target == config.INGAME_TARGET else []
    return KEYS + extra + [f"y_{target}"]


def fit_predict(
    train: pl.DataFrame, test: pl.DataFrame, target: str, tuned: dict, threads: int
) -> pl.DataFrame:
    out = test.select(_keys(target))
    for name in models_for(target):
        p = build_model(name, target, tuned, threads).fit(train).predict(test)
        out = out.with_columns(pl.Series(f"raw_{name}", p, dtype=pl.Float64))
    return out


def _fold(args: tuple[str, str, int, dict, int]) -> pl.DataFrame:
    path, target, season, tuned, threads = args
    rows = pl.scan_parquet(path)
    first = config.TRAIN_SEASONS[0]
    train = rows.filter(pl.col("season").is_between(first, season - 1)).collect()
    test = rows.filter(pl.col("season") == season).collect()
    with threadpool_limits(threads):  # BLAS would otherwise use every core in every worker
        return fit_predict(eligible(train, range(first, season)), test, target, tuned, threads)


def rolling(path: Path, target: str, workers: int = 4) -> pl.DataFrame:
    tuned = load_tuned(target)
    threads = max(1, (mp.cpu_count() or 1) // workers)
    # Largest folds first so the pool stays busy to the end.
    jobs = [(str(path), target, s, tuned, threads) for s in sorted(FOLDS, reverse=True)]
    # spawn: polars and lightgbm thread pools do not survive fork.
    with ProcessPoolExecutor(workers, mp_context=mp.get_context("spawn")) as pool:
        parts = list(pool.map(_fold, jobs))
    return calibrate_rolling(pl.concat(parts).sort(_keys(target)[:-1]), target)


def calibrate_rolling(preds: pl.DataFrame, target: str) -> pl.DataFrame:
    """Add cal_<model>, fitted for season Y on folds Y-3..Y-1 only."""
    season = preds["season"].to_numpy()
    usable = (preds["label_status"] == "recorded").to_numpy()
    y = preds[f"y_{target}"].to_numpy()
    for name in models_for(target):
        raw = preds[f"raw_{name}"].to_numpy()
        cal = raw.copy()
        for s in np.unique(season):
            past = usable & (season < s) & (season >= s - config.CALIBRATION_WINDOW)
            if y[past].sum() >= 50:
                cal[season == s] = Platt().fit(y[past], raw[past]).predict(raw[season == s])
        preds = preds.with_columns(pl.Series(f"cal_{name}", cal))
    return preds


def frozen(path: Path, target: str) -> pl.DataFrame:
    """One fit on the training seasons, calibrated on validation, then test."""
    rows = pl.read_parquet(path)
    later = config.VALID_SEASONS + config.TEST_SEASONS
    preds = fit_predict(
        eligible(rows, config.TRAIN_SEASONS),
        rows.filter(pl.col("season").is_in(later)),
        target, load_tuned(target), threads=config.THREADS,
    )  # fmt: skip
    valid = (
        preds["season"].is_in(config.VALID_SEASONS) & (preds["label_status"] == "recorded")
    ).to_numpy()
    y = preds[f"y_{target}"].to_numpy()
    for name in models_for(target):
        raw = preds[f"raw_{name}"].to_numpy()
        cal = Platt().fit(y[valid], raw[valid]).predict(raw)
        preds = preds.with_columns(pl.Series(f"cal_{name}", cal))
    return preds.filter(pl.col("season").is_in(config.TEST_SEASONS))
