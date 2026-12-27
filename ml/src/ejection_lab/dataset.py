"""Build games, player-games and in-game snapshots from the raw archives.

Labels come only from recorded events. A player-game whose recorded fouls imply
an automatic ejection (two counting technicals, or a flagrant 2) but that has no
Ejection event is marked `label_status = 'unverified'`: it is kept for history
and reporting but excluded from training and headline metrics.
"""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import polars as pl

from . import config, parse

DISCIPLINE_KINDS = ["tech", "tech_other", "flagrant1", "flagrant2", "ejection", "no_ejection"]


def assign_team_ids(games: pl.DataFrame) -> pl.DataFrame:
    """Turn per-game unordered team ids into home_id / away_id.

    Each team id shares every one of its games with its own tricode, so the
    most frequent (id, tricode) pairing within a season identifies it.
    """
    pairs = pl.concat(
        [
            games.select("season", tri=side, team_id="team_ids").explode("team_id")
            for side in ("home", "away")
        ]
    )
    lookup = (
        pairs.group_by("season", "team_id", "tri")
        .len()
        .sort("season", "team_id", "len", descending=[False, False, True])
        .unique(["season", "team_id"], keep="first")
    )
    if lookup.select(pl.struct("season", "tri").n_unique()).item() != lookup.height:
        raise ValueError("Team id to tricode mapping is not one-to-one")
    for side in ("home", "away"):
        games = games.join(
            lookup.select(
                "season", pl.col("tri").alias(side), pl.col("team_id").alias(f"{side}_id")
            ),
            on=["season", side],
            how="left",
        )
    return games


def _load_games(root: Path) -> tuple[pl.DataFrame, pl.DataFrame]:
    columns = [
        "GAME_ID", "PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "TEAM_NAME", "GAME_DATE", "HTM", "VTM",
    ]  # fmt: skip

    def one(key: tuple[int, str]) -> tuple[pl.DataFrame, pl.DataFrame]:
        season, phase = key
        shots = parse.read_archive(root / f"datasets/shotdetail_{phase}{season}.tar.xz", columns)
        games = parse.parse_games(shots).with_columns(
            season=pl.lit(season), playoffs=pl.lit(phase == "po_")
        )
        names = shots.select(
            person_id=pl.col("PLAYER_ID").cast(pl.Int64), full_name="PLAYER_NAME"
        ).unique("person_id")
        return games, names.with_columns(season=pl.lit(season))

    keys = [(s, p) for s in config.SEASONS for p in ("", "po_")]
    with ThreadPoolExecutor(4) as pool:
        parts = list(pool.map(one, keys))
    games = assign_team_ids(pl.concat([g for g, _ in parts]))
    return games.drop("team_ids"), pl.concat([n for _, n in parts])


def load_events(
    root: Path, season: int, playoffs: bool, games: pl.DataFrame, feed: str
) -> pl.DataFrame:
    phase = "po_" if playoffs else ""
    if feed == "v2":
        raw = parse.read_archive(
            root / f"datasets/nbastats_{phase}{season}.tar.xz", parse.V2_COLUMNS
        )
        return parse.parse_v2(raw)
    raw = parse.read_archive(root / f"datasets/nbastatsv3_{phase}{season}.tar.xz", parse.V3_COLUMNS)
    return parse.parse_v3(raw, games)


def build_player_games(events: pl.DataFrame, games: pl.DataFrame) -> pl.DataFrame:
    """One row per player with evidence of having been on court in the game."""
    players = events.filter(pl.col("role") == "player")
    count = lambda kind: (pl.col("kind") == kind).sum().cast(pl.Int16)  # noqa: E731
    pg = players.group_by("game_id", "person_id").agg(
        pl.col("side").drop_nulls().mode().sort().first(),
        pl.col("name").drop_nulls().first(),
        pl.col("on_court").any(),
        involvement=pl.col("involvement").sum().cast(pl.Int16),
        fouls=pl.col("kind").is_in(["foul", "flagrant1", "flagrant2"]).sum().cast(pl.Int16),
        techs=count("tech"),
        techs_other=count("tech_other"),
        flagrant1=count("flagrant1"),
        flagrant2=count("flagrant2"),
        ejected=(pl.col("kind") == "ejection").any(),
        ejected_at=pl.col("elapsed").filter(pl.col("kind") == "ejection").min(),
    )
    pg = pg.with_columns(
        label_status=pl.when(
            ~pl.col("ejected") & ((pl.col("techs") >= 2) | (pl.col("flagrant2") >= 1))
        )
        .then(pl.lit("unverified"))
        .otherwise(pl.lit("recorded")),
    )
    home = pl.col("side") == "home"
    return (
        pg.join(games, on="game_id", how="left")
        .with_columns(
            is_home=home,
            team_id=pl.when(home).then("home_id").otherwise("away_id"),
            opp_id=pl.when(home).then("away_id").otherwise("home_id"),
            team=pl.when(home).then("home").otherwise("away"),
            opp=pl.when(home).then("away").otherwise("home"),
        )
        .drop("home_id", "away_id", "home", "away", "side")
    )


