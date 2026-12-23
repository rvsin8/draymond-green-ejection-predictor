"""Turn backtest predictions into the metrics report.

Order of operations matters and is enforced here:
  1. calibration variant and served model are chosen on VALID_SEASONS;
  2. alert thresholds are chosen on VALID_SEASONS;
  3. TEST_SEASONS are scored with those choices.

The daily level update of the ejection models is the exception: it was adopted
after test results were known, and the report says so.
"""

from __future__ import annotations

import numpy as np
import polars as pl

from . import config, metrics
from .backtest import models_for

REFERENCE = {t: "player_eb" for t in config.PREGAME_TARGETS} | {
    config.INGAME_TARGET: "state_frequency"
}
ALERT_BUDGETS = (0.001, 0.01, 0.05)


def _xy(preds: pl.DataFrame, target: str, cols: dict[str, str]):
    y = preds[f"y_{target}"].to_numpy()
    return y, {m: preds[c].to_numpy() for m, c in cols.items()}, preds["game_id"].to_numpy()


def choose_variants(valid: pl.DataFrame, target: str) -> tuple[dict[str, str], list[dict]]:
    """Per model, keep Platt scaling only if it helped on validation seasons."""
    y = valid[f"y_{target}"].to_numpy()
    chosen, table = {}, []
    for name in models_for(target):
        loss = {v: metrics.log_loss(y, valid[f"{v}_{name}"].to_numpy()) for v in ("raw", "cal")}
        best = min(loss, key=loss.get)
        chosen[name] = f"{best}_{name}"
        table.append(
            {"model": name, "log_loss_raw": loss["raw"], "log_loss_calibrated": loss["cal"],
             "variant": best}
        )  # fmt: skip
    return chosen, table


def daily_update(test, target, served, reference, reps) -> dict:
    """What the update did on test: against no update, and against an updated baseline."""
    y, games = test[f"y_{target}"].to_numpy(), test["game_id"].to_numpy()
    after, before = f"day_{served}", f"raw_{served}"
    out = {
        "half_life_game_dates": config.DAILY_UPDATE_HALF_LIFE[target],
        "models": list(config.DAILY_UPDATE_MODELS),
        "chosen_after_test_results_were_known": True,
        "without_update": metrics.point_metrics(y, test[before].to_numpy())
        | {"totals": metrics.expected_vs_observed(y, test[before].to_numpy(), games)},
    }
    for name, other in (("vs_without_update", before),
                        ("vs_reference_with_update", f"day_{reference}")):  # fmt: skip
        result = summarise(test, target, {after: after, other: other}, other, reps)
        out[name] = verdict(result, after, other) | {
            "diff": result[after]["diff_vs_reference"],
            "diff_ci95": {
                k: v["diff_vs_reference_ci95"] for k, v in result[after]["intervals"].items()
            },
        }
    return out


def summarise(preds, target, cols, reference, reps) -> dict:
    y, p, games = _xy(preds, target, cols)
    boot = metrics.bootstrap(y, p, games, reference, reps=reps, seed=config.SEED)
    out = {}
    base = metrics.point_metrics(y, p[reference])
    for m in p:
        point = metrics.point_metrics(y, p[m])
        out[m] = point | {
            "intervals": boot[m],
            "diff_vs_reference": {k: point[k] - base[k] for k in ("log_loss", "brier", "pr_auc")},
        }
    return out


def verdict(result: dict, model: str, reference: str) -> dict:
    """Did `model` beat `reference` out of sample? Based on 95% paired intervals."""
    if model == reference:
        return {"model": model, "reference": reference, "outcome": {}}
    outcome = {}
    for metric, sign in (("log_loss", -1), ("brier", -1), ("pr_auc", 1)):
        lo, hi = result[model]["intervals"][metric]["diff_vs_reference_ci95"]
        if lo <= 0 <= hi:
            outcome[metric] = "unclear"
        else:
            outcome[metric] = "better" if (lo > 0) == (sign > 0) else "worse"
    return {"model": model, "reference": reference, "outcome": outcome}


def trees_vs_logit(test, target, cols, reps) -> dict:
    """Direct paired test of the two full-feature models against each other."""
    pair = {m: cols[m] for m in ("logit", "lightgbm")}
    result = summarise(test, target, pair, "logit", reps)
    return verdict(result, "lightgbm", "logit") | {
        "diff": result["lightgbm"]["diff_vs_reference"],
        "diff_ci95": {
            k: v["diff_vs_reference_ci95"] for k, v in result["lightgbm"]["intervals"].items()
        },
    }


def thresholds(valid, test, target, col) -> list[dict]:
    yv, pv = valid[f"y_{target}"].to_numpy(), valid[col].to_numpy()
    yt, pt = test[f"y_{target}"].to_numpy(), test[col].to_numpy()
    rules = [("max F1 on validation", metrics.best_f1_threshold(yv, pv))]
    rules += [(f"top {b:.1%} on validation", float(np.quantile(pv, 1 - b))) for b in ALERT_BUDGETS]
    rows = []
    for rule, thr in rules:
        row = metrics.at_threshold(yt, pt, thr)
        lo, hi = metrics.wilson(row["true_positives"], row["flagged"])
        rows.append({"rule": rule, **row, "precision_ci95": [lo, hi]})
    return rows


def by_season(preds, target, cols) -> list[dict]:
    rows = []
    for (season,), part in preds.group_by("season", maintain_order=True):
        y, p, _ = _xy(part, target, cols)
        for m in p:
            rows.append(
                {
                    "season": int(season),
                    "model": m,
                    "n": len(y),
                    "positives": int(y.sum()),
                    "log_loss": metrics.log_loss(y, p[m]),
                    "brier": metrics.brier(y, p[m]),
                    "pr_auc": metrics.average_precision(y, p[m]) if y.sum() else None,
                    "expected": float(p[m].sum()),
                }
            )
    return sorted(rows, key=lambda r: (r["season"], r["model"]))


