"""Recompute every reported test metric from the stored predictions.

Uses scikit-learn's metrics and a separately written bootstrap (different
sampling scheme, different seed, more replicates), not `ejection_lab.metrics`.
Also checks the chronological split and calibration on the test seasons.

    python verification/verify_metrics.py
"""

from __future__ import annotations

import json
import multiprocessing
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import polars as pl
from scipy.signal import lfilter
from scipy.special import expit
from scipy.special import logit as logodds
from scipy.stats import norm
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    log_loss,
    precision_recall_curve,
    roc_auc_score,
)

ML = Path(__file__).resolve().parents[1]
TARGETS = ("ejection", "technical", "flagrant", "ejection_rest_of_game")
BASELINE = {"ejection_rest_of_game": "state_frequency"}
TEST, VALID = range(2021, 2026), range(2018, 2021)
REPS = 1000
DAILY = {"ejection": 80, "ejection_rest_of_game": 80}  # half-life in game dates


def stored(target: str) -> pl.DataFrame:
    """Backtest predictions, with the daily update rebuilt as a recursive filter."""
    frame = pl.read_parquet(ML / f"data/predictions/{target}.parquet")
    if target not in DAILY:
        return frame
    known = pl.col("label_status") == "recorded"
    raw = [c for c in frame.columns if c.startswith("raw_")]
    label = f"y_{target}"
    days = frame.group_by("date").agg(pl.col(label, *raw).filter(known).sum()).sort("date")
    past = lambda x: lfilter([0, 1], [1, -(2 ** (-1 / DAILY[target]))], x)  # noqa: E731
    events = np.r_[0, np.cumsum(days[label].to_numpy())[:-1]]
    odds = {}
    for c in raw:
        ratio = past(days[label].to_numpy()) / np.maximum(past(days[c].to_numpy()), 1e-300)
        odds[c] = np.where(events >= 50, ratio, 1.0)
    frame = frame.join(
        days.select("date", **{f"odds_{c}": pl.Series(v) for c, v in odds.items()}),
        on="date", how="left", maintain_order="left",
    )  # fmt: skip
    return frame.with_columns(
        (pl.col(c) * pl.col(f"odds_{c}") / (1 - pl.col(c) + pl.col(c) * pl.col(f"odds_{c}")))
        .alias(c.replace("raw_", "day_")) for c in raw
    )  # fmt: skip


def scores(y, p) -> dict:
    return {
        "log_loss": log_loss(y, np.clip(p, 1e-6, 1 - 1e-6)),
        "brier": brier_score_loss(y, p),
        "pr_auc": average_precision_score(y, p),
        "roc_auc": roc_auc_score(y, p),
    }


def clustered_diff(y, a, b, cluster, reps=REPS, seed=7) -> dict:
    """Interval for metric(a) - metric(b), resampling whole clusters.

    Log loss and Brier are ratios of cluster sums, so a cluster-robust normal
    interval is available in closed form; it shares nothing with a bootstrap.
    """
    _, g = np.unique(cluster, return_inverse=True)
    size = np.bincount(g)
    ca, cb = (np.clip(p, 1e-6, 1 - 1e-6) for p in (a, b))
    ll = lambda p: -(y * np.log(p) + (1 - y) * np.log1p(-p))  # noqa: E731
    out = {}
    for name, d in (("log_loss", ll(ca) - ll(cb)), ("brier", (a - y) ** 2 - (b - y) ** 2)):
        mean = d.mean()
        residual = np.bincount(g, weights=d) - mean * size
        se = np.sqrt((residual**2).sum() * len(size) / (len(size) - 1)) / len(y)
        z = norm.ppf(0.975) * se
        out[name] = [mean - z, mean + z]
    # Average precision is not a mean. Poisson weights per cluster.
    rng = np.random.default_rng(seed)
    ranks = [Ranked(y, p) for p in (a, b)]
    draws = np.empty(reps)
    for r in range(reps):
        w = rng.poisson(1.0, len(size))[g].astype(np.float64)
        draws[r] = ranks[0].ap(w) - ranks[1].ap(w)
    out["pr_auc"] = np.quantile(draws, [0.025, 0.975]).tolist()
    return out


