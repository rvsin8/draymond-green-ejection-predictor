"""Features available at prediction time.

Pregame rows may use only games on *earlier dates*. This is enforced
structurally: every history feature is a cumulative or decayed statistic
shifted by one game within a player (or team), and players and teams play at
most one game per date (checked in `validate`). League-level priors use
completed prior seasons only.

Referee assignments are deliberately absent. The feed names the calling
official on some fouls, which is only known after the foul, so using it pregame
would leak. The published pregame crew is not in the source.
"""

from __future__ import annotations

import polars as pl

HALF_LIFE_GAMES = 41  # half a season; fixed a priori, not tuned
PRIOR_GAMES = {"ej": 400, "tech": 40, "flag": 150}  # pseudo-games for feature shrinkage
LEAGUE_WINDOW = 3  # prior seasons used for league rates
LEAGUE_TEAM_TECHS = 0.4  # neutral value when a team has no history yet

CONTEXT_FEATURES = [
    "is_home", "playoffs", "season_day", "rest_days", "b2b",
    "log_mu_ej", "log_mu_tech", "log_mu_flag",
]  # fmt: skip
PLAYER_FEATURES = [
    "log_games_prior", "log_eb_ej", "log_eb_tech", "log_eb_flag",
    "log_recent_ej", "log_recent_tech", "log_recent_flag",
    "recent_fouls", "recent_involvement", "season_techs", "techs_last10",
    "log_since_tech", "log_since_ej",
]  # fmt: skip
MATCHUP_FEATURES = [
    "team_techs_recent", "opp_draws_techs_recent", "h2h_tech_excess",
    "last_meeting_techs", "meetings_this_season",
]  # fmt: skip
PREGAME_FEATURES = CONTEXT_FEATURES + PLAYER_FEATURES + MATCHUP_FEATURES

INGAME_STATE = [
    "minute", "g_techs", "g_flagrants", "g_fouls", "g_involvement", "g_margin",
    "g_abs_margin", "g_since_discipline", "s_techs", "s_flagrants", "s_ejections", "s_fouls",
    "o_techs", "o_flagrants", "o_ejections", "o_fouls",
]  # fmt: skip
# Interactions a linear model cannot represent on its own.
INGAME_INTERACTIONS = ["log_remaining", "tech_x_remaining", "tech_x_eb", "tech_x_abs_margin"]
INGAME_FEATURES = INGAME_STATE + INGAME_INTERACTIONS + PREGAME_FEATURES


def league_priors(pg: pl.DataFrame) -> pl.DataFrame:
    """Per-season league rates from the preceding LEAGUE_WINDOW seasons only."""
    totals = (
        pg.group_by("season")
        .agg(
            n=pl.len(),
            ej=pl.col("ejected").sum(),
            tech=(pl.col("techs") > 0).sum(),
            flag=((pl.col("flagrant1") + pl.col("flagrant2")) > 0).sum(),
        )
        .sort("season")
    )
    rows = []
    # One season past the end, so the final state can be scored too.
    for season in [*totals["season"].to_list(), totals["season"].max() + 1]:
        prior = totals.filter(pl.col("season").is_between(season - LEAGUE_WINDOW, season - 1))
        n = prior["n"].sum()
        rows.append(
            {"season": season}
            | {f"mu_{k}": (prior[k].sum() / n if n else None) for k in ("ej", "tech", "flag")}
        )
    return pl.DataFrame(rows, schema_overrides={f"mu_{k}": pl.Float64 for k in PRIOR_GAMES})


def _player_history(pg: pl.DataFrame) -> pl.DataFrame:
    """State *before* each row's game. Requires rows sorted by player and date."""
    p = "person_id"
    y = {"ej": pl.col("y_ejection"), "tech": pl.col("y_technical"), "flag": pl.col("y_flagrant")}
    decay = 0.5 ** (1 / HALF_LIFE_GAMES)
    pg = pg.with_columns(games_prior=pl.int_range(pl.len()).over(p))
    pg = pg.with_columns(
        **{f"k_{n}": (e.cum_sum() - e).over(p) for n, e in y.items()},
        **{
            f"d_{n}": e.cast(pl.Float64).ewm_mean(half_life=HALF_LIFE_GAMES).shift(1).over(p)
            for n, e in y.items()
        },
        recent_fouls=pl.col("fouls").cast(pl.Float64)
        .ewm_mean(half_life=HALF_LIFE_GAMES).shift(1).over(p),
        recent_involvement=pl.col("involvement").cast(pl.Float64)
        .ewm_mean(half_life=HALF_LIFE_GAMES).shift(1).over(p),
        decay_weight=(1 - decay ** pl.col("games_prior")) / (1 - decay),
        season_techs=(pl.col("techs").cum_sum() - pl.col("techs")).over(p, "season"),
        techs_last10=pl.col("techs").rolling_sum(10, min_samples=1).shift(1).over(p),
        rest_days=pl.col("date").diff().dt.total_days().over(p),
        last_tech_game=pl.when(y["tech"] > 0).then("games_prior").shift(1).forward_fill().over(p),
        last_ej_game=pl.when(y["ej"] > 0).then("games_prior").shift(1).forward_fill().over(p),
    )  # fmt: skip
    return pg


