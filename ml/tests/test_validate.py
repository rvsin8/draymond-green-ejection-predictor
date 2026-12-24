import polars as pl
import pytest

from ejection_lab import config, dataset
from ejection_lab.validate import DataValidationError, validate


@pytest.fixture
def tables(league, monkeypatch):
    """Synthetic league dressed as a build, with expected counts to match."""
    counts = league.group_by("season").agg(n=pl.col("game_id").n_unique())
    monkeypatch.setattr(
        config, "EXPECTED_REGULAR_GAMES", {r["season"]: r["n"] for r in counts.to_dicts()}
    )
    games = league.select("game_id", "date", "season", "playoffs").unique("game_id")
    coverage = counts.select(
        "season", playoffs=pl.lit(False), feed=pl.lit("synthetic"), shot_games="n",
        pbp_games="n", games_in_both="n",
    )  # fmt: skip
    snaps = pl.DataFrame({"g_techs": [0.0], "s_techs": [0.0]})
    return {"player_games": league, "games": games, "coverage": coverage, "snapshots": snaps}


META = {"feed_crosscheck": [], "exclusions": {}}


def test_wrong_roster_size_is_caught(tables):
    with pytest.raises(DataValidationError, match="players/game out of range"):
        validate(tables, META)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda t: {"player_games": pl.concat([t["player_games"], t["player_games"].head(1)])},
         "duplicate player-games"),
        (lambda t: {"player_games": t["player_games"].with_columns(ejected_at=pl.lit(None))},
         "ejected flag disagrees"),
        (lambda t: {"games": t["games"].with_columns(date=pl.col("date").dt.offset_by("3y"))},
         "outside its season"),
        (lambda t: {"coverage": t["coverage"], "player_games": t["player_games"].filter(
            pl.col("game_id") % 5 != 0)}, "coverage"),
    ],
)  # fmt: skip
def test_broken_data_is_rejected(tables, change, message):
    with pytest.raises(DataValidationError, match=message):
        validate(tables | change(tables), META)


def test_feed_disagreement_is_rejected(tables):
    row = {"season": 2024, "player_games_both": 100, "player_games_v2": 100, "ejected_agree": 0.9,
           "techs_agree": 1, "flagrant1_agree": 1, "flagrant2_agree": 1}  # fmt: skip
    with pytest.raises(DataValidationError, match="disagree on ejected"):
        validate(tables, META | {"feed_crosscheck": [row]})


def test_implied_but_unrecorded_ejection_is_marked_unverified():
    from ejection_lab.parse import EVENT_SCHEMA

    def ev(pid, kind, on_court=False):
        return {
            "game_id": 1, "period": 1, "elapsed": 60.0, "kind": kind, "person_id": pid,
            "role": "player", "side": "home", "name": "x", "on_court": on_court,
            "involvement": False, "margin": None,
        }  # fmt: skip

    events = pl.DataFrame(
        [ev(1, "play", True), ev(1, "tech"), ev(1, "tech"),
         ev(2, "play", True), ev(2, "tech"), ev(2, "tech"), ev(2, "ejection")],
        schema=EVENT_SCHEMA,
    )  # fmt: skip
    games = pl.DataFrame(
        {"game_id": [1], "home_id": [1], "away_id": [2], "home": ["A"], "away": ["B"]}
    )
    pg = dataset.build_player_games(events, games).sort("person_id")
    assert pg["label_status"].to_list() == ["unverified", "recorded"]
    assert pg["ejected"].to_list() == [False, True]  # never upgraded to a positive
