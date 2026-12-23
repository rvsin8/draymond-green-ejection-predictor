"""Data validation. Hard failures abort the build; soft findings are reported."""

from __future__ import annotations

import polars as pl

from . import config


class DataValidationError(RuntimeError):
    pass


def validate(tables: dict[str, pl.DataFrame], meta: dict) -> dict:
    """Return a coverage/quality report, raising if any invariant is broken."""
    pg, games, snaps = tables["player_games"], tables["games"], tables["snapshots"]
    errors: list[str] = []

    def check(condition: bool, message: str) -> None:
        if not condition:
            errors.append(message)

    key = ["game_id", "person_id"]
    check(pg.select(pl.struct(key).n_unique()).item() == pg.height, "duplicate player-games")
    check(games["game_id"].n_unique() == games.height, "duplicate games")
    check(
        pg.select(pl.struct("person_id", "date").n_unique()).item() == pg.height,
        "a player appears in two games on one date",
    )
    for col in ("date", "team_id", "opp_id", "person_id", "ejected"):
        check(pg[col].null_count() == 0, f"nulls in player_games.{col}")
    check((pg["team_id"] != pg["opp_id"]).all(), "team equals opponent")
    check(pg.filter(pl.col("techs") > 3).height == 0, "more than three technicals in a game")
    check(
        pg.filter(pl.col("ejected") != pl.col("ejected_at").is_not_null()).height == 0,
        "ejected flag disagrees with ejection time",
    )
    # Season window: Oct-Jun, except the COVID-delayed 2019-20 finish.
    window = games.with_columns(offset=pl.col("date").dt.year() - pl.col("season"))
    check(window["offset"].is_in([0, 1]).all(), "game date outside its season")
    check(
        snaps.filter(pl.col("g_techs") < 0).height == 0
        and snaps.filter(pl.col("s_techs") < 0).height == 0,
        "negative in-game counts",
    )

    per_season = _per_season(pg, tables["coverage"])
    for row in per_season.iter_rows(named=True):
        ratio = row["games"] / row["expected_games"] if row["expected_games"] else None
        if not row["playoffs"]:
            check(ratio is not None and ratio >= 0.98, f"{row['season']} coverage {ratio}")
            check(ratio is None or ratio <= 1.0, f"{row['season']} has more games than scheduled")
        check(18 <= row["players_per_game"] <= 26, f"{row['season']} players/game out of range")
        check(row["ejections"] > 0 or row["playoffs"], f"{row['season']} has no recorded ejections")
    for row in meta["feed_crosscheck"]:
        for c in ("ejected", "techs", "flagrant1", "flagrant2"):
            check(row[f"{c}_agree"] >= 0.999, f"v2/v3 disagree on {c} in {row['season']}")
        coverage = row["player_games_both"] / row["player_games_v2"]
        check(coverage >= 0.995, f"v3 recovers only {coverage:.1%} of {row['season']} rows")
    if errors:
        raise DataValidationError("; ".join(errors))

    return {
        "seasons": per_season.to_dicts(),
        "totals": {
            # Games with play-by-play; the schedule can hold a few without any.
            "games": pg["game_id"].n_unique(),
            "scheduled_games": int(per_season["expected_games"].sum()),
            "player_games": pg.height,
            "players": pg["person_id"].n_unique(),
            "ejections": int(pg["ejected"].sum()),
            "technicals": int(pg["techs"].sum()),
            "flagrants": int((pg["flagrant1"] + pg["flagrant2"]).sum()),
            "unverified_labels": int((pg["label_status"] == "unverified").sum()),
            "ejection_rate": float(pg["ejected"].mean()),
            "first_date": str(pg["date"].min()),
            "last_date": str(pg["date"].max()),
        },
        **meta,
    }


def _per_season(pg: pl.DataFrame, coverage: pl.DataFrame) -> pl.DataFrame:
    expected = pl.DataFrame(
        {
            "season": list(config.EXPECTED_REGULAR_GAMES),
            "expected": list(config.EXPECTED_REGULAR_GAMES.values()),
        }
    ).with_columns(playoffs=pl.lit(False))
    agg = pg.group_by("season", "playoffs").agg(
        games=pl.col("game_id").n_unique(),
        player_games=pl.len(),
        players_per_game=pl.len() / pl.col("game_id").n_unique(),
        ejections=pl.col("ejected").sum(),
        technicals=pl.col("techs").sum(),
        flagrants=(pl.col("flagrant1") + pl.col("flagrant2")).sum(),
        unverified_labels=(pl.col("label_status") == "unverified").sum(),
        implied_without_other_reason=(
            pl.col("ejected") & (pl.col("techs") < 2) & (pl.col("flagrant2") == 0)
        ).sum(),
    )
    # The playoff schedule length is not fixed, so the two feeds are compared
    # with each other instead of with a scheduled total.
    return (
        agg.join(coverage, on=["season", "playoffs"], how="left")
        .join(expected, on=["season", "playoffs"], how="left")
        .with_columns(
            expected_games=pl.coalesce(
                "expected", pl.max_horizontal("shot_games", "pbp_games").cast(pl.Int64)
            )
        )
        .drop("expected")
        .rename({"implied_without_other_reason": "ejections_other_reason"})
        .sort("season", "playoffs")
    )
