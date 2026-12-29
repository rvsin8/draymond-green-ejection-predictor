"""Independent replay of the *served* frozen predictions, with no training.

Read the committed Parquet files with PyArrow rather than the project's
Polars pipeline. Recompute counts and proper/rank scores without importing any
production ML code. Scores were rounded for serving: the intervals below
bound the effect of decimal quantization and arbitrary order within ties.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow
import pyarrow.parquet as pq

ML = Path(__file__).resolve().parents[1]
KEY = ["game_id", "person_id"]
TEST_SEASONS = range(2021, 2026)
FROZEN_MANIFEST_SHA256 = "94d89a80f329f586694c9ae6674deae6c246723405a6f2882f7d279fdc57e1e2"
MINUTES = {6, 12, 18, 24, 30, 36, 42}


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def rank_bounds(y, p):
    order = np.argsort(-p, kind="stable")
    y, p = y[order], p[order]
    end = np.flatnonzero(np.r_[p[1:] != p[:-1], True]) + 1
    sizes = np.diff(np.r_[0, end])
    tp = np.cumsum(y, dtype=np.int64)[end - 1]
    pos = np.diff(np.r_[0, tp])
    neg = sizes - pos
    total_pos, total_neg = int(tp[-1]), int(len(y) - tp[-1])
    require(total_pos > 0 and total_neg > 0, "rank metric needs both labels")
    # AP on the rounded scores treats all ties as one score threshold.
    ap = float(np.sum(pos * tp / end) / total_pos)
    # Within a rounded group, the worst AP comes from putting its negatives
    # first and separating its positives. The best AP comes from putting its
    # positives together at a single original threshold before the negatives.
    # This also allows exact ties in the original unrounded scores.
    group = np.repeat(np.arange(len(pos)), pos)
    before_tp = np.r_[0, tp[:-1]][group]
    within_pos = np.arange(total_pos) - before_tp + 1
    before_n = np.r_[0, end[:-1]][group]
    precision_best = tp[group] / (before_n + pos[group])
    precision_worst = (before_tp + within_pos) / (before_n + neg[group] + within_pos)
    after_neg = total_neg - np.cumsum(neg)
    roc_lo = float(np.dot(pos, after_neg) / (total_pos * total_neg))
    roc_hi = float(np.dot(pos, after_neg + neg) / (total_pos * total_neg))
    return {
        "pr_auc": (ap, float(precision_worst.mean()), float(precision_best.mean())),
        "roc_auc": ((roc_lo + roc_hi) / 2, roc_lo, roc_hi),
    }


def scoring_bounds(y, p, sig_figs):
    y = np.asarray(y, dtype=np.int64)
    p = np.asarray(p, dtype=np.float64)
    require(len(y) == len(p) and len(y) > 0, "misaligned probability rows")
    require(bool(np.isin(y, [0, 1]).all()), "non-binary labels")
    require(bool((np.isfinite(p) & (p > 0) & (p < 1)).all()), "invalid probabilities")
    # Half a unit in the last decimal retained by the release, plus a
    # conservative float32 ULP. Rounding at powers of ten is covered as well.
    half_unit = 0.5 * 10.0 ** (np.floor(np.log10(p)) - sig_figs + 1)
    uncertainty = half_unit + np.spacing(p.astype(np.float32)).astype(float)
    lo, hi = np.clip(p - uncertainty, 0, 1), np.clip(p + uncertainty, 0, 1)
    best, worst = np.where(y, hi, lo), np.where(y, lo, hi)

    def loss(q):
        q = np.clip(q, 1e-6, 1 - 1e-6)
        return float(np.mean(-y * np.log(q) - (1 - y) * np.log1p(-q)))

    def brier(q):
        return float(np.mean((q - y) ** 2))

    return {
        "log_loss": (loss(p), loss(best), loss(worst)),
        "brier": (brier(p), brier(best), brier(worst)),
        **rank_bounds(y, p),
    }


def check_card(root, target, model, y, p, sig_figs):
    report = json.loads((root / "reports/metrics" / f"{target}.json").read_text())
    model = report["served_model"] if model is None else model
    card = report["test"]["models"][model]
    require(report["test"]["seasons"] == list(TEST_SEASONS), f"{target}: test seasons")
    require(len(y) == card["n"], f"{target}: test denominator")
    require(int(np.sum(y)) == card["positives"], f"{target}: positive denominator")
    result = {}
    for metric, (rounded, lo, hi) in scoring_bounds(y, p, sig_figs).items():
        original = card[metric]
        require(lo - 1e-12 <= original <= hi + 1e-12,
                f"{target}/{model}: reported {metric} outside quantization bound")  # fmt: skip
        result[metric] = {
            "served_rounded": rounded,
            "reported_unrounded": original,
            "rounding_bound": [lo, hi],
        }
    return {"model": model, "n": len(y), "positives": int(np.sum(y)), "scores": result}


def verify(root: Path) -> dict:
    manifest_path = root / "artifacts/manifest.json"
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()
    require(digest == FROZEN_MANIFEST_SHA256, "manifest differs from the frozen release")
    manifest = json.loads(manifest_path.read_text())
    require(manifest["seasons"] == [1996, 2025], "unexpected data window")
    require(manifest["test_seasons"] == list(TEST_SEASONS), "unexpected test window")
    require(manifest["seed"] == 20251015, "unexpected seed")
    for name, expected in manifest["sha256"].items():
        with (root / name).open("rb") as f:
            require(hashlib.file_digest(f, "sha256").hexdigest() == expected, f"hash: {name}")
    games = pq.read_table(root / "artifacts/tables/player_games.parquet").to_pandas()
    require(not games[KEY].duplicated().any(), "duplicate player-game")
    eligible = games[games["season"].isin(TEST_SEASONS) & (games["label_status"] == "recorded")]
    results = {}
    labels = {
        "ejection": eligible["ejected"],
        "technical": eligible["techs"] > 0,
        "flagrant": (eligible["flagrant1"] + eligible["flagrant2"]) > 0,
    }
    for target, y in labels.items():
        results[target] = check_card(root, target, None, y.to_numpy(dtype=int),
                                     eligible[f"p_{target}"], 4)  # fmt: skip
    results["ejection_baseline"] = check_card(
        root, "ejection", "player_eb", labels["ejection"].to_numpy(dtype=int),
        eligible["p_baseline"], 4,
    )  # fmt: skip
    lines = pq.read_table(root / "artifacts/tables/timelines.parquet").to_pandas()
    require(not lines[KEY].duplicated().any(), "duplicate timeline")
    for minute, probability in zip(lines["minute"], lines["p"], strict=True):
        require(len(minute) == len(probability) > 0, "misaligned timeline")
        require(set(minute) <= MINUTES and np.all(np.diff(minute.astype(int)) > 0),
                "invalid timeline checkpoints")  # fmt: skip
    # Every timeline must resolve to one recorded player-game before filtering.
    joined = lines.merge(games[[*KEY, "season", "label_status", "ejected", "ejected_at"]],
                         on=KEY, how="left", validate="one_to_one", indicator=True)  # fmt: skip
    require(bool((joined["_merge"] == "both").all()), "timeline missing game row")
    test_lines = joined[
        joined["season"].isin(TEST_SEASONS) & (joined["label_status"] == "recorded")
    ].explode(["minute", "p"])
    require(not ((test_lines["ejected_at"].notna()) &
                 (test_lines["minute"].astype(int) >= test_lines["ejected_at"])).any(),
            "checkpoint at or after ejection")  # fmt: skip
    results["ejection_rest_of_game"] = check_card(
        root, "ejection_rest_of_game", None,
        test_lines["ejected"].to_numpy(dtype=int), test_lines["p"].to_numpy(dtype=float), 3,
    )  # fmt: skip
    return {
        "manifest_sha256": digest,
        "artifact_count": len(manifest["sha256"]),
        "test_seasons": list(TEST_SEASONS),
        "library_versions": {
            "numpy": np.__version__,
            "pandas": pd.__version__,
            "pyarrow": pyarrow.__version__,
        },
        "scope": "frozen serving rows only; no new training or independent season evaluation",
        "results": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ML)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = verify(args.root)
    data = json.dumps(result, indent=2, allow_nan=False) + "\n"
    if args.output:
        with args.output.open("x") as f:
            f.write(data)
    print(data, end="")


if __name__ == "__main__":
    main()