def build_snapshots(events: pl.DataFrame, minutes=config.SNAPSHOT_MINUTES) -> pl.DataFrame:
    """In-game state of every player who has already appeared, at fixed times.

    Every aggregate is taken over events with `elapsed <= t`. Players already
    ejected by `t` are removed because the target is no longer defined.
    """
    is_player = pl.col("role") == "player"
    frames = []
    ejections = events.filter(is_player & (pl.col("kind") == "ejection"))
    ejected_at = ejections.group_by("game_id", "person_id").agg(ejected_at=pl.col("elapsed").min())
    for minute in minutes:
        t = minute * 60
        past = events.filter(pl.col("elapsed") <= t)
        kind = pl.col("kind")
        state = (
            past.filter(is_player)
            .group_by("game_id", "person_id")
            .agg(
                pl.col("on_court").any(),
                pl.col("side").drop_nulls().mode().sort().first(),
                g_techs=(kind == "tech").sum(),
                g_flagrants=kind.is_in(["flagrant1", "flagrant2"]).sum(),
                g_fouls=kind.is_in(["foul", "flagrant1", "flagrant2"]).sum(),
                g_involvement=pl.col("involvement").sum(),
                g_last_discipline=pl.col("elapsed")
                .filter(kind.is_in(["tech", "flagrant1", "flagrant2"]))
                .max(),
            )
            .filter("on_court")
            .drop("on_court")
        )
        by_side = (
            past.filter(pl.col("side").is_not_null())
            .group_by("game_id", "side")
            .agg(
                s_techs=(kind == "tech").sum(),
                s_flagrants=kind.is_in(["flagrant1", "flagrant2"]).sum(),
                s_ejections=(kind == "ejection").sum(),
                s_fouls=kind.is_in(["foul", "flagrant1", "flagrant2"]).sum(),
            )
        )
        other = by_side.with_columns(
            side=pl.when(pl.col("side") == "home").then(pl.lit("away")).otherwise(pl.lit("home"))
        ).rename({c: c.replace("s_", "o_", 1) for c in by_side.columns if c.startswith("s_")})
        margin = (
            past.filter(pl.col("margin").is_not_null())
            .sort("elapsed", maintain_order=True)
            .group_by("game_id")
            .agg(home_margin=pl.col("margin").last())
        )
        frames.append(
            state.join(by_side, on=["game_id", "side"], how="left")
            .join(other, on=["game_id", "side"], how="left")
            .join(margin, on="game_id", how="left")
            .join(ejected_at, on=["game_id", "person_id"], how="left")
            .filter(pl.col("ejected_at").is_null() | (pl.col("ejected_at") > t))
            .with_columns(
                minute=pl.lit(minute, dtype=pl.Int16),
                y_rest=pl.col("ejected_at").is_not_null(),
                g_margin=pl.when(pl.col("side") == "home")
                .then(pl.col("home_margin"))
                .otherwise(-pl.col("home_margin"))
                .fill_null(0),
                g_since_discipline=(t - pl.col("g_last_discipline")).fill_null(t + 1) / 60,
                # Teammates' and opponents' totals, excluding this player.
                s_techs=pl.col("s_techs") - pl.col("g_techs"),
                s_flagrants=pl.col("s_flagrants") - pl.col("g_flagrants"),
            )
            .drop("home_margin", "ejected_at", "side", "g_last_discipline")
        )
    out = pl.concat(frames)
    numeric = [c for c in out.columns if c[:2] in ("g_", "s_", "o_")]
    return out.with_columns(pl.col(numeric).cast(pl.Float32).fill_null(0))


def feed_for(season: int) -> str:
    return "v2" if season <= config.LAST_V2_SEASON else "v3"


