"""Read-only prediction API. Interactive docs are served at /docs.

Every probability carries a `kind`:
    backtest   out-of-sample: the model was trained only on earlier seasons;
               ejection levels are also updated from earlier game dates
    scenario   a hypothetical the caller described; not a scheduled game

There is no "live" kind. No live schedule, roster, injury or referee feed is
connected, so the API never presents a number as a forecast of a real upcoming
game.
"""

from __future__ import annotations

import json
import os
import unicodedata
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import polars as pl
from fastapi import APIRouter, FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import __version__, config
from .export import ALL_TARGETS, ServedModel, check_manifest
from .features import add_ingame_interactions, finish

PregameTarget = Literal["ejection", "technical", "flagrant"]
Target = Literal["ejection", "technical", "flagrant", "ejection_rest_of_game"]

DISCLAIMER = (
    "Retrospective statistical estimates, not live forecasts. Ejections are rare "
    "(about 1 in 380 player-games), so even the highest-risk player-games usually end "
    "without one. Not affiliated with or endorsed by the NBA."
)

FEATURE_LABELS = {
    "is_home": "Home court", "playoffs": "Playoff game", "season_day": "Point in the season",
    "rest_days": "Days of rest", "b2b": "Back-to-back",
    "log_mu_ej": "League ejection rate", "log_mu_tech": "League technical rate",
    "log_mu_flag": "League flagrant rate",
    "log_games_prior": "Career games played", "log_eb_ej": "Career ejection rate",
    "log_eb_tech": "Career technical rate", "log_eb_flag": "Career flagrant rate",
    "log_recent_ej": "Recent ejection rate", "log_recent_tech": "Recent technical rate",
    "log_recent_flag": "Recent flagrant rate", "recent_fouls": "Recent fouls per game",
    "recent_involvement": "Recent on-ball involvement", "season_techs": "Technicals this season",
    "techs_last10": "Technicals in last 10 games", "log_since_tech": "Games since last technical",
    "log_since_ej": "Games since last ejection", "team_techs_recent": "Team technicals per game",
    "opp_draws_techs_recent": "Technicals drawn by opponent",
    "h2h_tech_excess": "Technicals vs this opponent",
    "last_meeting_techs": "Technicals in last meeting",
    "meetings_this_season": "Meetings this season",
    "minute": "Game clock", "g_techs": "Technicals so far", "g_flagrants": "Flagrants so far",
    "g_fouls": "Personal fouls so far", "g_involvement": "Involvement so far",
    "g_margin": "Score margin", "g_abs_margin": "Size of the lead",
    "g_since_discipline": "Time since last technical or flagrant",
    "s_techs": "Teammates' technicals", "s_flagrants": "Teammates' flagrants",
    "s_ejections": "Teammates ejected", "s_fouls": "Team fouls",
    "o_techs": "Opponents' technicals", "o_flagrants": "Opponents' flagrants",
    "o_ejections": "Opponents ejected", "o_fouls": "Opponent team fouls",
    "log_remaining": "Time remaining", "tech_x_remaining": "Technical, with time remaining",
    "tech_x_eb": "Technical, for a technical-prone player",
    "tech_x_abs_margin": "Technical in a lopsided game",
}  # fmt: skip


# --------------------------------------------------------------------------
# Store
# --------------------------------------------------------------------------
def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


class Store:
    def __init__(self) -> None:
        tables = config.ARTIFACT_DIR / "tables"
        if not tables.exists():
            raise RuntimeError(f"No artifacts in {config.ARTIFACT_DIR}. Run `ejection-lab export`.")
        # Hash and verify the frozen package before parsing large serving tables.
        self.manifest = check_manifest()
        read = lambda n: pl.read_parquet(tables / f"{n}.parquet")  # noqa: E731
        self.games, self.timelines = read("player_games"), read("timelines")
        self.events, self.seasons = read("events"), read("player_seasons")
        self.player_state, self.team_state = read("player_state"), read("team_state")
        self.players = read("players").with_columns(
            pl.col("name").map_elements(_fold, return_dtype=pl.String).alias("search")
        )
        reports = config.REPORT_DIR
        self.metrics = {
            t: json.loads((reports / "metrics" / f"{t}.json").read_text()) for t in ALL_TARGETS
        }
        self.quality = json.loads((reports / "data_quality.json").read_text())
        self.models = {t: ServedModel.load(t) for t in ALL_TARGETS}

    def player(self, player_id: int) -> dict:
        row = self.players.filter(pl.col("person_id") == player_id)
        if not row.height:
            raise HTTPException(404, f"Unknown player id {player_id}")
        return row.row(0, named=True)


