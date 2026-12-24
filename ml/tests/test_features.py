"""Leakage tests: features must not move when the present or future changes."""

import numpy as np
import polars as pl
import pytest
from polars.testing import assert_frame_equal

from ejection_lab import dataset
from ejection_lab.features import PREGAME_FEATURES, build_ingame, build_pregame

KEY = ["game_id", "person_id"]


def feats(pg):
    return build_pregame(pg).select(*KEY, "date", *PREGAME_FEATURES).sort(KEY)


@pytest.fixture(scope="module")
def cutoff(league):
    dates = league["date"].unique().sort()
    return dates[int(len(dates) * 0.7)]


def test_future_games_do_not_change_past_features(league, cutoff):
    full = feats(league).filter(pl.col("date") <= cutoff)
    truncated = feats(league.filter(pl.col("date") <= cutoff))
    assert_frame_equal(full, truncated, abs_tol=1e-5)


def test_same_day_outcomes_do_not_change_same_day_features(league, cutoff):
    today = pl.col("date") == cutoff
    scrambled = league.with_columns(
        techs=pl.when(today).then(3).otherwise("techs"),
        fouls=pl.when(today).then(6).otherwise("fouls"),
        involvement=pl.when(today).then(99).otherwise("involvement"),
        flagrant1=pl.when(today).then(2).otherwise("flagrant1"),
        ejected=pl.when(today).then(True).otherwise("ejected"),
    )
    before = feats(league).filter(pl.col("date") <= cutoff)
    after = feats(scrambled).filter(pl.col("date") <= cutoff)
    assert_frame_equal(before, after, abs_tol=1e-5)
    # The scramble must matter *later*, or the test above proves nothing.
    later = pl.col("date") > cutoff
    assert not feats(league).filter(later).equals(feats(scrambled).filter(later))


def test_history_counts_match_a_direct_recount(league):
    rows = build_pregame(league)
    sample = rows.sample(25, seed=3)
    for r in sample.iter_rows(named=True):
        past = league.filter((pl.col("person_id") == r["person_id"]) & (pl.col("date") < r["date"]))
        assert r["games_prior"] == past.height
        assert r["k_tech"] == past.filter(pl.col("techs") > 0).height
        assert r["k_ej"] == past["ejected"].sum()
        assert r["season_techs"] == past.filter(pl.col("season") == r["season"])["techs"].sum()


def test_league_prior_uses_completed_seasons_only(league):
    rows = build_pregame(league)
    season = 2000
    prior = league.filter(pl.col("season").is_between(season - 3, season - 1))
    expected = prior["ejected"].mean()
    assert np.allclose(rows.filter(pl.col("season") == season)["mu_ej"].unique(), expected)


# --- in-game -----------------------------------------------------------------
def event(pid, minute, kind="play", side="home", on_court=True, margin=None):
    return {
        "game_id": 1, "period": 1, "elapsed": minute * 60.0, "kind": kind, "person_id": pid,
        "role": "player", "side": side, "name": f"P{pid}", "on_court": on_court,
        "involvement": kind == "play", "margin": margin,
    }  # fmt: skip


def events_frame(*rows):
    from ejection_lab.parse import EVENT_SCHEMA

    return pl.DataFrame(list(rows), schema=EVENT_SCHEMA)


BASE = [
    event(1, 1), event(2, 1, side="away"), event(1, 5, "tech", on_court=False),
    event(3, 20), event(2, 13, "tech", side="away", on_court=False),
    event(1, 30, "tech", on_court=False), event(1, 30, "ejection", on_court=False),
]  # fmt: skip


def snap(events, minute, pid):
    s = dataset.build_snapshots(events, minutes=(minute,))
    return s.filter(pl.col("person_id") == pid)


def test_snapshot_counts_only_events_so_far():
    ev = events_frame(*BASE)
    assert snap(ev, 6, 1)["g_techs"].item() == 1
    assert snap(ev, 6, 1)["o_techs"].item() == 0
    assert snap(ev, 18, 1)["o_techs"].item() == 1
    assert snap(ev, 18, 1)["y_rest"].item() is True


def test_snapshot_excludes_players_not_yet_seen_and_already_ejected():
    ev = events_frame(*BASE)
    assert snap(ev, 18, 3).height == 0  # enters at minute 20
    assert snap(ev, 24, 3).height == 1
    assert snap(ev, 24, 1).height == 1
    assert snap(ev, 30, 1).height == 0  # ejected exactly at the snapshot


def test_snapshot_state_ignores_later_events():
    before = dataset.build_snapshots(events_frame(*BASE), minutes=(24,)).sort("person_id")
    extra = [event(2, 40, "flagrant2", side="away"), event(3, 41, "foul", margin=30)]
    after = dataset.build_snapshots(events_frame(*BASE, *extra), minutes=(24,)).sort("person_id")
    assert_frame_equal(before, after)


def test_ingame_join_keeps_one_row_per_snapshot(league):
    pre = build_pregame(league)
    first = pre.row(0, named=True)
    snaps = dataset.build_snapshots(events_frame(*BASE), minutes=(6, 12)).filter(
        pl.col("person_id") == 1
    )
    snaps = snaps.with_columns(
        game_id=pl.lit(first["game_id"]), person_id=pl.lit(first["person_id"]),
        season=pl.lit(first["season"]),
    )  # fmt: skip
    assert build_ingame(snaps, pre).height == 2
