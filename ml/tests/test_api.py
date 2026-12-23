"""API contract tests against the committed serving artifacts."""

import numpy as np
import polars as pl
import pytest

from ejection_lab import config

if not (config.ARTIFACT_DIR / "tables").exists():
    pytest.skip("serving artifacts not built", allow_module_level=True)

from fastapi.testclient import TestClient

from ejection_lab.api import app, store

DRAYMOND, BROOKS, LUKA, SHEED = config.SPOTLIGHT_PLAYERS
client = TestClient(app)
V1 = "/api/v1"


def get(path, status=200, **params):
    r = client.get(V1 + path, params=params)
    assert r.status_code == status, r.text
    return r.json()


def post(path, body, status=200):
    r = client.post(V1 + path, json=body)
    assert r.status_code == status, r.text
    return r.json()


def test_meta_never_claims_live_forecasts():
    meta = get("/meta")
    assert meta["live_forecasts"] is False
    assert "not live forecasts" in meta["disclaimer"]
    assert len(meta["source"]["commit"]) == 40


def test_search_ignores_accents_and_case():
    for q in ("doncic", "Dončić", "LUKA DON"):
        assert LUKA in [p["player_id"] for p in get("/players", q=q)]
    assert get("/players", q="zzzz") == []


def test_spotlight_names_match_ids():
    for pid, name in config.SPOTLIGHT_PLAYERS.items():
        assert get(f"/players/{pid}")["name"] == name


def test_player_detail_is_consistent():
    p = get(f"/players/{SHEED}")
    assert p["history_truncated"] and not p["scenario_available"]
    assert sum(s["ejections"] for s in p["seasons"]) == p["ejections"]
    assert sum(s["games"] for s in p["seasons"]) == p["games"]
    lo, hi = p["ejection_rate"]["ci95"]
    assert lo < p["ejection_rate"]["shrunk"] < hi


def test_games_are_labelled_backtests():
    games = get(f"/players/{DRAYMOND}/games", season=2023)
    assert games and all(g["kind"] == "backtest" for g in games)
    assert all(0 < g["p_ejection"] < 1 for g in games)
    assert [g["date"] for g in games] == sorted(g["date"] for g in games)


def test_timeline_stops_after_an_ejection():
    game = next(g for g in get(f"/players/{DRAYMOND}/games", season=2023) if g["ejected"])
    t = get(f"/players/{DRAYMOND}/games/{game['game_id']}/timeline")
    out = next(e["minute"] for e in t["events"] if e["kind"] == "ejection")
    assert all(p["minute"] < out for p in t["points"])


def test_compare_preserves_order_and_limits():
    assert [p["player_id"] for p in get("/compare", ids=[BROOKS, SHEED])] == [BROOKS, SHEED]
    get("/compare", 422, ids=[BROOKS])


def test_unknown_things_are_404():
    get("/players/1", 404)
    get("/players/1/games", 404)
    get(f"/players/{DRAYMOND}/games/1/timeline", 404)


@pytest.mark.parametrize("target", [*config.PREGAME_TARGETS, config.INGAME_TARGET])
def test_backtest_reports_are_complete(target):
    r = get(f"/backtest/{target}")
    assert r["test"]["seasons"] == list(config.TEST_SEASONS)
    assert not set(r["validation"]["seasons"]) & set(r["test"]["seasons"])
    assert r["served_model"] in r["test"]["models"]


def test_pregame_scenario_is_labelled_and_plausible():
    r = post("/scenario/pregame", {"player_id": DRAYMOND, "opponent": "BOS"})
    assert r["kind"] == "scenario" and "Hypothetical" in r["note"]
    assert 0 < r["probability"] < 0.25
    assert r["relative_risk"] == pytest.approx(r["probability"] / r["league_rate"])


def test_a_first_technical_raises_in_game_risk():
    base = {"player_id": DRAYMOND, "minute": 24}
    clean = post("/scenario/in-game", base)["probability"]
    warned = post("/scenario/in-game", base | {"technicals": 1})["probability"]
    assert warned > 2 * clean


@pytest.mark.parametrize(
    ("path", "body", "status"),
    [
        ("/scenario/pregame", {"player_id": SHEED}, 409),
        ("/scenario/pregame", {"player_id": DRAYMOND, "opponent": "ZZZ"}, 422),
        ("/scenario/pregame", {"player_id": DRAYMOND, "rest_days": 0}, 422),
        ("/scenario/in-game", {"player_id": DRAYMOND, "technicals": 2}, 422),
        ("/scenario/in-game", {"player_id": DRAYMOND, "minute": 25}, 422),
        (
            "/scenario/in-game",
            {"player_id": DRAYMOND, "minute": 12, "minutes_since_discipline": 20},
            422,
        ),
    ],
)
def test_bad_scenarios_are_rejected(path, body, status):
    post(path, body, status)


def test_stored_predictions_reproduce_reported_test_metrics():
    """The numbers in the report must come from the numbers being served."""
    from ejection_lab import metrics

    games = store().games.filter(
        pl.col("season").is_in(config.TEST_SEASONS) & (pl.col("label_status") == "recorded")
    )
    y = games["ejected"].to_numpy().astype(int)
    p = games["p_ejection"].to_numpy().astype(np.float64)
    report = store().metrics["ejection"]
    served = report["test"]["models"][report["served_model"]]
    assert len(y) == served["n"] and y.sum() == served["positives"]
    assert metrics.log_loss(y, p) == pytest.approx(served["log_loss"], rel=1e-3)
    assert metrics.brier(y, p) == pytest.approx(served["brier"], rel=1e-3)


def test_openapi_documents_every_route():
    paths = client.get("/openapi.json").json()["paths"]
    assert {f"{V1}/players", f"{V1}/scenario/pregame", f"{V1}/data-quality"} <= set(paths)
