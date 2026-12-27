"""Adapters from raw stats.nba.com play-by-play to one canonical event table.

Canonical event columns
    game_id, period, elapsed (seconds since tip), kind, person_id, role,
    side ('home'/'away'/None), name, on_court (evidence the player was in the
    game), involvement (box-score event), margin (home - away, or null)

`kind` separates technicals that count toward automatic ejection from
administrative ones, because only the former carry disciplinary signal:

    tech        unsportsmanlike technical (T.FOUL, double technical, taunting)
    tech_other  hanging, delay, defensive three seconds, flopping, bench, ...
"""

from __future__ import annotations

import tarfile
from pathlib import Path

import polars as pl

# v2 EVENTMSGACTIONTYPE for EVENTMSGTYPE == 6 (foul)
V2_TECH = [11, 16, 19]  # technical, double technical, taunting
V2_TECH_OTHER = [12, 13, 17, 18, 25, 30, 32, 33]
V2_FLAGRANT1, V2_FLAGRANT2 = 14, 15
V2_NO_EJECTION = 0

# v2 PERSONnTYPE codes for individual players
V2_HOME_PLAYER, V2_AWAY_PLAYER = 4, 5

V3_TECH = ["Technical", "Double Technical", "Taunting Technical"]
SUB_IN = r"^SUB: (.+) FOR "
V3_INVOLVEMENT = ["Made Shot", "Missed Shot", "Rebound", "Free Throw", "Turnover"]

EVENT_SCHEMA = {
    "game_id": pl.Int64,
    "period": pl.Int16,
    "elapsed": pl.Float64,
    "kind": pl.String,
    "person_id": pl.Int64,
    "role": pl.String,
    "side": pl.String,
    "name": pl.String,
    "on_court": pl.Boolean,
    "involvement": pl.Boolean,
    "margin": pl.Int32,
}


def read_archive(path: Path, columns: list[str] | None = None) -> pl.DataFrame:
    """Read the single CSV inside a .tar.xz without extracting it to disk."""
    with tarfile.open(path) as tar:
        member = next(m for m in tar.getmembers() if m.name.endswith(".csv"))
        data = tar.extractfile(member).read()
    return pl.read_csv(data, infer_schema_length=0, columns=columns)


def elapsed_seconds(period: pl.Expr, clock_remaining: pl.Expr) -> pl.Expr:
    """Seconds since tip-off. Regulation periods are 720 s, overtimes 300 s."""
    start = pl.when(period <= 4).then((period - 1) * 720).otherwise(2880 + (period - 5) * 300)
    length = pl.when(period <= 4).then(720).otherwise(300)
    return (start + length - clock_remaining).cast(pl.Float64)


def _blank_to_null(expr: pl.Expr) -> pl.Expr:
    return pl.when(expr.str.strip_chars() == "").then(None).otherwise(expr)


def drop_placeholder_players(events: pl.DataFrame) -> pl.DataFrame:
    """1996-97 uses id 0 with a player role for unnamed participants.

    The rows keep their game-level information but stop counting as a player.
    """
    placeholder = (pl.col("role") == "player") & (pl.col("person_id").fill_null(0) <= 0)
    return events.with_columns(
        role=pl.when(placeholder).then(pl.lit("other")).otherwise("role"),
        on_court=pl.col("on_court") & ~placeholder,
        involvement=pl.col("involvement") & ~placeholder,
    )


# --------------------------------------------------------------------------
# v2: stats.nba.com playbyplayv2
# --------------------------------------------------------------------------
V2_COLUMNS = [
    "GAME_ID", "EVENTMSGTYPE", "EVENTMSGACTIONTYPE", "PERIOD", "PCTIMESTRING",
    "SCOREMARGIN",
    "PERSON1TYPE", "PLAYER1_ID", "PLAYER1_NAME",
    "PERSON2TYPE", "PLAYER2_ID", "PLAYER2_NAME",
    "PERSON3TYPE", "PLAYER3_ID", "PLAYER3_NAME",
]  # fmt: skip