@lru_cache(maxsize=1)
def store() -> Store:
    return Store()


# --------------------------------------------------------------------------
# Schemas
# --------------------------------------------------------------------------
class PlayerSummary(BaseModel):
    player_id: int
    name: str
    team: str = Field(description="Most recent team in the data")
    first_season: int = Field(description="Starting year; 1996 may mean earlier (data begins then)")
    last_season: int
    games: int
    ejections: int
    technicals: int = Field(description="Unsportsmanlike technicals only")
    flagrants: int
    unverified_labels: int = Field(
        description="Games where fouls imply an ejection but none was recorded"
    )
    history_truncated: bool = Field(description="Career may predate the first season in the data")


class RateEstimate(BaseModel):
    raw: float
    shrunk: float = Field(description="Beta-binomial posterior mean, pulled toward the league rate")
    ci95: tuple[float, float] = Field(description="95% credible interval for the shrunk rate")


class SeasonLine(BaseModel):
    season: int
    team: str
    games: int
    ejections: int
    technicals: int
    flagrants: int


class PlayerDetail(PlayerSummary):
    ejection_rate: RateEstimate
    seasons: list[SeasonLine]
    backtest_seasons: tuple[int, int] | None
    scenario_available: bool = Field(description="Player appeared in the latest season")


class GameRisk(BaseModel):
    game_id: int
    season: int
    date: str
    team: str
    opponent: str
    is_home: bool
    playoffs: bool
    kind: Literal["backtest"] = "backtest"
    p_ejection: float
    p_baseline: float = Field(description="Shrunken historical-frequency baseline")
    p_technical: float
    p_flagrant: float
    technicals: int
    flagrants: int
    ejected: bool
    label_status: Literal["recorded", "unverified"]


class TimelinePoint(BaseModel):
    minute: int
    p: float


class TimelineEvent(BaseModel):
    minute: float
    kind: str


class GameTimeline(BaseModel):
    player_id: int
    game: GameRisk
    points: list[TimelinePoint] = Field(
        description="P(ejected in the rest of the game) using only events before each minute"
    )
    events: list[TimelineEvent]


class Contribution(BaseModel):
    feature: str
    label: str
    value: float
    odds_multiplier: float = Field(description="Effect on the odds relative to an average row")


class ScenarioResult(BaseModel):
    kind: Literal["scenario"] = "scenario"
    target: str
    probability: float
    league_rate: float
    relative_risk: float
    data_through: str
    contributions: list[Contribution]
    note: str


class PregameScenario(BaseModel):
    player_id: int
    target: PregameTarget = "ejection"
    opponent: str | None = Field(None, description="Team abbreviation, e.g. BOS")
    is_home: bool = True
    playoffs: bool = False
    rest_days: int = Field(2, ge=1, le=10)
    season_day: int = Field(60, ge=0, le=250, description="Days since opening night")
    season_techs: int = Field(0, ge=0, le=20, description="Technicals so far this season")


class InGameScenario(BaseModel):
    player_id: int
    minute: Literal[6, 12, 18, 24, 30, 36, 42] = 24
    technicals: int = Field(0, ge=0, le=1, description="A second technical is an ejection")
    flagrants: int = Field(0, ge=0, le=1)
    fouls: int = Field(1, ge=0, le=6)
    margin: int = Field(0, ge=-60, le=60, description="Player's team minus opponent")
    minutes_since_discipline: float | None = Field(None, ge=0, le=48)
    teammate_technicals: int = Field(0, ge=0, le=4)
    opponent_technicals: int = Field(0, ge=0, le=4)
    is_home: bool = True
    playoffs: bool = False


