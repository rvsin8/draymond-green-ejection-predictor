"""Command line entry point: `ejection-lab <step>`.

fetch      download the pinned upstream archives and verify checksums
build      parse, validate and write processed tables + data-quality report
features   write pregame and in-game feature tables
tune       choose hyperparameters on the validation seasons
backtest   rolling-origin + frozen-split predictions
evaluate   metrics report
export     serving artifacts for the API
all        every step in order
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import polars as pl

from . import config

ALL_TARGETS = (*config.PREGAME_TARGETS, config.INGAME_TARGET)
PROCESSED = config.DATA_DIR / "processed"
PREDICTIONS = config.DATA_DIR / "predictions"


def _feature_path(target: str) -> Path:
    return PROCESSED / ("ingame" if target == config.INGAME_TARGET else "pregame")


def _parquet(name: str) -> pl.DataFrame:
    return pl.read_parquet(PROCESSED / f"{name}.parquet")


def _write_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1, default=str) + "\n")


def fetch(args) -> None:
    from . import sources

    root = sources.fetch(args.source_dir)
    if args.update_manifest or not config.MANIFEST_PATH.exists():
        sources.write_manifest(root)
    sources.verify_manifest(root)
    print(f"{len(sources.required_files())} archives verified in {root}")


def build(args) -> None:
    from . import dataset, sources, validate

    root = args.source_dir or sources.raw_dir()
    tables = dataset.build(root)
    meta = json.loads((PROCESSED / "build_meta.json").read_text())
    report = validate.validate(tables, meta)
    _write_json(config.REPORT_DIR / "data_quality.json", report)
    print(json.dumps(report["totals"], indent=1))


def features(args) -> None:
    from .features import build_ingame, build_pregame

    pregame = build_pregame(_parquet("player_games"))
    pregame.write_parquet(PROCESSED / "pregame.parquet")
    build_ingame(_parquet("snapshots"), pregame).write_parquet(PROCESSED / "ingame.parquet")


def tune(args) -> None:
    from . import tune as tuning

    for target in args.target:
        tuning.run(pl.read_parquet(f"{_feature_path(target)}.parquet"), target)


def backtest(args) -> None:
    from . import backtest as bt

    PREDICTIONS.mkdir(parents=True, exist_ok=True)
    for target in args.target:
        path = Path(f"{_feature_path(target)}.parquet")
        # The in-game table is ~6x larger; fewer workers keep memory in check.
        workers = 2 if target == config.INGAME_TARGET else args.workers
        bt.rolling(path, target, workers).write_parquet(PREDICTIONS / f"{target}.parquet")
        bt.frozen(path, target).write_parquet(PREDICTIONS / f"{target}_frozen.parquet")


def _predictions(target: str) -> pl.DataFrame:
    from .calibration import add_daily

    return add_daily(pl.read_parquet(PREDICTIONS / f"{target}.parquet"), target)


def evaluate(args) -> None:
    from .evaluate import evaluate as run

    history = _parquet("pregame").select("game_id", "person_id", "games_prior")
    for target in args.target:
        report = run(
            _predictions(target),
            target,
            pl.read_parquet(PREDICTIONS / f"{target}_frozen.parquet"),
            None if target == config.INGAME_TARGET else history,
        )
        _write_json(config.REPORT_DIR / "metrics" / f"{target}.json", report)
    from .report import write_markdown

    write_markdown()


def export(args) -> None:
    from . import export as ex

    reports = {
        t: json.loads((config.REPORT_DIR / "metrics" / f"{t}.json").read_text())
        for t in ALL_TARGETS
    }
    preds = {t: _predictions(t) for t in ALL_TARGETS}
    ex.export(
        {n: _parquet(n) for n in ("player_games", "players", "discipline_events")}, preds, reports
    )
    for t in ALL_TARGETS:
        rows = pl.read_parquet(f"{_feature_path(t)}.parquet")
        ex.export_scenario_model(rows, preds[t], reports[t])
    ex.write_manifest()


STEPS = {
    "fetch": fetch, "build": build, "features": features, "tune": tune,
    "backtest": backtest, "evaluate": evaluate, "export": export,
}  # fmt: skip


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="ejection-lab", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("step", choices=[*STEPS, "all"])
    parser.add_argument("--source-dir", type=Path, help="existing clone of shufinskiy/nba_data")
    parser.add_argument("--target", nargs="+", choices=ALL_TARGETS, default=list(ALL_TARGETS))
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument(
        "--update-manifest", action="store_true", help="accept new upstream checksums"
    )
    args = parser.parse_args(argv)
    for name in STEPS if args.step == "all" else [args.step]:
        start = time.time()
        STEPS[name](args)
        print(f"[{name}] {time.time() - start:.1f}s", flush=True)


if __name__ == "__main__":
    main()