def _team_history(pg: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """Team form and head-to-head context before each game."""
    team = (
        pg.group_by("game_id", "date", "season", "team_id", "opp_id")
        .agg(techs=pl.col("techs").sum())
        .sort("team_id", "date")
    )
    opp = team.select("game_id", opp_id="team_id", opp_techs="techs")
    team = team.join(opp, on=["game_id", "opp_id"], how="left").sort("team_id", "date")
    ewm = lambda c: pl.col(c).cast(pl.Float64).ewm_mean(half_life=20).shift(1).over("team_id")  # noqa: E731
    team = team.with_columns(
        team_techs_recent=ewm("techs"),
        draws_techs_recent=ewm("opp_techs"),
        meetings_this_season=pl.int_range(pl.len()).over("season", "team_id", "opp_id"),
        last_meeting_techs=(pl.col("techs") + pl.col("opp_techs"))
        .shift(1)
        .over("season", "team_id", "opp_id"),
    )
    own = team.select(
        "game_id", "team_id", "team_techs_recent", "meetings_this_season", "last_meeting_techs"
    )
    drawn = team.select("game_id", opp_id="team_id", opp_draws_techs_recent="draws_techs_recent")
    return own, drawn


def add_targets(pg: pl.DataFrame) -> pl.DataFrame:
    return pg.with_columns(
        y_ejection=pl.col("ejected").cast(pl.Int32),
        y_technical=(pl.col("techs") > 0).cast(pl.Int32),
        y_flagrant=((pl.col("flagrant1") + pl.col("flagrant2")) > 0).cast(pl.Int32),
    )


def finish(rows: pl.DataFrame) -> pl.DataFrame:
    """Combine raw history columns into model features.

    Shared by training and by the API's scenario endpoint so the two cannot
    drift apart.
    """
    pseudo = PRIOR_GAMES
    since = lambda c: (pl.col("games_prior") - pl.col(c)).fill_null(400).clip(1, 400).log()  # noqa: E731
    out = rows.with_columns(
        **{
            f"log_eb_{n}": (
                (pl.col(f"k_{n}") + m * pl.col(f"mu_{n}")) / (pl.col("games_prior") + m)
            ).log()
            for n, m in pseudo.items()
        },
        **{
            f"log_recent_{n}": (
                (pl.col(f"d_{n}").fill_null(0) * pl.col("decay_weight") + m * pl.col(f"mu_{n}"))
                / (pl.col("decay_weight") + m)
            ).log()
            for n, m in pseudo.items()
        },
        **{f"log_mu_{n}": pl.col(f"mu_{n}").log() for n in pseudo},
        log_games_prior=(pl.col("games_prior") + 1).log(),
        log_since_tech=since("last_tech_game"),
        log_since_ej=since("last_ej_game"),
        recent_fouls=pl.col("recent_fouls").fill_null(2.0),
        recent_involvement=pl.col("recent_involvement").fill_null(5.0),
        techs_last10=pl.col("techs_last10").fill_null(0),
        b2b=(pl.col("rest_days") == 1).fill_null(False),
        rest_days=pl.col("rest_days").fill_null(10).clip(1, 10),
        team_techs_recent=pl.col("team_techs_recent").fill_null(LEAGUE_TEAM_TECHS),
        opp_draws_techs_recent=pl.col("opp_draws_techs_recent").fill_null(LEAGUE_TEAM_TECHS),
        last_meeting_techs=pl.col("last_meeting_techs").fill_null(0),
        meetings_this_season=pl.col("meetings_this_season").fill_null(0).clip(0, 7),
    )
    # Technicals against this opponent beyond what the player's own rate implies.
    out = out.with_columns(
        h2h_tech_excess=(
            (pl.col("h2h_techs") - pl.col("h2h_games") * pl.col("log_eb_tech").exp())
            / (pl.col("h2h_games") + 20)
        ).fill_null(0)
    )
    return out.with_columns(pl.col(PREGAME_FEATURES).cast(pl.Float32))


def build_pregame(pg: pl.DataFrame) -> pl.DataFrame:
    pg = add_targets(pg).sort("person_id", "date")
    own, drawn = _team_history(pg)
    rows = (
        _player_history(pg)
        .with_columns(
            h2h_techs=(pl.col("y_technical").cum_sum() - pl.col("y_technical")).over(
                "person_id", "opp_id"
            ),
            h2h_games=pl.int_range(pl.len()).over("person_id", "opp_id"),
            season_day=(pl.col("date") - pl.col("date").min().over("season")).dt.total_days(),
        )
        .join(league_priors(pg), on="season", how="left")
        .join(own, on=["game_id", "team_id"], how="left")
        .join(drawn, on=["game_id", "opp_id"], how="left")
    )
    return finish(rows).sort("date", "game_id", "person_id")


def add_ingame_interactions(rows: pl.DataFrame) -> pl.DataFrame:
    remaining = (48 - pl.col("minute")) / 48
    has_tech = (pl.col("g_techs") > 0).cast(pl.Float32)
    return rows.with_columns(
        g_abs_margin=pl.col("g_margin").abs(),
        log_remaining=remaining.log(),
        tech_x_remaining=has_tech * remaining,
        tech_x_eb=has_tech * pl.col("log_eb_tech"),
        tech_x_abs_margin=has_tech * pl.col("g_margin").abs(),
    ).with_columns(pl.col(INGAME_STATE + INGAME_INTERACTIONS).cast(pl.Float32))


def build_ingame(snapshots: pl.DataFrame, pregame: pl.DataFrame) -> pl.DataFrame:
    keep = ["game_id", "person_id", "date", "playoffs", "label_status", "mu_ej"]
    cols = list(dict.fromkeys(keep + PREGAME_FEATURES))
    return add_ingame_interactions(
        snapshots.join(pregame.select(cols), on=["game_id", "person_id"], how="inner")
    ).with_columns(y_ejection_rest_of_game=pl.col("y_rest").cast(pl.Int32))


def eligible(rows: pl.DataFrame, seasons) -> pl.DataFrame:
    """Rows usable for fitting or scoring: verified label, right seasons."""
    return rows.filter(
        pl.col("season").is_in(list(seasons)) & (pl.col("label_status") == "recorded")
    )