# --------------------------------------------------------------------------
# Routes
# --------------------------------------------------------------------------
router = APIRouter(prefix="/api/v1")


def _summary(row: dict) -> dict:
    return {
        "player_id": row["person_id"],
        "history_truncated": row["first_season"] == config.FIRST_SEASON,
        **{k: row[k] for k in PlayerSummary.model_fields if k in row},
    }


def _game(row: dict) -> GameRisk:
    return GameRisk(
        game_id=row["game_id"], season=row["season"], date=str(row["date"]), team=row["team"],
        opponent=row["opp"], is_home=row["is_home"], playoffs=row["playoffs"],
        p_ejection=row["p_ejection"], p_baseline=row["p_baseline"],
        p_technical=row["p_technical"], p_flagrant=row["p_flagrant"], technicals=row["techs"],
        flagrants=row["flagrant1"] + row["flagrant2"], ejected=row["ejected"],
        label_status=row["label_status"],
    )  # fmt: skip


@router.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok", "version": __version__, "games": store().quality["totals"]["games"]}


@router.get("/meta", tags=["meta"])
def meta() -> dict:
    """Data window, splits, served models and disclaimer."""
    s = store()
    return {
        "version": __version__,
        "live_forecasts": False,
        "disclaimer": DISCLAIMER,
        "data": s.quality["totals"],
        "splits": {
            "train": [min(config.TRAIN_SEASONS), max(config.TRAIN_SEASONS)],
            "validation": [min(config.VALID_SEASONS), max(config.VALID_SEASONS)],
            "test": [min(config.TEST_SEASONS), max(config.TEST_SEASONS)],
        },
        "served_models": {
            t: {
                "backtest": m["served_model"],
                "scenario": s.models[t].spec["family"],
                "reference": m["reference_model"],
                "verdict": m["verdict"],
            }
            for t, m in s.metrics.items()
        },
        "spotlight_players": [
            {"player_id": k, "name": v} for k, v in config.SPOTLIGHT_PLAYERS.items()
        ],
        "teams": s.team_state["team"].sort().to_list(),
        "artifacts": {
            k: s.manifest[k] for k in ("package_version", "built_with", "seasons", "test_seasons")
        },
        "source": {
            "repository": config.UPSTREAM_REPO, "commit": config.UPSTREAM_COMMIT,
            "license": config.UPSTREAM_LICENSE,
        },
    }  # fmt: skip


@router.get("/players", tags=["players"])
def search_players(
    q: Annotated[str, Query(max_length=60, description="Accent-insensitive name search")] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    sort: Literal["games", "ejections", "technicals"] = "games",
) -> list[PlayerSummary]:
    frame = store().players
    for token in _fold(q).split():
        frame = frame.filter(pl.col("search").str.contains(token, literal=True))
    frame = frame.sort(sort, descending=True).head(limit)
    return [PlayerSummary(**_summary(r)) for r in frame.iter_rows(named=True)]


@router.get("/players/{player_id}", tags=["players"])
def get_player(player_id: int) -> PlayerDetail:
    s = store()
    row = s.player(player_id)
    seasons = s.seasons.filter(pl.col("person_id") == player_id).sort("season")
    scored = s.games.filter(pl.col("person_id") == player_id)["season"]
    return PlayerDetail(
        **_summary(row),
        ejection_rate=RateEstimate(
            raw=row["ejections"] / row["games"],
            shrunk=row["rate_shrunk"],
            ci95=(row["rate_lo"], row["rate_hi"]),
        ),
        seasons=[
            SeasonLine(**{k: r[k] for k in SeasonLine.model_fields})
            for r in seasons.iter_rows(named=True)
        ],
        backtest_seasons=(scored.min(), scored.max()) if len(scored) else None,
        scenario_available=bool(s.player_state.filter(pl.col("person_id") == player_id).height),
    )