def parse_v2(raw: pl.DataFrame) -> pl.DataFrame:
    ints = ["GAME_ID", "EVENTMSGTYPE", "EVENTMSGACTIONTYPE", "PERIOD"] + [
        f"{a}{i}{b}" for i in (1, 2, 3) for a, b in (("PERSON", "TYPE"), ("PLAYER", "_ID"))
    ]
    clock = pl.col("PCTIMESTRING").str.split(":")
    base = raw.select(V2_COLUMNS).with_columns(
        *[pl.col(c).cast(pl.Float64, strict=False).cast(pl.Int64) for c in ints],
        remaining=clock.list.get(0).cast(pl.Float64) * 60 + clock.list.get(1).cast(pl.Float64),
        margin=pl.when(pl.col("SCOREMARGIN") == "TIE")
        .then(0)
        .otherwise(pl.col("SCOREMARGIN").cast(pl.Float64, strict=False))
        .cast(pl.Int32),
    )
    etype, action = pl.col("EVENTMSGTYPE"), pl.col("EVENTMSGACTIONTYPE")
    base = base.with_columns(
        elapsed=elapsed_seconds(pl.col("PERIOD"), pl.col("remaining")),
        kind=pl.when((etype == 11) & (action == V2_NO_EJECTION))
        .then(pl.lit("no_ejection"))
        .when(etype == 11)
        .then(pl.lit("ejection"))
        .when((etype == 6) & action.is_in(V2_TECH))
        .then(pl.lit("tech"))
        .when((etype == 6) & action.is_in(V2_TECH_OTHER))
        .then(pl.lit("tech_other"))
        .when((etype == 6) & (action == V2_FLAGRANT1))
        .then(pl.lit("flagrant1"))
        .when((etype == 6) & (action == V2_FLAGRANT2))
        .then(pl.lit("flagrant2"))
        .when(etype == 6)
        .then(pl.lit("foul"))
        .otherwise(pl.lit("play")),
    )
    frames = []
    for i in (1, 2, 3):
        ptype = pl.col(f"PERSON{i}TYPE")
        part = base.select(
            pl.col("GAME_ID").alias("game_id"),
            pl.col("PERIOD").cast(pl.Int16).alias("period"),
            "elapsed",
            # Participants 2 and 3 are the fouled player, assister, blocker,
            # etc. They only share the *disciplinary* kind for a double
            # technical, where participant 2 is also penalised.
            kind=pl.col("kind")
            if i == 1
            else pl.when((i == 2) & (etype == 6) & (action == 16))
            .then(pl.lit("tech"))
            .otherwise(pl.lit("play")),
            person_id=pl.col(f"PLAYER{i}_ID"),
            role=pl.when(ptype.is_in([V2_HOME_PLAYER, V2_AWAY_PLAYER]))
            .then(pl.lit("player"))
            .when(ptype.is_in([6, 7]))
            .then(pl.lit("coach"))
            .otherwise(pl.lit("other")),
            side=pl.when(ptype.is_in([4, 2, 6]))
            .then(pl.lit("home"))
            .when(ptype.is_in([5, 3, 7]))
            .then(pl.lit("away")),
            name=_blank_to_null(pl.col(f"PLAYER{i}_NAME")),
            on_court=etype.is_in([1, 2, 3, 4, 5, 8, 10])
            | ((etype == 6) & ~action.is_in(V2_TECH + V2_TECH_OTHER)),
            involvement=(etype.is_in([1, 2, 3, 4, 5]) if i == 1 else pl.lit(False)),
            margin=pl.col("margin") if i == 1 else pl.lit(None, dtype=pl.Int32),
        )
        if i > 1:
            part = part.filter(pl.col("role") == "player")
        frames.append(part)
    return drop_placeholder_players(pl.concat(frames).cast(EVENT_SCHEMA))


# --------------------------------------------------------------------------
# v3: stats.nba.com playbyplayv3
# --------------------------------------------------------------------------
V3_COLUMNS = [
    "gameId", "clock", "period", "teamId", "personId", "playerName", "playerNameI",
    "scoreHome", "scoreAway", "location", "description", "actionType", "subType",
]  # fmt: skip


def fold_accents(expr: pl.Expr) -> pl.Expr:
    """`Dončić` -> `Doncic`: v3 accents its name fields but not descriptions."""
    return expr.str.normalize("NFKD").str.replace_all(r"\p{M}", "")


