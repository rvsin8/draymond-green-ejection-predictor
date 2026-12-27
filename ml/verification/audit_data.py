"""Independent audit of the processed tables against the raw archives.

Shares no parsing code with `ejection_lab`. Labels are re-derived from the
free-text descriptions (the pipeline uses numeric event codes), teams from the
shot chart, and the test seasons are compared with a third feed, `cdnnba`,
that the pipeline never reads.

    python verification/audit_data.py path/to/nba_data
"""

from __future__ import annotations

import json
import multiprocessing
import sys
import tarfile
import unicodedata
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import polars as pl

ML = Path(__file__).resolve().parents[1]
KEY = ["game_id", "person_id"]
# Playoff games played, from the league's published brackets.
PLAYOFF_GAMES = dict(zip(range(1996, 2025), [
    72, 71, 66, 75, 71, 71, 88, 82, 84, 89, 79, 86, 85, 82, 81, 84, 85, 89, 81, 86, 79, 82, 82,
    83, 85, 87, 84, 82, 84,
], strict=True))  # fmt: skip


def read(root: Path, name: str, columns: list[str]) -> pl.DataFrame:
    with tarfile.open(root / "datasets" / f"{name}.tar.xz") as tar:
        member = next(m for m in tar.getmembers() if m.name.endswith(".csv"))
        return pl.read_csv(tar.extractfile(member).read(), infer_schema_length=0, columns=columns)


def number(name: str) -> pl.Expr:
    return pl.col(name).cast(pl.Float64, strict=False).cast(pl.Int64)


def v2(args) -> dict[str, pl.DataFrame]:
    root, season, phase = args
    ids = [f"PLAYER{i}_{c}" for i in (1, 2, 3) for c in ("ID", "NAME", "TEAM_ID")]
    raw = read(root, f"nbastats_{phase}{season}", [
        "GAME_ID", "EVENTNUM", "EVENTMSGTYPE", "HOMEDESCRIPTION", "NEUTRALDESCRIPTION",
        "VISITORDESCRIPTION", "PERSON1TYPE", *ids,
    ])  # fmt: skip
    text = pl.concat_str(
        "HOMEDESCRIPTION", "NEUTRALDESCRIPTION", "VISITORDESCRIPTION",
        separator=" ", ignore_nulls=True,
    )  # fmt: skip
    raw = raw.with_columns(game_id=number("GAME_ID"), text=text)
    people = pl.concat([
        raw.select("game_id", person_id=number(f"PLAYER{i}_ID"), name=f"PLAYER{i}_NAME",
                   team_id=number(f"PLAYER{i}_TEAM_ID"))
        for i in (1, 2, 3)
    ]).filter((pl.col("person_id") > 0) & (pl.col("team_id") > 0))  # fmt: skip
    first = raw.filter(number("PERSON1TYPE").is_in([4, 5])).select(
        "game_id", "text", person_id=number("PLAYER1_ID")
    )
    ejected = first.filter(
        pl.col("text").str.contains("Ejection") & ~pl.col("text").str.contains("No Ejection")
    )
    return {
        "ejected": ejected.select(KEY).unique().filter(pl.col("person_id") > 0),
        "teams": people.select(*KEY, "team_id").unique(),
        "names": people.select("person_id", "name").unique(),
        "dupes": pl.DataFrame(
            {"n": [int(raw.select("GAME_ID", "EVENTNUM").is_duplicated().sum())]}
        ),
    }


def shots(args) -> dict[str, pl.DataFrame]:
    root, season, phase = args
    raw = read(root, f"shotdetail_{phase}{season}",
               ["GAME_ID", "PLAYER_ID", "PLAYER_NAME", "TEAM_ID", "GAME_DATE"])  # fmt: skip
    raw = raw.select(game_id=number("GAME_ID"), person_id=number("PLAYER_ID"), name="PLAYER_NAME",
                     team_id=number("TEAM_ID"), date="GAME_DATE")  # fmt: skip
    return {
        "teams": raw.select(*KEY, "team_id").unique(),
        "names": raw.select("person_id", "name").unique(),
        "dates": raw.select("game_id", "date").unique(),
    }