@router.get("/players/{player_id}/games", tags=["predictions"])
def player_games(
    player_id: int,
    season: Annotated[
        int | None, Query(description="Starting year; default: latest scored")
    ] = None,
) -> list[GameRisk]:
    """Pregame out-of-sample predictions next to what actually happened."""
    s = store()
    s.player(player_id)
    games = s.games.filter(pl.col("person_id") == player_id)
    if not games.height:
        return []
    season = games["season"].max() if season is None else season
    games = games.filter(pl.col("season") == season).sort("date")
    return [_game(r) for r in games.iter_rows(named=True)]


@router.get("/players/{player_id}/games/{game_id}/timeline", tags=["predictions"])
def game_timeline(player_id: int, game_id: int) -> GameTimeline:
    """In-game risk at fixed checkpoints, with the events that moved it."""
    s = store()
    match = (pl.col("person_id") == player_id) & (pl.col("game_id") == game_id)
    game = s.games.filter(match)
    if not game.height:
        raise HTTPException(404, "No scored game for this player and game id")
    line = s.timelines.filter(match)
    points = []
    if line.height:
        r = line.row(0, named=True)
        points = [TimelinePoint(minute=m, p=p) for m, p in zip(r["minute"], r["p"], strict=True)]
    events = [
        TimelineEvent(minute=round(e["elapsed"] / 60, 2), kind=e["kind"])
        # An ejection logged at the same clock time as its technicals comes last.
        for e in s.events.filter(match)
        .sort("elapsed", pl.col("kind") == "ejection", maintain_order=True)
        .iter_rows(named=True)
    ]
    return GameTimeline(
        player_id=player_id, game=_game(game.row(0, named=True)), points=points, events=events
    )


@router.get("/compare", tags=["players"])
def compare(
    ids: Annotated[list[int], Query(min_length=2, max_length=6)],
) -> list[PlayerDetail]:
    return [get_player(i) for i in dict.fromkeys(ids)]


@router.get("/backtest/{target}", tags=["evaluation"])
def backtest_report(target: Target) -> dict:
    """The complete metrics report behind the served model."""
    return store().metrics[target]


