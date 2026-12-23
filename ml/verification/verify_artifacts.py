"""Check that what the API serves is what the backtest and training produced.

    python verification/verify_artifacts.py [second_export_dir]

Every served probability is traced to a stored out-of-sample prediction, the
manifest hashes and versions are checked, and, if a second export is given,
models and tables must match it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import polars as pl

from ejection_lab import config, export

KEY = ["game_id", "person_id"]
ML = Path(__file__).resolve().parents[1]
REPORT: dict = {}
FAILURES: list[str] = []


def record(name: str, value, ok: bool) -> None:
    REPORT[name] = value
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {value}", flush=True)
    if not ok:
        FAILURES.append(name)


def gap(joined: pl.DataFrame, a: str, b: str) -> float:
    x, y = joined[a].cast(pl.Float64).to_numpy(), joined[b].to_numpy()
    return float(np.nanmax(np.abs(x / y - 1))) if len(x) else float("nan")


def table(name: str, root: Path = config.ARTIFACT_DIR) -> pl.DataFrame:
    return pl.read_parquet(root / "tables" / f"{name}.parquet")


def main() -> None:
    games = table("player_games")
    report = {
        t: json.loads((config.REPORT_DIR / f"metrics/{t}.json").read_text())
        for t in export.ALL_TARGETS
    }
    for t in config.PREGAME_TARGETS:
        preds = pl.read_parquet(ML / f"data/predictions/{t}.parquet")
        columns = {f"p_{t}": report[t]["served_column"]}
        if t == "ejection":
            columns["p_baseline"] = report[t]["variant_columns"]["player_eb"]
        for served, source in columns.items():
            both = games.select(*KEY, served).join(preds.select(*KEY, source), on=KEY)
            worst = gap(both, served, source)
            ok = both.height == games.height == preds.height and worst < 1e-3
            record(f"{served} vs stored {source}: rows, max relative gap",
                   [both.height, worst], ok and games[served].null_count() == 0)  # fmt: skip
    t = config.INGAME_TARGET
    source = report[t]["served_column"]
    lines = table("timelines").explode("minute", "p").with_columns(pl.col("minute").cast(pl.Int64))
    preds = pl.read_parquet(ML / f"data/predictions/{t}.parquet").select(
        *KEY, pl.col("minute").cast(pl.Int64), source
    )
    both = lines.join(preds, on=[*KEY, "minute"])
    worst = gap(both, "p", source)
    record("timeline points vs stored predictions: rows, max relative gap",
           [both.height, worst], both.height == lines.height and worst < 1e-2)  # fmt: skip

    truth = pl.read_parquet(ML / "data/processed/player_games.parquet")
    shared = [c for c in ("date", "team", "opp", "techs", "flagrant1", "flagrant2", "ejected",
                          "label_status")]  # fmt: skip
    joined = games.join(truth, on=KEY, suffix="_t")
    wrong = sum(int((joined[c] != joined[f"{c}_t"]).sum()) for c in shared)
    record("outcome fields that differ from the processed data", wrong, wrong == 0)

    if len(sys.argv) > 1:
        other = Path(sys.argv[1])
        for name in ("player_games", "timelines", "events", "players", "player_seasons",
                     "player_state", "team_state"):  # fmt: skip
            a, b = table(name), table(name, other)
            order = [c for c in ("person_id", "season", "game_id", "elapsed", "kind", "team")
                     if c in a.columns]  # fmt: skip
            a, b = a.sort(order), b.sort(order)
            record(f"second export, {name} identical", a.equals(b), a.equals(b))
        for path in sorted((config.ARTIFACT_DIR / "models").iterdir()):
            twin = (other / "models" / path.name).read_bytes()
            same = path.read_bytes() == twin
            if not same and path.suffix == ".json":  # threaded BLAS: compare numerically
                x, y = json.loads(path.read_text()), json.loads(twin)
                same = x.keys() == y.keys() and all(
                    np.allclose(x[k], y[k], rtol=1e-7) if k in ("coef", "mean", "scale", "platt")
                    else x[k] == y[k] or np.isclose(x[k], y[k], rtol=1e-7) for k in x
                )  # fmt: skip
            if path.suffix == ".txt":  # the thread count is recorded but changes nothing
                trees = [
                    [x for x in blob.splitlines() if not x.startswith(b"[num_threads:")]
                    for blob in (path.read_bytes(), twin)
                ]
                same = trees[0] == trees[1]
            record(f"second export, {path.name} matches", same, same)

    manifest = export.check_manifest()
    record("manifest: files hashed", len(manifest["sha256"]), True)
    record("manifest: built with", manifest["built_with"], True)


if __name__ == "__main__":
    main()
    path = config.REPORT_DIR / "verification/artifacts.json"
    path.write_text(json.dumps({"checks": REPORT, "failures": FAILURES}, indent=1) + "\n")
    sys.exit(bool(FAILURES))