def cdn(args) -> pl.DataFrame:
    root, season, phase = args
    raw = read(root, f"cdnnba_{phase}{season}", [
        "gameId", "actionType", "subType", "descriptor", "personId", "teamId", "description",
    ])  # fmt: skip
    kind, sub = pl.col("actionType"), pl.col("subType").fill_null("")
    how = pl.col("descriptor").fill_null("")
    return (
        raw.with_columns(game_id=number("gameId"), person_id=number("personId"))
        .group_by(KEY)
        .agg(
            ejected=(kind == "ejection").any(),
            tech_text=((kind == "foul") & (sub == "technical")).sum(),
            flagrant1=((kind == "foul") & (how == "flagrant-type-1")).sum(),
            flagrant2=((kind == "foul") & (how == "flagrant-type-2")).sum(),
        )
        .with_columns(season=pl.lit(season))
    )


def fold(name: str) -> str:
    text = unicodedata.normalize("NFKD", name)
    text = "".join(c for c in text if not unicodedata.combining(c)).lower()
    return "".join(c for c in text if c.isalpha())


def stack(parts: list[dict], key: str) -> pl.DataFrame:
    return pl.concat([p[key] for p in parts]).unique()


def main(root: Path) -> dict:
    pg = pl.read_parquet(ML / "data/processed/player_games.parquet")
    players = pl.read_parquet(ML / "data/processed/players.parquet")
    disc = pl.read_parquet(ML / "data/processed/discipline_events.parquet")
    jobs = [(root, s, p) for s in range(1996, 2026) for p in ("", "po_")]
    with ProcessPoolExecutor(4, multiprocessing.get_context("spawn")) as pool:
        a = list(pool.map(v2, [j for j in jobs if j[1] <= 2024]))
        b = list(pool.map(shots, jobs))
        c = pl.concat(pool.map(cdn, [j for j in jobs if j[1] >= 2020]))
    out: dict = {}

    out["duplicate_player_games"] = int(pg.select(KEY).is_duplicated().sum())
    out["duplicate_player_dates"] = int(pg.select("person_id", "date").is_duplicated().sum())
    out["duplicate_raw_event_rows"] = sum(p["dupes"]["n"].item() for p in a)

    # Labels from text, 1996-97 to 2024-25.
    ours = pg.filter(pl.col("season") <= 2024)
    text = stack(a, "ejected")
    mine = ours.filter(pl.col("ejected")).select(KEY)
    only_text = text.join(mine, on=KEY, how="anti")
    out["ejections_from_text"] = {
        "text": text.height, "pipeline": mine.height,
        "pipeline_only": mine.join(text, on=KEY, how="anti").height,
        "text_only": only_text.height,
        "text_only_not_in_player_games": only_text.join(pg, on=KEY, how="anti").height,
    }  # fmt: skip

    # Team of every player-game, from ids the pipeline does not use for this.
    for source, parts in (("play_by_play", a), ("shot_chart", b)):
        both = pg.select(*KEY, "team_id").join(stack(parts, "teams"), on=KEY, suffix="_src")
        out[f"team_vs_{source}"] = {
            "compared": both.height,
            "mismatch": both.filter(pl.col("team_id") != pl.col("team_id_src")).height,
        }
    shooters = stack(b, "teams")
    out["shooters_missing_from_player_games"] = shooters.join(pg, on=KEY, how="anti").height
    out["shooters_total"] = shooters.height
    dates = stack(b, "dates").with_columns(date=pl.col("date").str.to_date("%Y%m%d"))
    out["games_with_conflicting_dates"] = dates.height - dates["game_id"].n_unique()
    out["dates_mismatch"] = (
        pg.select("game_id", "date").unique().join(dates, on="game_id", suffix="_src")
        .filter(pl.col("date") != pl.col("date_src")).height
    )  # fmt: skip

    # Identity: does every id carry one person's name across both feeds?
    names = pl.concat([stack(a, "names"), stack(b, "names")]).drop_nulls().unique()
    names = names.join(pg.select("person_id").unique(), on="person_id", how="semi")
    names = names.with_columns(k=pl.col("name").map_elements(fold, return_dtype=pl.String))
    multi = names.group_by("person_id").agg(pl.col("name"), pl.col("k").n_unique().alias("n"))
    out["ids_with_several_names"] = sorted(
        [r["person_id"], sorted(r["name"])] for r in multi.filter(pl.col("n") > 1).to_dicts()
    )
    label = players.with_columns(k=pl.col("name").map_elements(fold, return_dtype=pl.String))
    out["display_name_not_in_sources"] = (
        label.join(names, on=["person_id", "k"], how="anti").select("person_id", "name").rows()
    )
    out["players_sharing_a_name"] = (
        label.filter(pl.col("k").is_duplicated()).sort("name").select("person_id", "name").rows()
    )

    # Coverage.
    games = pg.select("game_id", "season", "playoffs").unique()
    counts = dict(games.filter("playoffs").group_by("season").len().rows())
    out["playoff_games_vs_published"] = {
        str(s): [counts[s], n] for s, n in PLAYOFF_GAMES.items() if counts[s] != n
    }
    series = (
        games.filter(pl.col("playoffs") & (pl.col("season") >= 2001))
        .with_columns(series=pl.col("game_id") // 10, number=pl.col("game_id") % 10)
        .group_by("series").agg(n=pl.len(), last=pl.col("number").max())
    )  # fmt: skip
    out["playoff_series"] = {
        "series": series.height,
        "with_gaps": series.filter(pl.col("n") != pl.col("last")).height,
        "impossible_length": series.filter(~pl.col("n").is_between(3, 7)).height,
    }
    per_team = (
        pg.filter(~pl.col("playoffs")).select("season", "team_id", "game_id").unique()
        .group_by("season", "team_id").len()
    )  # fmt: skip
    out["regular_games_per_team"] = {
        str(s): [lo, hi]
        for s, lo, hi in per_team.group_by("season")
        .agg(lo=pl.col("len").min(), hi=pl.col("len").max())
        .sort("season")
        .rows()
        if (lo, hi) != (82, 82)
    }
    sides = pg.group_by("game_id").agg(pl.col("team_id").n_unique().alias("t"))
    out["games_without_two_teams"] = sides.filter(pl.col("t") != 2).height

    # Third feed, never read by the pipeline.
    rows = []
    entered = pg.join(c.select(KEY), on=KEY)
    for season in range(2020, 2026):
        us = pg.filter(pl.col("season") == season)
        them = c.filter(
            (pl.col("season") == season) & pl.col("person_id").is_in(us["person_id"].to_list())
        )
        both = us.join(them, on=KEY, suffix="_cdn")
        ours_ej = us.filter("ejected").select(KEY)
        cdn_ej = them.filter("ejected").select(KEY)
        extra = cdn_ej.join(ours_ej, on=KEY, how="anti")
        rows.append({
            "season": season,
            "player_games": us.height, "in_cdn": both.height,
            "ejections": ours_ej.height, "cdn_ejections": cdn_ej.height,
            "only_ours": ours_ej.join(cdn_ej, on=KEY, how="anti").rows(),
            "only_cdn_entered": extra.join(us, on=KEY, how="semi").rows(),
            "only_cdn_not_entered": extra.join(us, on=KEY, how="anti").height,
            "flagrant1": [int(both["flagrant1"].sum()), int(both["flagrant1_cdn"].sum())],
            "flagrant2": [int(both["flagrant2"].sum()), int(both["flagrant2_cdn"].sum())],
            "any_tech_rows_differ": both.filter(
                (pl.col("techs") + pl.col("techs_other") > 0) != (pl.col("tech_text") > 0)
            ).height,
        })  # fmt: skip
    out["cdn_crosscheck"] = rows
    out["cdn_rows_joined"] = entered.height

    # Rule-implied ejections the pipeline does not flag as unverified.
    f1 = pg.filter((pl.col("flagrant1") >= 2) & ~pl.col("ejected"))
    out["two_flagrant1_without_ejection"] = {
        "rows": f1.height, "flagged": f1.filter(pl.col("label_status") == "unverified").height,
    }  # fmt: skip
    out["ejection_events"] = disc.filter(pl.col("kind") == "ejection").height
    return out


if __name__ == "__main__":
    report = main(Path(sys.argv[1]))
    target = ML / "reports/verification/data_audit.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, indent=1) + "\n")
    print(json.dumps(report, indent=1))
