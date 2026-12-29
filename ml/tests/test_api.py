"""API contract tests against the committed serving artifacts."""

import shutil

import numpy as np
import polars as pl
import pytest

from ejection_lab import config

if not (config.ARTIFACT_DIR / "tables").exists():
    pytest.skip("serving artifacts not built", allow_module_level=True)

from fastapi.testclient import TestClient

from ejection_lab import api as api_module
from ejection_lab.api import app, create_app, store
from ejection_lab.export import ArtifactMismatch, check_manifest
from ejection_lab.report import write_markdown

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
    same_time = [e["kind"] for e in t["events"] if e["minute"] == out]
    assert same_time[-1] == "ejection"


def test_coverage_counts_only_games_with_play_by_play():
    t = get("/data-quality")["totals"]
    assert (t["games"], t["scheduled_games"]) == (37_983, 37_986)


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


def test_every_player_has_a_usable_name():
    names = store().players["name"]
    assert names.null_count() == 0 and (names.str.len_chars() > 2).all()
    unnamed = store().players.filter(pl.col("name").str.starts_with("Unnamed"))
    for pid in unnamed["person_id"]:
        assert get(f"/players/{pid}")["name"].endswith(f"{pid})")


def test_scenarios_are_scored_by_the_exported_model():
    """Recompute API answers from the files on disk, for every target."""
    import json

    import lightgbm as lgb

    for target in config.PREGAME_TARGETS:
        r = post("/scenario/pregame", {"player_id": BROOKS, "target": target, "season_techs": 5})
        folder = config.ARTIFACT_DIR / "models"
        spec = json.loads((folder / f"{target}.json").read_text())
        rows = api_module._state_row(BROOKS).with_columns(
            is_home=pl.lit(True), playoffs=pl.lit(False), rest_days=pl.lit(2),
            season_day=pl.lit(60), season_techs=pl.lit(5),
        )  # fmt: skip
        x = api_module.finish(rows).select(spec["features"]).to_numpy().astype(float)
        if spec["family"] == "lightgbm":
            booster = lgb.Booster(model_file=str(folder / f"{target}.lgb.txt"))
            z = booster.predict(x, raw_score=True)[0] - spec["offset"]
        else:
            z = ((x[0] - spec["mean"]) / spec["scale"]) @ spec["coef"] + spec["intercept"]
        slope, intercept = spec["platt"]
        assert r["probability"] == pytest.approx(1 / (1 + np.exp(-(slope * z + intercept))))


def test_every_target_reports_all_three_model_families():
    for target, report in store().metrics.items():
        assert {"logit", "lightgbm", report["reference_model"]} <= set(report["test"]["models"])
        assert set(report["trees_vs_logit"]["outcome"]) == {"log_loss", "brier", "pr_auc"}, target


def test_results_page_matches_the_metrics_files(tmp_path, monkeypatch):
    committed = (config.REPORT_DIR / "RESULTS.md").read_text()
    (tmp_path / "metrics").symlink_to(config.REPORT_DIR / "metrics")
    monkeypatch.setattr(config, "REPORT_DIR", tmp_path)
    write_markdown()
    assert (tmp_path / "RESULTS.md").read_text() == committed


@pytest.mark.parametrize("victim", ["models/ejection.json", "tables/players.parquet"])
def test_tampered_or_stale_artifacts_are_refused(tmp_path, monkeypatch, victim):
    copy = tmp_path / "artifacts"
    shutil.copytree(config.ARTIFACT_DIR, copy)
    monkeypatch.setattr(config, "ARTIFACT_DIR", copy)
    check_manifest()
    path = copy / victim
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ArtifactMismatch, match=victim):
        check_manifest()


def test_mismatched_artifacts_stop_the_server_before_it_serves(monkeypatch):
    def refuse():
        raise ArtifactMismatch("stale")

    monkeypatch.setattr("ejection_lab.api.store", refuse)
    with pytest.raises(ArtifactMismatch), TestClient(create_app()):
        pass


def test_only_ejection_models_use_the_daily_update_and_say_so():
    for target, report in store().metrics.items():
        updated = target in config.DAILY_UPDATE_HALF_LIFE
        assert report["served_column"].startswith("day_") == updated
        assert bool(report.get("daily_update")) == updated
        assert not report["variant_columns"][report["reference_model"]].startswith("day_")
        if updated:
            assert report["daily_update"]["chosen_after_test_results_were_known"]


def test_corrupted_package_is_refused_before_models_or_tables_parse(tmp_path, monkeypatch):
    """A corrupt native artifact must not reach the parsers even at startup."""
    from ejection_lab.export import ServedModel

    copy = tmp_path / "artifacts"
    shutil.copytree(config.ARTIFACT_DIR, copy)
    monkeypatch.setattr(config, "ARTIFACT_DIR", copy)
    (copy / "models/ejection.lgb.txt").write_text("not a LightGBM model")

    def unsafe(*args, **kwargs):
        pytest.fail("corrupted package reached a native parser")

    monkeypatch.setattr(ServedModel, "load", unsafe)
    monkeypatch.setattr(pl, "read_parquet", unsafe)
    with pytest.raises(ArtifactMismatch, match=r"ejection\.lgb\.txt"):
        api_module.Store()