class Ranked:
    def __init__(self, y, p):
        self.o = np.lexsort((np.arange(len(p)), -p))
        q = p[self.o]
        self.group = np.r_[0, np.cumsum(q[1:] != q[:-1])]
        self.y = y[self.o]

    def ap(self, w) -> float:
        w = w[self.o]
        tp = np.cumsum(np.bincount(self.group, weights=w * self.y))
        n = np.cumsum(np.bincount(self.group, weights=w))
        ok = n > 0
        return float((np.diff(tp, prepend=0)[ok] * tp[ok] / n[ok]).sum() / tp[-1])


def calibration(y, p) -> dict:
    """Maximum-likelihood recalibration: slope 1 and intercept 0 are perfect."""
    x = logodds(np.clip(p, 1e-9, 1 - 1e-9))
    beta = np.array([0.0, 1.0])
    design = np.c_[np.ones_like(x), x]
    for _ in range(50):
        q = expit(design @ beta)
        hess = design.T @ (design * (q * (1 - q))[:, None])
        step = np.linalg.solve(hess, design.T @ (y - q))
        beta += step
        if np.abs(step).max() < 1e-10:
            break
    return {"slope": float(beta[1]), "expected": float(p.sum()), "observed": int(y.sum())}


def verdict(ci, metric) -> str:
    if ci[0] <= 0 <= ci[1]:
        return "unclear"
    return "better" if (ci[0] > 0) == (metric == "pr_auc") else "worse"


def on_the_line(v: dict) -> bool:
    """Both intervals end within 5% of their width from zero: a tie, not a disagreement."""
    return all(min(map(abs, v[k])) < 0.05 * (v[k][1] - v[k][0]) for k in ("ci95", "reported_ci95"))


def close(a, b) -> bool:
    return abs(a - b) <= 1e-9 * max(1.0, abs(a))


