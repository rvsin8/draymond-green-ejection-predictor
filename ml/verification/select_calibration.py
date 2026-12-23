"""Would recalibrating the ejection models have helped before the test seasons?

    python verification/select_calibration.py

Totals of rare events drift, so a model fitted on older seasons can be right
about who is risky and wrong about how many ejections to expect. Every method
here uses only recorded outcomes dated before the predictions it adjusts.
The candidates and the rule were fixed first, in `CALIBRATION_PROTOCOL.md`. Test
seasons are never loaded. Writes `reports/verification/calibration.json`.
"""

from __future__ import annotations

import json
import multiprocessing
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import polars as pl
from threadpoolctl import threadpool_limits

from ejection_lab import config, metrics
from ejection_lab.models import Platt, logit, sigmoid

SELECTION_SEASONS = tuple(range(2003, config.TEST_SEASONS[0]))
MIN_EVENTS = 50
CANDIDATES = (
    "raw", "platt_3", "platt_5", "platt_10", "shift_1", "shift_2", "shift_3", "shift_5",
    "daily_80", "daily_160", "daily_320", "daily_640",
)  # fmt: skip


def _shift(observed: float, expected: float) -> float:
    """Log-odds shift that matches totals; for rare events odds and rates agree."""
    return float(np.log(observed / expected))


def seasonal(season, y, raw, usable, method: str) -> dict[int, tuple[float, float]]:
    """(slope, intercept) for each season, and for the one after the last."""
    kind, window = method.split("_")
    out = {}
    for s in [*np.unique(season), season.max() + 1]:
        past = usable & (season < s) & (season >= s - int(window))
        out[int(s)] = (1.0, 0.0)
        if y[past].sum() < MIN_EVENTS:
            continue
        if kind == "platt":
            fit = Platt().fit(y[past], raw[past])
            out[int(s)] = (fit.slope, fit.intercept)
        else:
            out[int(s)] = (1.0, _shift(y[past].sum(), raw[past].sum()))
    return out


def daily(date, y, raw, usable, half_life: float) -> tuple[np.ndarray, np.ndarray, float]:
    """(dates, shift in force on each, shift after the last): earlier dates only."""
    days, at = np.unique(date, return_inverse=True)
    observed = np.bincount(at, weights=y * usable, minlength=len(days))
    expected = np.bincount(at, weights=raw * usable, minlength=len(days))
    keep = 0.5 ** (1 / half_life)
    shifts = np.zeros(len(days) + 1)
    events = o = e = 0.0
    for i in range(len(days)):  # shifts[i] is set before day i is counted
        o, e, events = keep * o + observed[i], keep * e + expected[i], events + observed[i]
        shifts[i + 1] = _shift(o, e) if events >= MIN_EVENTS else 0.0
    return days, shifts[:-1], float(shifts[-1])


def apply(preds: pl.DataFrame, target: str, model: str, method: str):
    """(calibrated predictions, (slope, intercept) for the next unseen game)."""
    raw = preds[f"raw_{model}"].to_numpy()
    if method == "raw":
        return raw.copy(), (1.0, 0.0)
    y = preds[f"y_{target}"].to_numpy().astype(np.float64)
    usable = (preds["label_status"] == "recorded").to_numpy()
    if method.startswith("daily_"):
        date = preds["date"].to_numpy()
        days, shifts, after = daily(date, y, raw, usable, float(method.split("_")[1]))
        return sigmoid(logit(raw) + shifts[np.searchsorted(days, date)]), (1.0, after)
    season = preds["season"].to_numpy()
    fits = seasonal(season, y, raw, usable, method)
    slope, intercept = np.array([fits[int(s)] for s in np.unique(season)]).T
    at = np.searchsorted(np.unique(season), season)
    return sigmoid(slope[at] * logit(raw) + intercept[at]), fits[int(season.max()) + 1]


def score(preds: pl.DataFrame, target: str, method: str, model: str = "lightgbm") -> dict:
    """One candidate on the selection seasons. Later rows are dropped before any fitting."""
    preds = preds.filter(pl.col("season") <= max(SELECTION_SEASONS))
    scored = (
        preds["season"].is_in(SELECTION_SEASONS) & (preds["label_status"] == "recorded")
    ).to_numpy()
    y, raw, games, season = (
        preds[c].to_numpy()[scored] for c in (f"y_{target}", f"raw_{model}", "game_id", "season")
    )
    p = apply(preds, target, model, method)[0][scored]
    extra = np.where(y == 1, np.log(raw / p), np.log1p(-raw) - np.log1p(-p))  # log loss minus raw's
    diff = np.bincount(np.unique(games, return_inverse=True)[1], weights=extra)
    half = 1.96 * diff.std(ddof=1) * np.sqrt(len(diff))
    totals = {s: (p[season == s].sum(), y[season == s].sum()) for s in SELECTION_SEASONS}
    blocks = {
        f"{s}-{s + 4}": np.sum([totals[t] for t in range(s, s + 5)], axis=0)
        for s in SELECTION_SEASONS[:-4]
    }
    return {
        "method": method,
        "log_loss": metrics.log_loss(y, p),
        "log_loss_minus_raw": float(diff.sum() / len(y)),
        "log_loss_minus_raw_ci95": [float((diff.sum() + k * half) / len(y)) for k in (-1, 1)],
        **metrics.expected_vs_observed(y, p, games),
        # Not part of the rule; added after the first run to explain its result.
        "mean_season_error": float(
            np.expm1(np.mean([abs(np.log(e / o)) for e, o in totals.values()]))
        ),
        "ratio_by_five_seasons": {k: float(e / o) for k, (e, o) in blocks.items()},
    }  # fmt: skip


def choose(rows: list[dict]) -> str | None:
    passed = [r for r in rows if r["verdict"] == "consistent"]
    return min(passed, key=lambda r: r["log_loss"])["method"] if passed else None


def _run(job: tuple[str, str]) -> dict:
    target, method = job
    keep = ["game_id", "season", "date", "label_status", f"y_{target}", "raw_lightgbm"]
    preds = pl.scan_parquet(config.DATA_DIR / f"predictions/{target}.parquet")
    last = max(SELECTION_SEASONS)
    with threadpool_limits(1):
        return score(preds.filter(pl.col("season") <= last).select(keep).collect(), target, method)


if __name__ == "__main__":
    targets = (config.INGAME_TARGET, "ejection")
    jobs = [(t, m) for t in targets for m in CANDIDATES]
    with ProcessPoolExecutor(4, mp_context=multiprocessing.get_context("spawn")) as pool:
        rows = dict(zip(jobs, pool.map(_run, jobs), strict=True))
    report = {}
    for t in targets:
        found = [rows[t, m] for m in CANDIDATES]
        report[t] = {
            "seasons": [SELECTION_SEASONS[0], SELECTION_SEASONS[-1]],
            "chosen": choose(found),
            "candidates": found,
        }
        print(f"{t}: chosen {report[t]['chosen']}")
        for r in found:
            lo, hi = r["log_loss_minus_raw_ci95"]
            recent = [round(v, 2) for v in list(r["ratio_by_five_seasons"].values())[-5:]]
            print(
                f"  {r['method']:9} log loss {r['log_loss']:.6f} ({lo:+.1e} to {hi:+.1e} vs raw)",
                f"ratio {r['ratio']:.3f}, last five blocks {recent}",
                f"season error {r['mean_season_error']:.0%}",
            )
    path = config.REPORT_DIR / "verification/calibration.json"
    path.write_text(json.dumps(report, indent=1) + "\n")
