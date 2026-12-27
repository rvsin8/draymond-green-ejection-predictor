"""Daily level update for the ejection models.

Ejection totals drift by a quarter from season to season, so a model fitted on
older seasons can rank players well and still expect too many or too few. After
each game date, predictions for later dates are shifted by one common log-odds
amount that matches recent totals. Why this one, and what is known about it:
`verification/CALIBRATION_PROTOCOL.md`.
"""

from __future__ import annotations

import numpy as np
import polars as pl

from . import config
from .models import logit, sigmoid

MIN_EVENTS = 50


def shift(observed: float, expected: float) -> float:
    """Log-odds shift that matches totals; for rare events odds and rates agree."""
    return float(np.log(observed / expected))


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
        shifts[i + 1] = shift(o, e) if events >= MIN_EVENTS else 0.0
    return days, shifts[:-1], float(shifts[-1])


def apply_daily(
    preds: pl.DataFrame, target: str, model: str, half_life: float
) -> tuple[np.ndarray, float]:
    """(updated predictions, shift in force after the last game in the data)."""
    raw, date = preds[f"raw_{model}"].to_numpy(), preds["date"].to_numpy()
    y = preds[f"y_{target}"].to_numpy().astype(np.float64)
    usable = (preds["label_status"] == "recorded").to_numpy()
    days, shifts, after = daily(date, y, raw, usable, half_life)
    return sigmoid(logit(raw) + shifts[np.searchsorted(days, date)]), after


def add_daily(preds: pl.DataFrame, target: str) -> pl.DataFrame:
    """Add day_<model> next to raw_<model> for targets that use the update."""
    half_life = config.DAILY_UPDATE_HALF_LIFE.get(target)
    if half_life is None:
        return preds
    models = [c.removeprefix("raw_") for c in preds.columns if c.startswith("raw_")]
    return preds.with_columns(
        pl.Series(f"day_{m}", apply_daily(preds, target, m, half_life)[0]) for m in models
    )
