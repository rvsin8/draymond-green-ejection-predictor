import polars as pl
import pytest

from ejection_lab import parse


def v2_rows(*rows: dict) -> pl.DataFrame:
    blank = {c: "0" for c in parse.V2_COLUMNS} | {
        "GAME_ID": "20300001", "PERIOD": "1", "PCTIMESTRING": "12:00", "SCOREMARGIN": "",
        "PLAYER1_NAME": "", "PLAYER2_NAME": "", "PLAYER3_NAME": "",
    }  # fmt: skip
    return pl.DataFrame([blank | {k: str(v) for k, v in r.items()} for r in rows])


def foul(action, pid=10, side=4, **extra):
    return {
        "EVENTMSGTYPE": 6, "EVENTMSGACTIONTYPE": action, "PERSON1TYPE": side,
        "PLAYER1_ID": pid, "PLAYER1_NAME": f"Player {pid}", **extra,
    }  # fmt: skip


def kinds(events, pid):
    return events.filter(pl.col("person_id") == pid)["kind"].to_list()


@pytest.mark.parametrize(
    ("period", "clock", "expected"),
    [(1, "12:00", 0), (1, "0:00", 720), (4, "0:30", 2850), (5, "5:00", 2880), (6, "0:00", 3480)],
)
def test_elapsed_handles_regulation_and_overtime(period, clock, expected):
    ev = parse.parse_v2(v2_rows(foul(1, PERIOD=period, PCTIMESTRING=clock)))
    assert ev["elapsed"][0] == expected


def test_v2_separates_counting_technicals_from_administrative_ones():
    ev = parse.parse_v2(
        v2_rows(foul(11, 1), foul(17, 2), foul(13, 3), foul(18, 4), foul(32, 5), foul(19, 6))
    )
    assert [kinds(ev, i)[0] for i in range(1, 7)] == [
        "tech", "tech_other", "tech_other", "tech_other", "tech_other", "tech",
    ]  # fmt: skip


def test_v2_double_technical_penalises_both_players():
    ev = parse.parse_v2(v2_rows(foul(16, 1, PERSON2TYPE=5, PLAYER2_ID=2, PLAYER2_NAME="Player 2")))
    assert kinds(ev, 1) == ["tech"] and kinds(ev, 2) == ["tech"]


def test_v2_fouled_player_is_not_penalised():
    ev = parse.parse_v2(v2_rows(foul(15, 1, PERSON2TYPE=5, PLAYER2_ID=2, PLAYER2_NAME="Player 2")))
    assert kinds(ev, 1) == ["flagrant2"] and kinds(ev, 2) == ["play"]


def test_v2_no_ejection_review_is_not_an_ejection():
    rows = [{**foul(a, 1), "EVENTMSGTYPE": 11} for a in (0, 1, 4)]
    assert kinds(parse.parse_v2(v2_rows(*rows)), 1) == ["no_ejection", "ejection", "ejection"]


def test_v2_coach_is_not_a_player_and_id_zero_is_a_placeholder():
    ev = parse.parse_v2(v2_rows(foul(11, 99, side=6), foul(1, 0, side=4)))
    assert ev.filter(pl.col("person_id") == 99)["role"].to_list() == ["coach"]
    assert ev.filter(pl.col("person_id") == 0)["role"].to_list() == ["other"]
    assert not ev.filter(pl.col("person_id") == 0)["on_court"].any()


def v3_rows(*rows: tuple) -> pl.DataFrame:
    """(personId, playerName, teamId, actionType, subType, description)"""
    return pl.DataFrame(
        [
            {
                "gameId": "22500001", "clock": "PT05M00.00S", "period": "1", "teamId": str(team),
                "personId": str(pid), "playerName": name,
                "playerNameI": f"X. {name}" if name else "", "scoreHome": "", "scoreAway": "",
                "location": "", "description": desc, "actionType": a, "subType": s,
            }
            for pid, name, team, a, s, desc in rows
        ]
    )  # fmt: skip


GAMES = pl.DataFrame({"game_id": [22500001], "home_id": [100], "away_id": [200]})


def test_v3_double_technical_second_player_resolved_despite_accents():
    ev = parse.parse_v3(
        v3_rows(
            (2, "Dončić", 200, "Rebound", "", "Doncic REBOUND (Off:0 Def:1)"),
            (1, "Brooks", 100, "Foul", "Double Technical",
             "Double Technical - Brooks, Doncic (B.Adair)"),
        ),
        GAMES,
    )  # fmt: skip
    assert "tech" in kinds(ev, 1) and "tech" in kinds(ev, 2)


def test_v3_ambiguous_surname_is_dropped_not_guessed():
    ev = parse.parse_v3(
        v3_rows(
            (2, "Williams", 200, "Made Shot", "", "Williams 3PT"),
            (3, "Williams", 200, "Made Shot", "", "Williams 3PT"),
            (1, "Brooks", 100, "Foul", "Double Technical",
             "Double Technical - Brooks, Williams (B.Adair)"),
        ),
        GAMES,
    )  # fmt: skip
    assert "tech" not in kinds(ev, 2) + kinds(ev, 3)


def test_v3_coach_ejection_is_not_a_player_ejection():
    ev = parse.parse_v3(
        v3_rows((1320, "", 0, "Ejection", "Other", "Rick Carlisle Ejection:Other")), GAMES
    )
    assert ev["role"].to_list() == ["coach"]