def check_details(filed: dict, frame, test, valid, target: str) -> list[str]:
    """Thresholds, totals, seasons, spotlight, reliability, frozen split, sensitivity."""
    bad: list[str] = []
    label, col, served = f"y_{target}", filed["variant_columns"], filed["served_model"]

    def same(name, mine, theirs):
        if not close(float(mine), float(theirs)):
            bad.append(f"{target}/{name}: {mine} vs reported {theirs}")

    yv, pv = valid[label].to_numpy(), valid[col[served]].to_numpy()
    y, p = test[label].to_numpy(), test[col[served]].to_numpy()
    prec, rec, cuts = precision_recall_curve(yv, pv)
    f1 = 2 * prec * rec / np.maximum(prec + rec, 1e-300)
    best = cuts[np.argmax(f1[:-1])]
    rules = [best] + [np.quantile(pv, 1 - b) for b in (0.001, 0.01, 0.05)]
    for cut, row in zip(rules, filed["thresholds"], strict=True):
        hit = p >= cut
        same(f"threshold {row['rule']}", cut, row["threshold"])
        same(f"flagged {row['rule']}", hit.sum(), row["flagged"])
        same(f"precision {row['rule']}", y[hit].mean(), row["precision"])
        same(f"recall {row['rule']}", y[hit].sum() / y.sum(), row["recall"])
        lo, hi = proportion_ci(y[hit].sum(), hit.sum())
        same(f"precision lo {row['rule']}", lo, row["precision_ci95"][0])
        same(f"precision hi {row['rule']}", hi, row["precision_ci95"][1])

    # Totals: check the closed-form interval against a plain bootstrap.
    rng = np.random.default_rng(5)
    _, g = np.unique(test["game_id"].to_numpy(), return_inverse=True)
    per_y = np.bincount(g, weights=y)
    draw = rng.integers(0, len(per_y), (400, len(per_y)))
    for m, row in filed["totals"].items():
        q = test[col[m]].to_numpy()
        same(f"expected {m}", q.sum(), row["expected"])
        per_q = np.bincount(g, weights=q)
        lo, hi = np.quantile(per_q[draw].sum(1) / per_y[draw].sum(1), [0.025, 0.975])
        width = row["ratio_ci95"][1] - row["ratio_ci95"][0]
        if max(abs(lo - row["ratio_ci95"][0]), abs(hi - row["ratio_ci95"][1])) > 0.25 * width:
            bad.append(f"{target}/{m}: totals interval {lo:.3f}..{hi:.3f} vs {row['ratio_ci95']}")

    for row in filed["by_season"]:
        part = frame.filter(pl.col("season") == row["season"])
        ys, ps = part[label].to_numpy(), part[col[row["model"]]].to_numpy()
        same(f"season {row['season']} {row['model']} expected", ps.sum(), row["expected"])
        same(f"season {row['season']} {row['model']} loss",
             log_loss(ys, np.clip(ps, 1e-6, 1 - 1e-6)), row["log_loss"])  # fmt: skip
        same(f"season {row['season']} {row['model']} ap",
             average_precision_score(ys, ps), row["pr_auc"])  # fmt: skip
    for row in filed["spotlight"]:
        part = frame.filter(pl.col("person_id") == row["player_id"])
        same(f"{row['player']} events", part[label].sum(), row["events"])
        same(f"{row['player']} rows", part.height, row["n"])
        for m, e in row["expected_events"].items():
            same(f"{row['player']} {m}", part[col[m]].sum(), e)
    for m, table in filed["reliability"].items():
        q = np.sort(test[col[m]].to_numpy())
        for part, row in zip(np.array_split(q, 10), table, strict=True):
            same(f"decile {m}", part.mean(), row["predicted"])
        same(f"decile events {m}", sum(b["observed"] * b["n"] for b in table), y.sum())
        ece = sum(b["n"] * abs(b["predicted"] - b["observed"]) for b in table) / len(y)
        same(f"ece {m}", ece, filed["test"]["models"][m]["ece"])

    frozen = pl.read_parquet(ML / f"data/predictions/{target}_frozen.parquet").filter(
        pl.col("label_status") == "recorded"
    )
    for m, row in filed["test_frozen_split"]["models"].items():
        for k, v in scores(
            frozen[label].to_numpy(), frozen[col[m].replace("day_", "raw_")].to_numpy()
        ).items():
            same(f"frozen {m} {k}", v, row[k])
    if filed["sensitivity"]:
        every = stored(target).filter(pl.col("season").is_in(list(TEST)))
        alt = every.select(
            pl.when(pl.col("label_status") == "recorded").then(label).otherwise(1)
        ).to_series().to_numpy()  # fmt: skip
        for m, row in filed["sensitivity"]["metrics"].items():
            for k, v in scores(alt, every[col[m]].to_numpy()).items():
                same(f"sensitivity {m} {k}", v, row[k])
    return bad


def proportion_ci(k, n) -> tuple[float, float]:
    """Wilson interval as the roots of its defining quadratic."""
    z2, p = 1.96**2, k / n
    roots = np.roots([1 + z2 / n, -(2 * p + z2 / n), p * p])
    return max(0.0, roots.min()), min(1.0, roots.max())


