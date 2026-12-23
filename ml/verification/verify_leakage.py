"""Check on the real data that no prediction could have seen its own future.

    python verification/verify_leakage.py path/to/nba_data

1. Delete every game after a cutoff, rebuild the features and compare.
2. Scramble the outcomes of the cutoff date; that day's features must not move.
3. Cut raw play-by-play at a checkpoint and rebuild the in-game rows.
4. Recount player histories with plain loops for random rows.
5. Flip every ejection label from a date on; the daily update up to and
   including that date must not move.
6. Refit single folds on rows dated before the season opener and compare with
   the stored backtest predictions. Nothing is written over them.
"""

from __future__ import annotations

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

import lightgbm as lgb
import numpy as np
import polars as pl
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.metrics import roc_auc_score

from ejection_lab import config, dataset
from ejection_lab.calibration import add_daily
from ejection_lab.features import INGAME_FEATURES, PREGAME_FEATURES, build_pregame
from ejection_lab.models import LightGBM, build_model
from ejection_lab.tune import load_tuned

ML = Path(__file__).resolve().parents[1]
KEY = ["game_id", "person_id"]
FAILURES: list[str] = []
REPORT: dict = {}


def largest_change(a: pl.DataFrame, b: pl.DataFrame, columns: list[str], key=KEY) -> float:
    both = a.select(*key, *columns).join(b.select(*key, *columns), on=key, suffix="_b")
    if both.height != a.height or a.height != b.height:
        raise AssertionError(f"row sets differ: {a.height}, {b.height}, joined {both.height}")
    return max(
        float(np.nanmax(np.abs(both[c].cast(pl.Float64) - both[f"{c}_b"].cast(pl.Float64))))
        for c in columns
    )


def record(name: str, value, ok: bool) -> None:
    REPORT[name] = value
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {value}", flush=True)
    if not ok:
        FAILURES.append(name)


def check_features(pg: pl.DataFrame, full: pl.DataFrame) -> None:
    for cut in (date(2004, 11, 19), date(2016, 4, 20), date(2023, 12, 13)):
        past = pg.filter(pl.col("date") <= cut)
        rebuilt = build_pregame(past)
        gap = largest_change(full.filter(pl.col("date") <= cut), rebuilt, PREGAME_FEATURES)
        record(f"future deleted after {cut}, max feature change", gap, gap < 1e-5)

        # A day on which everybody is ejected must look the same beforehand.
        today = pl.col("date") == cut
        wild = past.with_columns(
            *[pl.when(today).then(pl.lit(2, pg.schema[c])).otherwise(c).alias(c)
              for c in ("techs", "flagrant1", "flagrant2", "fouls", "involvement")],
            ejected=today | pl.col("ejected"),
        )  # fmt: skip
        gap = largest_change(
            rebuilt.filter(today), build_pregame(wild).filter(today), PREGAME_FEATURES
        )
        record(f"outcomes scrambled on {cut}, max feature change", gap, gap < 1e-6)
        # Positive control: the scrambled day must show up in later features.
        week = pl.col("date").is_between(cut, cut + timedelta(days=7), closed="right")
        later = pg.filter(pl.col("date") > cut)
        gap = largest_change(
            full.filter(week),
            build_pregame(pl.concat([wild, later])).filter(week),
            PREGAME_FEATURES,
        )
        record(f"control: same scramble seen in the week after {cut}", gap, gap > 0.1)


def check_snapshots(root: Path, snaps: pl.DataFrame) -> None:
    games = pl.read_parquet(ML / "data/processed/games.parquet")
    state = [c for c in snaps.columns if c[:2] in ("g_", "s_", "o_")]
    for season in (2023, 2025):
        g = games.filter((pl.col("season") == season) & ~pl.col("playoffs"))
        events = dataset.load_events(root, season, False, g, dataset.feed_for(season))
        kept = snaps.join(g.select("game_id"), on="game_id", how="semi")
        for minute in (12, 24, 42):
            seen = events.filter(pl.col("elapsed") <= minute * 60)
            rebuilt = dataset.build_snapshots(seen, minutes=(minute,))
            stored = kept.filter(pl.col("minute") == minute)
            rebuilt = rebuilt.join(stored.select(KEY), on=KEY, how="semi")
            gap = largest_change(stored, rebuilt, state)
            record(f"{season} play-by-play cut at {minute} min, max state change", gap, gap < 1e-6)


def check_counts(pg: pl.DataFrame, full: pl.DataFrame) -> None:
    rows = full.sample(400, seed=11).to_dicts()
    history: dict[int, list] = {}
    ids = {r["person_id"] for r in rows}
    for r in pg.filter(pl.col("person_id").is_in(list(ids))).iter_rows(named=True):
        history.setdefault(r["person_id"], []).append(r)
    wrong = 0
    for r in rows:
        before = [h for h in history[r["person_id"]] if h["date"] < r["date"]]
        expect = (
            len(before),
            sum(h["ejected"] for h in before),
            sum(h["techs"] > 0 for h in before),
            sum(h["flagrant1"] + h["flagrant2"] > 0 for h in before),
            sum(h["techs"] for h in before if h["season"] == r["season"]),
        )
        got = (r["games_prior"], r["k_ej"], r["k_tech"], r["k_flag"], r["season_techs"])
        wrong += tuple(map(int, got)) != expect
    record("history recounts that differ (of 400 rows)", wrong, wrong == 0)


