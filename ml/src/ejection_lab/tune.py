"""Hyperparameter and imbalance-strategy search on the validation seasons.

Fits on TRAIN_SEASONS, scores on VALID_SEASONS, never reads TEST_SEASONS.
Imbalance handling is applied to the training rows only; every candidate is
scored on the complete, unresampled validation seasons.
"""

from __future__ import annotations

import json

import polars as pl

from . import config, metrics
from .features import eligible
from .models import Imbalance, LightGBM, build_model

IMBALANCE = [
    {"kind": "none"},
    {"kind": "balanced"},
    {"kind": "downsample", "keep": 0.1},
]
TREES = [
    {"num_leaves": 4, "min_data_in_leaf": 1000},
    {"num_leaves": 7, "min_data_in_leaf": 1000},
    {"num_leaves": 7, "min_data_in_leaf": 5000},
    {"num_leaves": 15, "min_data_in_leaf": 2000},
    {"num_leaves": 31, "min_data_in_leaf": 2000},
]
ROUNDS = list(range(25, 601, 25))


def tune(rows: pl.DataFrame, target: str) -> dict:
    train, valid = eligible(rows, config.TRAIN_SEASONS), eligible(rows, config.VALID_SEASONS)
    y = valid[f"y_{target}"].to_numpy()
    ingame = target == config.INGAME_TARGET
    log: list[dict] = []
    seen: dict[str, float] = {}  # a second search stage revisits the first's winner

    def score(name: str, params: dict, p) -> float:
        entry = {
            "model": name, **params,
            "log_loss": metrics.log_loss(y, p),
            "brier": metrics.brier(y, p),
            "pr_auc": metrics.average_precision(y, p),
            "mean_prediction": float(p.mean()),
        }  # fmt: skip
        log.append(entry)
        return entry["log_loss"]

    def search(name: str, grid: list[dict]) -> dict:
        losses = []
        for g in grid:
            key = json.dumps([name, g], sort_keys=True)
            if key not in seen:
                p = build_model(name, target, {name: g}).fit(train).predict(valid)
                seen[key] = score(name, g, p)
            losses.append(seen[key])
        return grid[losses.index(min(losses))]

    def search_trees(trees: list[dict], imbalances: list[dict], best=(float("inf"), {})):
        for params in trees:
            for imb in imbalances:
                model = LightGBM(
                    target,
                    build_model("lightgbm", target, {}).features,
                    params=params, rounds=max(ROUNDS), imbalance=Imbalance(**imb),
                ).fit(train)  # fmt: skip
                losses = {r: metrics.log_loss(y, model.predict(valid, rounds=r)) for r in ROUNDS}
                rounds = min(losses, key=losses.get)
                candidate = {"params": params, "rounds": rounds, "imbalance": imb}
                loss = score("lightgbm", candidate, model.predict(valid, rounds=rounds))
                if loss < best[0]:
                    best = (loss, candidate)
        return best

    down = {"kind": "downsample", "keep": 0.1}
    tuned: dict[str, dict] = {}
    if ingame:
        # 4.7 M rows: compare fractions of negatives rather than the full set.
        fractions = [{"kind": "downsample", "keep": k} for k in (0.03, 0.1)]
        tuned["logit"] = search("logit", [{"C": c, "imbalance": down} for c in (1e-3, 1e-2, 0.1)])
        chosen = search_trees(TREES[1:], [down])
        tuned["lightgbm"] = search_trees([chosen[1]["params"]], fractions[:1], chosen)[1]
    else:
        tuned["logit_context"] = search("logit_context", [{"C": c} for c in (1e-3, 1e-2, 0.1)])
        tuned["logit_player"] = search("logit_player", [{"C": c} for c in (0.1, 0.3, 1.0, 3.0)])
        c = search("logit", [{"C": c, "imbalance": IMBALANCE[0]} for c in (1e-4, 1e-3, 1e-2, 0.1)])
        tuned["logit"] = search("logit", [{**c, "imbalance": i} for i in IMBALANCE])
        chosen = search_trees(TREES, IMBALANCE[:1])
        tuned["lightgbm"] = search_trees([chosen[1]["params"]], IMBALANCE[1:], chosen)[1]
    return {"target": target, "selected": tuned, "search_log": log}


def tuned_path(target: str):
    return config.REPORT_DIR / "tuning" / f"{target}.json"


def load_tuned(target: str) -> dict:
    return json.loads(tuned_path(target).read_text())["selected"]


def run(rows: pl.DataFrame, target: str) -> None:
    result = tune(rows, target)
    tuned_path(target).parent.mkdir(parents=True, exist_ok=True)
    tuned_path(target).write_text(json.dumps(result, indent=1) + "\n")