def _v3_aliases(base: pl.DataFrame) -> pl.DataFrame:
    """Every way a description may refer to a player, unique within a side.

    Players sharing a surname are written `J. Williams` or `Jay. Williams`. That
    form is learned from the player's own rebound and foul rows. An alias that
    could mean two players on one side is discarded.
    """
    players = base.filter(pl.col("role") == "player").with_columns(
        shown=pl.col("description").str.extract(
            r"^(?:MISS )?(.+?) (?:REBOUND|P\.FOUL|S\.FOUL|T\.FOUL|OFF\.Foul|L\.B\.FOUL|Free Throw)"
        )
    )
    key = ["game_id", "side", "person_id", "name"]
    forms = pl.concat(
        [players.select(*key, alias=c) for c in ("playerName", "playerNameI", "shown")]
    )
    return (
        forms.with_columns(alias=fold_accents(pl.col("alias")))
        .drop_nulls("alias")
        .unique(["game_id", "side", "person_id", "alias"])
        .filter(pl.len().over("game_id", "side", "alias") == 1)
    )


def parse_v3(raw: pl.DataFrame, games: pl.DataFrame) -> pl.DataFrame:
    """Parse v3. `games` supplies game_id, home_id and away_id.

    v3 names only one participant per row. The second party of a double
    technical, and the player entering on a substitution, appear only as a
    surname in the description, so they are resolved against players seen in
    the same game. Unresolvable names are dropped, never guessed.
    """
    clock = pl.col("clock").str.extract_groups(r"PT(\d+)M([\d.]+)S")
    base = (
        raw.select(V3_COLUMNS)
        .rename({"gameId": "game_id", "personId": "person_id", "teamId": "team_id"})
        .with_columns(
            pl.col("game_id", "period", "person_id", "team_id").cast(pl.Int64, strict=False),
            pl.col("description").fill_null(""),
            pl.col("actionType", "subType").fill_null("").str.strip_chars(),
            remaining=clock.struct.field("1").cast(pl.Float64) * 60
            + clock.struct.field("2").cast(pl.Float64),
            margin=pl.col("scoreHome").cast(pl.Int32, strict=False)
            - pl.col("scoreAway").cast(pl.Int32, strict=False),
        )
        .join(games.select("game_id", "home_id", "away_id"), on="game_id", how="left")
    )
    atype, sub = pl.col("actionType"), pl.col("subType")
    is_tech_other = (
        sub.str.contains("Technical") | sub.is_in(["Defense 3 Second", "Flopping", "Bench"])
    ) & ~sub.is_in(V3_TECH)
    # Coach double technicals arrive with subType set but a free-text name.
    is_player = (
        (pl.col("person_id") > 0)
        & (pl.col("team_id") > 0)
        & (_blank_to_null(pl.col("playerName")).is_not_null())
    )
    base = base.with_columns(
        elapsed=elapsed_seconds(pl.col("period"), pl.col("remaining")),
        kind=pl.when((atype == "Ejection") & pl.col("description").str.contains("No Ejection"))
        .then(pl.lit("no_ejection"))
        .when(atype == "Ejection")
        .then(pl.lit("ejection"))
        .when((atype == "Foul") & sub.is_in(V3_TECH))
        .then(pl.lit("tech"))
        .when((atype == "Foul") & is_tech_other)
        .then(pl.lit("tech_other"))
        .when((atype == "Foul") & (sub == "Flagrant Type 1"))
        .then(pl.lit("flagrant1"))
        .when((atype == "Foul") & (sub == "Flagrant Type 2"))
        .then(pl.lit("flagrant2"))
        .when(atype == "Foul")
        .then(pl.lit("foul"))
        .otherwise(pl.lit("play")),
        role=pl.when(is_player)
        .then(pl.lit("player"))
        .when((pl.col("person_id") > 0) & (pl.col("person_id") < 1610612737))
        .then(pl.lit("coach"))
        .otherwise(pl.lit("other")),
        side=pl.when(pl.col("team_id") == pl.col("home_id"))
        .then(pl.lit("home"))
        .when(pl.col("team_id") == pl.col("away_id"))
        .then(pl.lit("away")),
        name=_blank_to_null(pl.col("playerNameI")),
        involvement=atype.is_in([*V3_INVOLVEMENT, "Heave"]),
    ).with_columns(
        on_court=(pl.col("role") == "player")
        & (
            pl.col("involvement")
            | atype.is_in(["Substitution", "Jump Ball"])
            # Steals and blocks have an empty actionType in v3.
            | (atype == "")
            | ((atype == "Foul") & ~pl.col("kind").is_in(["tech", "tech_other"]))
        )
    )

    aliases = _v3_aliases(base)

    def resolve(rows: pl.DataFrame, pattern: str, kind: str, opposite: bool, on_court: bool):
        out = rows.with_columns(alias=fold_accents(pl.col("description").str.extract(pattern)))
        if opposite:
            out = out.with_columns(
                side=pl.when(pl.col("side") == "home")
                .then(pl.lit("away"))
                .otherwise(pl.lit("home"))
            )
        return (
            out.select("game_id", "period", "elapsed", "side", "alias")
            .join(aliases, on=["game_id", "side", "alias"], how="inner")
            .with_columns(
                kind=pl.lit(kind),
                role=pl.lit("player"),
                on_court=pl.lit(on_court),
                involvement=pl.lit(False),
                margin=pl.lit(None, dtype=pl.Int32),
            )
            .select(list(EVENT_SCHEMA))
        )

    # A substitute with no recorded event of their own never appears with an id
    # in that game; look the name up in the same team's other games instead.
    team_aliases = (
        aliases.join(
            base.filter(pl.col("team_id") > 0).select("game_id", "side", "team_id").unique(),
            on=["game_id", "side"],
        )
        .group_by("team_id", "alias")
        .agg(pl.col("person_id").n_unique().alias("n"), pl.col("person_id", "name").first())
        .filter(pl.col("n") == 1)
    )

    def resolve_by_team(rows: pl.DataFrame, pattern: str) -> pl.DataFrame:
        return (
            rows.with_columns(alias=fold_accents(pl.col("description").str.extract(pattern)))
            .select("game_id", "period", "elapsed", "side", "team_id", "alias")
            .join(aliases.select("game_id", "side", "alias"), on=["game_id", "side", "alias"],
                  how="anti")
            .join(team_aliases, on=["team_id", "alias"], how="inner")
            .with_columns(
                kind=pl.lit("play"), role=pl.lit("player"), on_court=pl.lit(True),
                involvement=pl.lit(False), margin=pl.lit(None, dtype=pl.Int32),
            )
            .select(list(EVENT_SCHEMA))
        )  # fmt: skip

    double = base.filter((sub == "Double Technical") & (pl.col("role") == "player"))
    subs = base.filter((atype == "Substitution") & (pl.col("role") == "player"))
    return pl.concat(
        [
            base.select(list(EVENT_SCHEMA)).cast(EVENT_SCHEMA),
            resolve(
                double, r"Double Technical - .+?, (.+?)(?: \([^)]*\))?$", "tech", True, False
            ).cast(EVENT_SCHEMA),
            resolve(subs, SUB_IN, "play", False, True).cast(EVENT_SCHEMA),
            resolve_by_team(subs, SUB_IN).cast(EVENT_SCHEMA),
        ]
    )


# --------------------------------------------------------------------------
# Shot chart feed: the only file upstream with game dates and both teams.
# --------------------------------------------------------------------------
def parse_games(shots: pl.DataFrame) -> pl.DataFrame:
    """game_id, date, home/away tricode and team id."""
    shots = shots.select(
        pl.col("GAME_ID").cast(pl.Int64).alias("game_id"),
        pl.col("GAME_DATE").str.to_date("%Y%m%d").alias("date"),
        pl.col("HTM").alias("home"),
        pl.col("VTM").alias("away"),
        pl.col("TEAM_ID").cast(pl.Int64).alias("team_id"),
        pl.col("TEAM_NAME").alias("team_name"),
    )
    return shots.group_by("game_id").agg(
        pl.col("date", "home", "away").first(),
        team_ids=pl.col("team_id").unique().sort(),
    )