@router.get("/backtest/{target}/top", tags=["evaluation"])
def top_predictions(
    target: PregameTarget = "ejection",
    season: int = config.LAST_SEASON,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> list[dict]:
    """Highest-risk player-games of a season and whether they came true."""
    s = store()
    top = (
        s.games.filter(pl.col("season") == season)
        .sort(f"p_{target}", descending=True)
        .head(limit)
        .join(s.players.select("person_id", "name"), on="person_id")
        .sort(f"p_{target}", descending=True)
    )
    return [
        {"player_id": r["person_id"], "name": r["name"], **_game(r).model_dump()}
        for r in top.iter_rows(named=True)
    ]


@router.get("/data-quality", tags=["evaluation"])
def data_quality() -> dict:
    """Coverage per season, unverified labels, exclusions and feed agreement."""
    return store().quality


def _state_row(player_id: int, team_opponent: str | None = None) -> pl.DataFrame:
    s = store()
    s.player(player_id)
    row = s.player_state.filter(pl.col("person_id") == player_id)
    if not row.height:
        raise HTTPException(
            409,
            f"Player did not appear in {config.season_label(config.LAST_SEASON)}; "
            "scenarios need a current history. Backtests are still available.",
        )
    team = s.team_state.filter(pl.col("team") == row["team"].item())
    draws = None
    if team_opponent is not None:
        opp = s.team_state.filter(pl.col("team") == team_opponent.upper())
        if not opp.height:
            raise HTTPException(422, f"Unknown team {team_opponent!r}")
        draws = opp["draws_techs_recent"].item()
    return row.with_columns(
        team_techs_recent=pl.lit(team["team_techs_recent"].item() if team.height else None),
        opp_draws_techs_recent=pl.lit(draws, dtype=pl.Float64),
        # Neutral: the scenario does not claim to know the season series.
        h2h_techs=pl.lit(0), h2h_games=pl.lit(0),
        last_meeting_techs=pl.lit(0), meetings_this_season=pl.lit(0),
    )  # fmt: skip


def _score(target: str, rows: pl.DataFrame, league_rate: float, note: str) -> ScenarioResult:
    model = store().models[target]
    p, contrib = model.explain(rows)
    order = np.argsort(-np.abs(contrib[0]))[:8]
    return ScenarioResult(
        target=target,
        probability=float(p[0]),
        league_rate=league_rate,
        relative_risk=float(p[0]) / league_rate,
        data_through=store().quality["totals"]["last_date"],
        contributions=[
            Contribution(
                feature=model.features[i],
                label=FEATURE_LABELS.get(model.features[i], model.features[i]),
                value=float(rows[model.features[i]][0]),
                odds_multiplier=float(np.exp(contrib[0][i])),
            )
            for i in order
        ],
        note=note,
    )


NOTE = (
    "Hypothetical scenario scored with player history through the last game in the data. "
    "Assumes the player appears in the game."
)


@router.post("/scenario/pregame", tags=["scenarios"])
def pregame_scenario(body: PregameScenario) -> ScenarioResult:
    """What-if pregame probability for a player active in the latest season."""
    rows = finish(
        _state_row(body.player_id, body.opponent).with_columns(
            is_home=pl.lit(body.is_home), playoffs=pl.lit(body.playoffs),
            rest_days=pl.lit(body.rest_days), season_day=pl.lit(body.season_day),
            season_techs=pl.lit(body.season_techs),
        )
    )  # fmt: skip
    mu = {"ejection": "mu_ej", "technical": "mu_tech", "flagrant": "mu_flag"}[body.target]
    return _score(body.target, rows, rows[mu].item(), NOTE)


@router.post("/scenario/in-game", tags=["scenarios"])
def ingame_scenario(body: InGameScenario) -> ScenarioResult:
    """What-if probability of ejection in the rest of a game."""
    if (body.technicals or body.flagrants) and body.minutes_since_discipline is None:
        since = body.minute / 2
    else:
        since = body.minutes_since_discipline
    if since is not None and since > body.minute:
        raise HTTPException(422, "minutes_since_discipline exceeds the game clock")
    rows = finish(
        _state_row(body.player_id).with_columns(
            is_home=pl.lit(body.is_home), playoffs=pl.lit(body.playoffs),
            rest_days=pl.lit(2), season_day=pl.lit(60), season_techs=pl.lit(0),
        )
    )  # fmt: skip
    share = body.minute / 48
    rows = add_ingame_interactions(
        rows.with_columns(
            minute=pl.lit(body.minute), g_techs=pl.lit(body.technicals),
            g_flagrants=pl.lit(body.flagrants), g_fouls=pl.lit(body.fouls),
            # Unspecified state is set to its typical value at this minute.
            g_involvement=pl.col("recent_involvement") * share,
            g_margin=pl.lit(body.margin),
            g_since_discipline=pl.lit(since if since is not None else body.minute + 1 / 60),
            s_techs=pl.lit(body.teammate_technicals), s_flagrants=pl.lit(0),
            s_ejections=pl.lit(0), s_fouls=pl.lit(20 * share),
            o_techs=pl.lit(body.opponent_technicals), o_flagrants=pl.lit(0),
            o_ejections=pl.lit(0), o_fouls=pl.lit(20 * share),
        )
    )  # fmt: skip
    minute = next(
        m for m in store().metrics[config.INGAME_TARGET]["by_minute"] if m["minute"] == body.minute
    )
    return _score(config.INGAME_TARGET, rows, minute["state_frequency"]["base_rate"], NOTE)


@asynccontextmanager
async def _load_first(app: FastAPI):
    store()  # mismatched artifacts stop the process here, before any request is served
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="NBA Ejection Lab API",
        version=__version__,
        description=__doc__ + "\n\n" + DISCLAIMER,
        lifespan=_load_first,
    )
    origins = os.environ.get("EJECTION_LAB_CORS_ORIGINS", "http://localhost:5173")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.include_router(router)
    static = os.environ.get("EJECTION_LAB_STATIC")
    if static and Path(static).is_dir():
        app.mount("/", StaticFiles(directory=static, html=True), name="frontend")
    return app


app = create_app()