def ridge(x: np.ndarray, y: np.ndarray, penalty: float) -> tuple[np.ndarray, float]:
    """Independent L2 logistic fit; scikit-learn is not involved."""

    def objective(w):
        z = x @ w[:-1] + w[-1]
        grad = expit(z) - y
        loss = np.logaddexp(0, z).sum() - y @ z + penalty / 2 * w[:-1] @ w[:-1]
        return loss, np.r_[x.T @ grad + penalty * w[:-1], grad.sum()]

    start = np.r_[np.zeros(x.shape[1]), np.log(y.mean() / (1 - y.mean()))]
    fit = minimize(objective, start, jac=True, method="L-BFGS-B",
                   options={"maxiter": 3000, "ftol": 1e-15, "gtol": 1e-4})  # fmt: skip
    return fit.x[:-1], fit.x[-1]


def check_daily() -> None:
    for target in config.DAILY_UPDATE_HALF_LIFE:
        preds = pl.read_parquet(ML / f"data/predictions/{target}.parquet")
        label, before = pl.col(f"y_{target}"), add_daily(preds, target)["day_lightgbm"].to_numpy()
        for cutoff in (date(2011, 1, 14), date(2023, 12, 13)):
            changed = preds.with_columns(
                pl.when(pl.col("date") >= cutoff)
                .then(1 - label)
                .otherwise(label)
                .alias(f"y_{target}")
            )
            after = add_daily(changed, target)["day_lightgbm"].to_numpy()
            seen = (preds["date"] <= cutoff).to_numpy()
            worst = float(np.abs(before[seen] - after[seen]).max())
            moved = float(np.abs(before[~seen] - after[~seen]).max())
            record(f"{target} daily update, labels flipped from {cutoff}, max change up to then",
                   worst, worst == 0)  # fmt: skip
            record(f"control: same flip seen on later dates of {target}", moved, moved > 0.01)


def check_folds() -> None:
    season = random.Random(3).choice(config.TEST_SEASONS)
    for target, table, names in (
        ("ejection", "pregame", PREGAME_FEATURES),
        (config.INGAME_TARGET, "ingame", INGAME_FEATURES),
    ):
        cols = list(dict.fromkeys([*KEY, "season", "date", "label_status", f"y_{target}", *names]))
        rows = pl.scan_parquet(ML / f"data/processed/{table}.parquet").select(cols)
        opener = rows.filter(pl.col("season") == season).select(pl.col("date").min()).collect()
        train = rows.filter(
            (pl.col("date") < opener.item())
            & (pl.col("season") >= config.TRAIN_SEASONS[0])
            & (pl.col("label_status") == "recorded")
        ).collect()
        test = rows.filter(pl.col("season") == season).collect()
        key = [*KEY, "minute"] if table == "ingame" else KEY
        stored = test.select(key).join(
            pl.read_parquet(ML / f"data/predictions/{target}.parquet"), on=key, how="left",
            maintain_order="left",
        )  # fmt: skip
        tuned = load_tuned(target)
        model: LightGBM = build_model("lightgbm", target, tuned)
        y = train[f"y_{target}"].to_numpy()
        kept, weight, offset = model.imbalance.apply(y, model.seed)
        booster = lgb.train(
            model._params() | {"num_threads": 4},
            lgb.Dataset(train.select(names).to_numpy()[kept], y[kept], weight=weight,
                        feature_name=names),
            num_boost_round=model.rounds,
        )  # fmt: skip
        p = expit(booster.predict(test.select(names).to_numpy(), raw_score=True) - offset)
        gap = float(np.abs(p - stored["raw_lightgbm"].to_numpy()).max())
        record(f"{target} {season} LightGBM refit on earlier dates, max |dp|", gap, gap < 1e-9)
        if table == "pregame":
            spec = build_model("logit", target, tuned)
            kept, _, offset = spec.imbalance.apply(y, spec.seed)
            x = train.select(names).to_numpy()[kept].astype(np.float64)
            mu, sd = x.mean(0), x.std(0)
            w, b = ridge((x - mu) / sd, y[kept].astype(np.float64), 1 / spec.C)
            p = expit((test.select(names).to_numpy() - mu) / sd @ w + b - offset)
            gap = float(np.abs(p / stored["raw_logit"].to_numpy() - 1).max())
            record(f"{target} {season} logistic refit (own solver), max relative dp", gap,
                   gap < 0.02)  # fmt: skip
        # A single feature that nearly solves the task would point to a leak.
        yt = test[f"y_{target}"].to_numpy()
        auc = {n: roc_auc_score(yt, np.nan_to_num(test[n].to_numpy())) for n in names}
        top = sorted(((max(a, 1 - a), n) for n, a in auc.items()), reverse=True)[:3]
        record(f"{target} {season} strongest single features (ROC-AUC)",
               [[n, round(a, 3)] for a, n in top], top[0][0] < 0.85)  # fmt: skip


if __name__ == "__main__":
    player_games = pl.read_parquet(ML / "data/processed/player_games.parquet")
    pregame = pl.read_parquet(ML / "data/processed/pregame.parquet")
    parts = (
        sys.argv[2].split(",") if len(sys.argv) > 2 else ["features", "snapshots", "daily", "folds"]
    )
    if "features" in parts:
        check_features(player_games, pregame)
        check_counts(player_games, pregame)
    if "snapshots" in parts:
        check_snapshots(Path(sys.argv[1]), pl.read_parquet(ML / "data/processed/snapshots.parquet"))
    if "daily" in parts:
        check_daily()
    if "folds" in parts:
        check_folds()
    if len(sys.argv) <= 2:
        path = ML / "reports/verification/leakage.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"checks": REPORT, "failures": FAILURES}, indent=1) + "\n")
    sys.exit(bool(FAILURES))