def player_aware_baseline(test, y, col) -> dict:
    """In-game rate for the game state, scaled by the player's own shrunken rate.

    Added during verification: the reported in-game baseline ignores who the
    player is, so part of the models' edge over it is just knowing that.
    """
    prior = pl.read_parquet(ML / "data/processed/pregame.parquet", columns=[
        "game_id", "person_id", "mu_ej"])  # fmt: skip
    rate = pl.read_parquet(ML / "data/predictions/ejection.parquet", columns=[
        "game_id", "person_id", "raw_player_eb"])  # fmt: skip
    both = test.join(prior, on=["game_id", "person_id"], how="left", maintain_order="left").join(
        rate, on=["game_id", "person_id"], how="left", maintain_order="left"
    )
    p = (both[col["state_frequency"]] * both["raw_player_eb"] / both["mu_ej"]).to_numpy()
    p = np.clip(p, 1e-6, 0.5)
    out = {"scores": scores(y, p)}
    for m in ("lightgbm", "logit"):
        q = test[col[m]].to_numpy()
        ci = clustered_diff(y, q, p, test["game_id"].to_numpy(), reps=300)
        mine = scores(y, q)
        out[f"{m} vs player-aware"] = {
            k: {"diff": mine[k] - out["scores"][k], "ci95": v, "verdict": verdict(v, k)}
            for k, v in ci.items()
        }
    return out


def one(target: str) -> tuple[dict, list[str]]:
    failures: list[str] = []
    filed = json.loads((ML / f"reports/metrics/{target}.json").read_text())
    frame = stored(target)
    frame = frame.filter(pl.col("label_status") == "recorded")
    test = frame.filter(pl.col("season").is_in(list(TEST)))
    valid = frame.filter(pl.col("season").is_in(list(VALID)))
    y = test[f"y_{target}"].to_numpy().astype(np.float64)
    yv = valid[f"y_{target}"].to_numpy()
    col = filed["variant_columns"]
    base = BASELINE.get(target, "player_eb")
    res = {"n": len(y), "positives": int(y.sum()), "models": {}, "comparisons": {}}

    # Were served model and variants really chosen on validation?
    loss = {
        (m, v): log_loss(yv, np.clip(valid[f"{v}_{m}"].to_numpy(), 1e-6, 1 - 1e-6))
        for m in col for v in ("raw", "cal")
    }  # fmt: skip
    for m, c in col.items():
        if target in DAILY and m in ("logit", "lightgbm"):
            loss[m, "raw"] = loss[m, "cal"] = log_loss(yv, valid[f"day_{m}"].to_numpy())
            if c != f"day_{m}":
                failures.append(f"{target}/{m}: daily update missing")
        elif f"{min(('raw', 'cal'), key=lambda v: loss[m, v])}_{m}" != c:
            failures.append(f"{target}/{m}: variant not the validation choice")
    best = min(col, key=lambda m: min(loss[m, "raw"], loss[m, "cal"]))
    if best != filed["served_model"]:
        failures.append(f"{target}: served model is not the validation choice")

    for m, c in col.items():
        p = test[c].to_numpy()
        mine, theirs = scores(y, p), filed["test"]["models"][m]
        for k, v in mine.items():
            if abs(v - theirs[k]) > 1e-9 * max(1, abs(v)):
                failures.append(f"{target}/{m}/{k}: {v} vs reported {theirs[k]}")
        res["models"][m] = mine | calibration(y, p)
    served = filed["served_model"]
    pairs = {(m, base) for m in ("logit", "lightgbm")} | {(served, base), ("lightgbm", "logit")}
    for a, b in sorted(pairs):
        pa, pb = test[col[a]].to_numpy(), test[col[b]].to_numpy()
        ci = clustered_diff(y, pa, pb, test["game_id"].to_numpy())
        by_player = clustered_diff(y, pa, pb, test["person_id"].to_numpy(), reps=300)
        if (a, b) == ("lightgbm", "logit"):
            old = filed["trees_vs_logit"]["diff_ci95"]
        else:
            iv = filed["test"]["models"][a]["intervals"]
            old = {k: v["diff_vs_reference_ci95"] for k, v in iv.items()}
        res["comparisons"][f"{a} vs {b}"] = {
            k: {
                "diff": res["models"][a][k] - res["models"][b][k],
                "ci95": ci[k], "verdict": verdict(ci[k], k),
                "ci95_player_clusters": by_player[k],
                "verdict_player_clusters": verdict(by_player[k], k),
                "reported_ci95": old[k], "reported_verdict": verdict(old[k], k),
            } for k in ci
        }  # fmt: skip
    if target in DAILY:
        extra = filed["daily_update"]
        day, raw = f"day_{served}", f"raw_{served}"
        for name, a in (("vs_without_update", raw), ("vs_reference_with_update", f"day_{base}")):
            ci = clustered_diff(y, test[day].to_numpy(), test[a].to_numpy(),
                                test["game_id"].to_numpy())  # fmt: skip
            old = extra[name]["diff_ci95"]
            res["comparisons"][name] = {
                k: {"diff": extra[name]["diff"][k], "ci95": ci[k], "verdict": verdict(ci[k], k),
                    "reported_ci95": old[k], "reported_verdict": verdict(old[k], k)}
                for k in ci
            }  # fmt: skip
            mine, other = scores(y, test[day].to_numpy()), scores(y, test[a].to_numpy())
            for k, v in extra[name]["diff"].items():
                if not abs(mine[k] - other[k] - v) < 1e-9:
                    failures.append(f"{target}/{name}/{k}: {mine[k] - other[k]} vs reported {v}")
    res["borderline"] = []
    for name, block in res["comparisons"].items():
        for k, v in block.items():
            if v["verdict"] != v["reported_verdict"]:
                text = (
                    f"{target}: {name} {k} is {v['verdict']} here, {v['reported_verdict']} reported"
                )
                (res["borderline"] if on_the_line(v) else failures).append(text)
    failures += check_details(filed, frame, test, valid, target)
    if target == "ejection_rest_of_game":
        res["player_aware_baseline"] = player_aware_baseline(test, y, col)
    return res, failures