def by_experience(test, target, cols, history: pl.DataFrame) -> list[dict]:
    """Where pooling matters: performance by amount of player history."""
    test = test.join(history, on=["game_id", "person_id"], how="left")
    rows = []
    for lo, hi, label in (
        (0, 50, "0-50 prior games"),
        (51, 200, "51-200 prior games"),
        (201, 10_000, "200+ prior games"),
    ):
        part = test.filter(pl.col("games_prior").is_between(lo, hi))
        y, p, _ = _xy(part, target, cols)
        rows.append(
            {
                "segment": label, "n": len(y), "positives": int(y.sum()),
                "log_loss": {m: metrics.log_loss(y, p[m]) for m in p},
                "pr_auc": {m: metrics.average_precision(y, p[m]) for m in p},
            }
        )  # fmt: skip
    return rows


def spotlight(preds, target, cols) -> list[dict]:
    """Per-player out-of-sample results across every fold (not only test)."""
    rows = []
    for pid, name in config.SPOTLIGHT_PLAYERS.items():
        part = preds.filter(pl.col("person_id") == pid)
        if not part.height:
            continue
        y, p, _ = _xy(part, target, cols)
        lo, hi = metrics.wilson(float(y.sum()), len(y))
        rows.append(
            {
                "player_id": pid, "player": name,
                "seasons": [int(part["season"].min()), int(part["season"].max())],
                "n": len(y), "events": int(y.sum()),
                "observed_rate": float(y.mean()), "observed_rate_ci95": [lo, hi],
                "expected_events": {m: float(p[m].sum()) for m in p},
                "log_loss": {m: metrics.log_loss(y, p[m]) for m in p},
            }
        )  # fmt: skip
    return rows


def evaluate(
    preds: pl.DataFrame, target: str, frozen: pl.DataFrame, history: pl.DataFrame | None
) -> dict:
    reference = REFERENCE[target]
    ok = pl.col("label_status") == "recorded"
    scored = preds.filter(ok)
    valid = scored.filter(pl.col("season").is_in(config.VALID_SEASONS))
    test = scored.filter(pl.col("season").is_in(config.TEST_SEASONS))
    cols, calibration = choose_variants(valid, target)
    frozen_cols = cols
    if target in config.DAILY_UPDATE_HALF_LIFE:
        cols = cols | {m: f"day_{m}" for m in config.DAILY_UPDATE_MODELS}
        # A split that is never refitted is not updated daily either.
        frozen_cols = cols | {m: f"raw_{m}" for m in config.DAILY_UPDATE_MODELS}

    y, p, _ = _xy(valid, target, cols)
    validation = {m: metrics.point_metrics(y, p[m]) for m in p}
    served = min(validation, key=lambda m: validation[m]["log_loss"])

    # With 500 replicates, borderline PR-AUC intervals changed sides between seeds.
    reps = 1000 if target == config.INGAME_TARGET else 4000
    test_result = summarise(test, target, cols, reference, reps)
    yt, pt, gt = _xy(test, target, cols)

    # Same metrics if every unverified label is assumed to be an ejection.
    sensitivity = None
    if target != "technical" and target != "flagrant":
        alt = preds.filter(pl.col("season").is_in(config.TEST_SEASONS))
        if target == "ejection":
            alt = alt.with_columns(
                pl.when(~ok).then(1).otherwise(pl.col(f"y_{target}")).alias(f"y_{target}")
            )
            ya, pa, _ = _xy(alt, target, cols)
            sensitivity = {
                "assumption": "unverified labels counted as ejections",
                "relabelled": int(alt.filter(~ok).height),
                "metrics": {m: metrics.point_metrics(ya, pa[m]) for m in pa},
            }

    report = {
        "target": target,
        "reference_model": reference,
        "served_model": served,
        "served_column": cols[served],
        "variant_columns": cols,
        "calibration_choice": calibration,
        "validation": {"seasons": list(config.VALID_SEASONS), "models": validation},
        "test": {"seasons": list(config.TEST_SEASONS), "models": test_result},
        "test_frozen_split": {
            "description": "single fit on 1997-98..2017-18, calibrated on 2018-19..2020-21",
            "models": {
                m: metrics.point_metrics(
                    frozen.filter(ok)[f"y_{target}"].to_numpy(), frozen.filter(ok)[c].to_numpy()
                )
                for m, c in frozen_cols.items()
            },
        },
        "verdict": verdict(test_result, served, reference),
        "trees_vs_logit": trees_vs_logit(test, target, cols, reps),
        "daily_update": daily_update(test, target, served, reference, reps)
        if target in config.DAILY_UPDATE_HALF_LIFE
        else None,
        "totals": {m: metrics.expected_vs_observed(yt, pt[m], gt) for m in pt},
        "reliability": {m: metrics.reliability(yt, pt[m]) for m in pt},
        "thresholds": thresholds(valid, test, target, cols[served]),
        "by_season": by_season(scored, target, cols),
        "spotlight": spotlight(scored, target, cols),
        "sensitivity": sensitivity,
    }
    if history is not None:
        report["by_experience"] = by_experience(test, target, cols, history)
    if target == config.INGAME_TARGET:
        report["by_minute"] = []
        for (minute,), part in test.sort("minute").group_by("minute", maintain_order=True):
            ym, pm, _ = _xy(part, target, cols)
            report["by_minute"].append(
                {"minute": int(minute)} | {m: metrics.point_metrics(ym, pm[m]) for m in pm}
            )
    return report
