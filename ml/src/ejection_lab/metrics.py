"""Proper scoring rules, rare-event metrics and game-clustered intervals."""

from __future__ import annotations

import numpy as np

EPS = 1e-6


def clip(p: np.ndarray) -> np.ndarray:
    return np.clip(np.asarray(p, dtype=np.float64), EPS, 1 - EPS)


def log_loss(y, p, w=None) -> float:
    p = clip(p)
    return float(np.average(-(y * np.log(p) + (1 - y) * np.log1p(-p)), weights=w))


def brier(y, p, w=None) -> float:
    return float(np.average((np.asarray(p, dtype=np.float64) - y) ** 2, weights=w))


class RankedScores:
    """Average precision with fast reweighting (needed for the bootstrap)."""

    def __init__(self, y: np.ndarray, p: np.ndarray):
        self.order = np.argsort(-p, kind="stable")
        ranked = p[self.order]
        # Tied scores must be handled as one threshold.
        self.ends = np.flatnonzero(np.r_[ranked[1:] != ranked[:-1], True])
        self.y = y[self.order].astype(np.float64)

    def average_precision(self, w: np.ndarray | None = None) -> float:
        w = np.ones_like(self.y) if w is None else w[self.order].astype(np.float64)
        tp = np.cumsum(self.y * w)[self.ends]
        n = np.cumsum(w)[self.ends]
        if tp[-1] == 0:
            return float("nan")
        gain = np.diff(np.r_[0.0, tp])
        return float(np.sum(gain * tp / np.maximum(n, 1e-12)) / tp[-1])


def average_precision(y, p) -> float:
    return RankedScores(np.asarray(y), np.asarray(p)).average_precision()


def roc_auc(y, p) -> float:
    from scipy.stats import rankdata

    y = np.asarray(y).astype(bool)
    pos, neg = y.sum(), (~y).sum()
    if pos == 0 or neg == 0:
        return float("nan")
    return float((rankdata(p)[y].sum() - pos * (pos + 1) / 2) / (pos * neg))


def at_threshold(y, p, threshold: float) -> dict:
    flagged = p >= threshold
    tp = int((flagged & (y == 1)).sum())
    n_flag, n_pos = int(flagged.sum()), int((y == 1).sum())
    return {
        "threshold": float(threshold),
        "flagged": n_flag,
        "true_positives": tp,
        "precision": tp / n_flag if n_flag else None,
        "recall": tp / n_pos if n_pos else None,
    }


def best_f1_threshold(y, p) -> float:
    order = np.argsort(-p, kind="stable")
    ranked = p[order]
    tp = np.cumsum(y[order])
    k = np.arange(1, len(y) + 1)
    f1 = 2 * tp / (k + tp[-1])
    f1[np.r_[ranked[1:] == ranked[:-1], False]] = -1  # only cut between distinct scores
    return float(ranked[int(np.argmax(f1))])


def reliability(y, p, bins: int = 10) -> list[dict]:
    """Equal-count bins. Fixed-width bins would put ~everything in the first."""
    order = np.argsort(p, kind="stable")
    out = []
    for idx in np.array_split(order, bins):
        k, n = float(y[idx].sum()), len(idx)
        lo, hi = wilson(k, n)
        out.append(
            {"n": n, "predicted": float(p[idx].mean()), "observed": k / n, "lo": lo, "hi": hi}
        )
    return out


def wilson(k: float, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 1.0
    rate = k / n
    centre = (rate + z * z / (2 * n)) / (1 + z * z / n)
    half = z * np.sqrt(rate * (1 - rate) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return float(max(0.0, centre - half)), float(min(1.0, centre + half))


def expected_calibration_error(y, p, bins: int = 10) -> float:
    table = reliability(y, p, bins)
    return float(sum(b["n"] * abs(b["predicted"] - b["observed"]) for b in table) / len(y))


def expected_vs_observed(y, p, games) -> dict:
    """Ratio of predicted to actual events, with a game-clustered interval.

    Deciles and Brier barely move when rare risks are all 15% too low; this does.
    """
    _, cluster = np.unique(games, return_inverse=True)
    observed = np.bincount(cluster, weights=y)
    expected = np.bincount(cluster, weights=p)
    ratio = expected.sum() / observed.sum()
    n = len(observed)
    se = np.sqrt(((expected - ratio * observed) ** 2).sum() * n / (n - 1)) / observed.sum()
    lo, hi = float(ratio - 1.96 * se), float(ratio + 1.96 * se)
    return {
        "expected": float(expected.sum()), "observed": int(observed.sum()),
        "ratio": float(ratio), "ratio_ci95": [lo, hi],
        "verdict": "too low" if hi < 1 else "too high" if lo > 1 else "consistent",
    }  # fmt: skip


def point_metrics(y, p) -> dict:
    y, p = np.asarray(y), np.asarray(p, dtype=np.float64)
    return {
        "n": len(y),
        "positives": int(y.sum()),
        "base_rate": float(y.mean()),
        "mean_prediction": float(p.mean()),
        "log_loss": log_loss(y, p),
        "brier": brier(y, p),
        "pr_auc": average_precision(y, p),
        "roc_auc": roc_auc(y, p),
        "ece": expected_calibration_error(y, p),
    }


def bootstrap(
    y: np.ndarray,
    preds: dict[str, np.ndarray],
    games: np.ndarray,
    reference: str,
    reps: int = 500,
    seed: int = 0,
) -> dict:
    """95% intervals from resampling whole games, paired across models.

    Players in one game share referees and incidents (a scuffle ejects several
    at once), so resampling rows would understate the uncertainty.
    """
    rng = np.random.default_rng(seed)
    _, cluster = np.unique(games, return_inverse=True)
    n_games = cluster.max() + 1
    ranked = {m: RankedScores(y, p) for m, p in preds.items()}
    loss = {m: -(y * np.log(clip(p)) + (1 - y) * np.log1p(-clip(p))) for m, p in preds.items()}
    sq = {m: (np.asarray(p, dtype=np.float64) - y) ** 2 for m, p in preds.items()}
    # Collapse additive losses to per-game sums so each replicate is cheap.
    per_game = {
        (m, k): np.bincount(cluster, weights=v[m], minlength=n_games)
        for k, v in (("log_loss", loss), ("brier", sq))
        for m in preds
    }
    size = np.bincount(cluster, minlength=n_games).astype(float)
    draws = {(m, k): np.empty(reps) for m in preds for k in ("log_loss", "brier", "pr_auc")}
    for r in range(reps):
        w = np.bincount(rng.integers(0, n_games, n_games), minlength=n_games)
        total = float(w @ size)
        row_w = w[cluster]
        for m in preds:
            for k in ("log_loss", "brier"):
                draws[m, k][r] = float(w @ per_game[m, k]) / total
            draws[m, "pr_auc"][r] = ranked[m].average_precision(row_w)

    def interval(v: np.ndarray) -> list[float]:
        return [float(x) for x in np.nanpercentile(v, [2.5, 97.5])]

    return {
        m: {
            k: {
                "ci95": interval(draws[m, k]),
                "diff_vs_reference_ci95": None
                if m == reference
                else interval(draws[m, k] - draws[reference, k]),
            }
            for k in ("log_loss", "brier", "pr_auc")
        }
        for m in preds
    }