def main() -> dict:
    dates = pl.read_parquet(ML / "data/processed/games.parquet").group_by("season").agg(
        lo=pl.col("date").min(), hi=pl.col("date").max()).sort("season")  # fmt: skip
    gap = int((dates["lo"].shift(-1) - dates["hi"]).drop_nulls().dt.total_days().min())
    failures = [] if gap > 0 else ["seasons overlap in time"]
    report: dict = {"split": {"smallest_gap_days_between_seasons": gap}}
    with ProcessPoolExecutor(4, multiprocessing.get_context("spawn")) as pool:
        for target, (res, bad) in zip(TARGETS, pool.map(one, TARGETS), strict=True):
            report[target] = res
            failures += bad
    report["failures"] = failures
    return report


if __name__ == "__main__":
    result = main()
    path = ML / "reports/verification/metrics.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1) + "\n")
    for t in TARGETS:
        r = result[t]
        print(f"\n{t}: n={r['n']} positives={r['positives']} borderline={r['borderline']}")
        for m, v in sorted(r["models"].items(), key=lambda kv: kv[1]["log_loss"]):
            ratio = v["expected"] / v["observed"]
            print(f"  {m:16} ll={v['log_loss']:.5f} brier={v['brier']:.6f} ap={v['pr_auc']:.4f} "
                  f"slope={v['slope']:.2f} expected/observed={ratio:.3f}")  # fmt: skip
        for name, c in r["comparisons"].items():
            for k, v in c.items():
                note = "" if v["verdict"] == v["reported_verdict"] else "  <-- DIFFERS"
                other = v.get("verdict_player_clusters", v["verdict"])
                note += "" if other == v["verdict"] else f"  (player: {other})"
                print(f"  {name:28}{k:9}{v['diff']:+.6f} [{v['ci95'][0]:+.6f},{v['ci95'][1]:+.6f}]"
                      f" {v['verdict']}{note}")  # fmt: skip
    print("\nplayer-aware baseline", json.dumps(result[TARGETS[-1]]["player_aware_baseline"]))
    print("split", result["split"], "\nfailures", len(result["failures"]), result["failures"][:20])
    sys.exit(bool(result["failures"]))