def build(root: Path, out: Path | None = None) -> dict[str, pl.DataFrame]:
    out = out or config.DATA_DIR / "processed"
    out.mkdir(parents=True, exist_ok=True)
    games, shot_names = _load_games(root)

    def one(key: tuple[int, bool]):
        season, playoffs = key
        g = games.filter((pl.col("season") == season) & (pl.col("playoffs") == playoffs))
        feed = feed_for(season)
        ev = load_events(root, season, playoffs, g, feed)
        pbp_games = ev["game_id"].n_unique()
        pg = build_player_games(ev, g).with_columns(feed=pl.lit(feed))
        snaps = build_snapshots(ev)
        disc = ev.filter(pl.col("kind").is_in(DISCIPLINE_KINDS)).with_columns(
            season=pl.lit(season), playoffs=pl.lit(playoffs), feed=pl.lit(feed)
        )
        cover = {
            "season": season,
            "playoffs": playoffs,
            "feed": feed,
            "shot_games": g.height,
            "pbp_games": pbp_games,
            "games_in_both": len(set(ev["game_id"].unique()) & set(g["game_id"])),
        }
        cross = None
        if season in config.V3_CROSSCHECK_SEASONS:
            ev3 = load_events(root, season, playoffs, g, "v3")
            cross = compare_feeds(pg, build_player_games(ev3, g)) | {
                "season": season, "playoffs": playoffs,
            }  # fmt: skip
        return pg, snaps, disc, cover, cross

    keys = [(s, p) for s in config.SEASONS for p in (False, True)]
    with ThreadPoolExecutor(2) as pool:
        parts = list(pool.map(one, keys))

    pg = pl.concat([p[0] for p in parts])
    # Player-games with only disciplinary events are bench incidents by players
    # who never entered; including them would select rows on the outcome.
    never_entered = pg.filter(~pl.col("on_court"))
    undated = pg.filter(pl.col("on_court") & pl.col("date").is_null())
    pg = pg.filter(pl.col("on_court") & pl.col("date").is_not_null()).drop("on_court")
    known_bad = pl.DataFrame(
        list(config.KNOWN_BAD_PLAYER_GAMES),
        schema={"game_id": pl.Int64, "person_id": pl.Int64},
        orient="row",
    )
    pg = pg.join(known_bad, on=["game_id", "person_id"], how="anti")
    players = _player_names(pg, shot_names)
    tables = {
        "games": games.sort("date", "game_id"),
        "player_games": pg.drop("name").sort("date", "game_id", "person_id"),
        "snapshots": pl.concat([p[1] for p in parts]).join(
            pg.select("game_id", "person_id", "season"), on=["game_id", "person_id"], how="inner"
        ),
        "discipline_events": pl.concat([p[2] for p in parts]).sort("game_id", "elapsed"),
        "players": players,
        "coverage": pl.DataFrame([p[3] for p in parts]),
    }
    for name, table in tables.items():
        table.write_parquet(out / f"{name}.parquet", compression="zstd")
    exclusions = {
        "never_entered_player_games": never_entered.height,
        "never_entered_ejections": int(never_entered["ejected"].sum()),
        "undated_player_games": undated.height,
        "undated_ejections": int(undated["ejected"].sum()),
        "known_bad_player_games": len(config.KNOWN_BAD_PLAYER_GAMES),
    }
    meta = {"exclusions": exclusions, "feed_crosscheck": [p[4] for p in parts if p[4]]}
    (out / "build_meta.json").write_text(json.dumps(meta, indent=1))
    return tables


def _player_names(pg: pl.DataFrame, shot_names: pl.DataFrame) -> pl.DataFrame:
    """Latest full name per id. v3 only has 'L. Dončić', so prefer full names."""
    from_shots = shot_names.sort("season").group_by("person_id").agg(pl.col("full_name").last())
    from_v2 = (
        pg.filter(pl.col("feed") == "v2")
        .sort("date")
        .group_by("person_id")
        .agg(v2_name=pl.col("name").drop_nulls().last())
    )
    return (
        pg.sort("date")
        .group_by("person_id")
        .agg(pl.col("name").drop_nulls().last())
        .join(from_v2, on="person_id", how="left")
        .join(from_shots, on="person_id", how="left")
        .select("person_id", name=pl.coalesce("full_name", "v2_name", "name"))
        .sort("person_id")
    )


def compare_feeds(v2: pl.DataFrame, v3: pl.DataFrame) -> dict:
    """Player-game agreement between the two adapters on the same season."""
    key = ["game_id", "person_id"]
    cols = ["ejected", "techs", "flagrant1", "flagrant2", "fouls", "involvement"]
    a = v2.filter("on_court").select(key + cols)
    b = v3.filter("on_court").select(key + cols)
    both = a.join(b, on=key, how="inner", suffix="_v3")
    result = {
        "player_games_v2": a.height,
        "player_games_v3": b.height,
        "player_games_both": both.height,
    }
    for c in cols:
        result[f"{c}_agree"] = round(float((both[c] == both[f"{c}_v3"]).mean()), 6)
        result[f"{c}_total_v2"] = int(a[c].sum())
        result[f"{c}_total_v3"] = int(b[c].sum())
    return result
