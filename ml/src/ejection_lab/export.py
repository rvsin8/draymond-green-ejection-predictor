"""Compact, versioned artifacts for the API. No pickles: parquet, JSON, text."""

from __future__ import annotations

import json
import platform
import shutil
from importlib.metadata import version

import lightgbm as lgb
import numpy as np
import polars as pl

from . import __version__, config
from .calibration import apply_daily
from .features import (
    INGAME_FEATURES,
    PREGAME_FEATURES,
    PRIOR_GAMES,
    add_targets,
    build_pregame,
    eligible,
    league_priors,
)
from .manifest_integrity import ArtifactMismatch as ArtifactMismatch
from .manifest_integrity import file_digest, required_paths, verify_before_loading
from .models import LightGBM, Logit, Platt, build_model, sigmoid
from .tune import load_tuned

ALL_TARGETS = (*config.PREGAME_TARGETS, config.INGAME_TARGET)


# --------------------------------------------------------------------------
# Portable model format
# --------------------------------------------------------------------------
class ServedModel:
    """Loads an exported model and explains it on the log-odds scale."""

    def __init__(self, spec: dict, booster: lgb.Booster | None):
        self.spec, self.booster = spec, booster
        self.features: list[str] = spec["features"]

    @classmethod
    def load(cls, target: str) -> ServedModel:
        folder = config.ARTIFACT_DIR / "models"
        spec = json.loads((folder / f"{target}.json").read_text())
        booster = None
        if spec["family"] == "lightgbm":
            booster = lgb.Booster(model_str=(folder / f"{target}.lgb.txt").read_text())
        return cls(spec, booster)

    def explain(self, rows: pl.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        """(probability, per-feature log-odds contribution vs an average row)."""
        x = rows.select(self.features).to_numpy().astype(np.float64)
        if self.booster is not None:
            shap = self.booster.predict(x, pred_contrib=True)
            contrib, base = shap[:, :-1], shap[:, -1] - self.spec["offset"]
        else:
            contrib = (x - self.spec["mean"]) / np.array(self.spec["scale"]) * self.spec["coef"]
            base = np.full(len(x), self.spec["intercept"])
        slope, intercept = self.spec["platt"]
        contrib = contrib * slope
        return sigmoid(contrib.sum(1) + base * slope + intercept), contrib


def export_model(model: Logit | LightGBM, target: str, platt: Platt, notes: dict) -> None:
    folder = config.ARTIFACT_DIR / "models"
    folder.mkdir(parents=True, exist_ok=True)
    spec = {"target": target, "features": model.features,
            "platt": [platt.slope, platt.intercept], **notes}  # fmt: skip
    if isinstance(model, LightGBM):
        spec |= {"family": "lightgbm", "offset": model.offset}
        (folder / f"{target}.lgb.txt").write_text(model.booster.model_to_string())
    elif isinstance(model, Logit):
        spec |= {
            "family": "logit", "mean": model.mean.tolist(), "scale": model.scale.tolist(),
            "coef": model.coef.tolist(), "intercept": model.intercept,
        }  # fmt: skip
    else:
        raise TypeError(f"{type(model).__name__} has no portable export")
    (folder / f"{target}.json").write_text(json.dumps(spec, indent=1) + "\n")


def scenario_family(report: dict) -> str:
    """Best *feature* model on validation; baselines cannot answer what-ifs."""
    models = report["validation"]["models"]
    return min(("logit", "lightgbm"), key=lambda m: models[m]["log_loss"])


def export_scenario_model(rows: pl.DataFrame, preds: pl.DataFrame, report: dict) -> None:
    """Refit on every completed season for forward-looking scenarios.

    No out-of-sample score exists for this refit; the rolling backtest of the
    same recipe is the evidence for it, and the spec says so.
    """
    target, family = report["target"], scenario_family(report)
    seasons = range(config.TRAIN_SEASONS[0], config.LAST_SEASON + 1)
    model = build_model(family, target, load_tuned(target)).fit(eligible(rows, seasons))
    platt, update = Platt(), None
    if target in config.DAILY_UPDATE_HALF_LIFE:
        update = {"half_life_game_dates": config.DAILY_UPDATE_HALF_LIFE[target],
                  "through": str(preds["date"].max())}  # fmt: skip
        platt.intercept = apply_daily(preds, target, family, update["half_life_game_dates"])[1]
    elif report["variant_columns"][family].startswith("cal_"):
        recent = preds.filter(
            (pl.col("season") > config.LAST_SEASON - config.CALIBRATION_WINDOW)
            & (pl.col("label_status") == "recorded")
        )
        platt.fit(recent[f"y_{target}"].to_numpy(), recent[f"raw_{family}"].to_numpy())
    export_model(model, target, platt, {
        "trained_on": [config.season_label(seasons[0]), config.season_label(config.LAST_SEASON)],
        "evaluation": "rolling-origin backtest of the same recipe; this refit is unscored",
        **({"daily_update": update} if update else {}),
    })  # fmt: skip


# --------------------------------------------------------------------------
# Manifest: ties models, tables and reports to one data version
# --------------------------------------------------------------------------
def _digests() -> dict[str, str]:
    files = {f"artifacts/{p.relative_to(config.ARTIFACT_DIR).as_posix()}": p
             for p in config.ARTIFACT_DIR.rglob("*") if p.is_file()}  # fmt: skip
    files.pop("artifacts/manifest.json", None)
    reports = [config.REPORT_DIR / "data_quality.json"]
    for folder in ("metrics", "tuning"):
        reports += (config.REPORT_DIR / folder).glob("*.json")
    files |= {f"reports/{p.relative_to(config.REPORT_DIR).as_posix()}": p for p in reports}
    files["data_manifest.json"] = config.MANIFEST_PATH
    return {k: file_digest(files[k]) for k in sorted(files)}


def write_manifest() -> None:
    manifest = {
        "package_version": __version__,
        "data": {"repository": config.UPSTREAM_REPO, "commit": config.UPSTREAM_COMMIT},
        "seasons": [config.FIRST_SEASON, config.LAST_SEASON],
        "test_seasons": list(config.TEST_SEASONS),
        "seed": config.SEED,
        "built_with": {"python": platform.python_version()}
        | {p: version(p) for p in ("lightgbm", "numpy", "polars", "scikit-learn", "scipy")},
        "sha256": _digests(),
    }
    (config.ARTIFACT_DIR / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n")


def check_manifest() -> dict:
    """Return the manifest, or raise if any file or setting has drifted from it."""
    manifest = verify_before_loading(
        config.ARTIFACT_DIR / "manifest.json",
        expected={
            "package_version": __version__,
            "data": {"repository": config.UPSTREAM_REPO, "commit": config.UPSTREAM_COMMIT},
            "seasons": [config.FIRST_SEASON, config.LAST_SEASON],
            "test_seasons": list(config.TEST_SEASONS),
            "seed": config.SEED,
        },
        required=required_paths(ALL_TARGETS),
        actual_digests=_digests,
    )
    problems = []
    for target in ALL_TARGETS:
        # A missing tree must not be parsed (or silently omitted from the package).
        try:
            spec = json.loads((config.ARTIFACT_DIR / "models" / f"{target}.json").read_text())
            if not isinstance(spec, dict) or spec.get("family") not in ("lightgbm", "logit"):
                raise ArtifactMismatch(f"{target}: unknown model family")
            if spec["family"] == "lightgbm" and (
                f"artifacts/models/{target}.lgb.txt" not in manifest["sha256"]
            ):
                raise ArtifactMismatch(f"{target}: missing LightGBM tree digest")
            model = ServedModel.load(target)
        except (OSError, ValueError, KeyError, lgb.basic.LightGBMError) as exc:
            raise ArtifactMismatch(f"{target}: invalid model artifact: {exc}") from exc
        features = INGAME_FEATURES if target == config.INGAME_TARGET else PREGAME_FEATURES
        if model.features != features or model.spec["target"] != target:
            problems.append(f"{target}: features differ from the code")
        if model.booster is not None and model.booster.feature_name() != features:
            problems.append(f"{target}: booster features differ from its spec")
    if problems:
        raise ArtifactMismatch("artifacts do not match their manifest: " + "; ".join(problems))
    return manifest


# --------------------------------------------------------------------------
# Serving tables
# --------------------------------------------------------------------------
def next_game_state(pg: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    """History columns as they stand after each player's last recorded game.

    Appends one empty placeholder game per recently active player and reuses
    the training feature code, so scenario inputs cannot drift from training.
    The placeholder's own values never enter its features (all are shifted).
    """
    season = config.LAST_SEASON + 1
    active = pg.filter(pl.col("season") == config.LAST_SEASON).sort("date")
    last = active.group_by("person_id", maintain_order=True).last()
    placeholder = last.with_columns(
        season=pl.lit(season, dtype=pg.schema["season"]),
        date=pg["date"].max() + pl.duration(days=100),
        game_id=pl.lit(-1, dtype=pl.Int64),
        playoffs=pl.lit(False),
        **{c: pl.lit(0, dtype=pg.schema[c]) for c in
           ("involvement", "fouls", "techs", "techs_other", "flagrant1", "flagrant2")},
        ejected=pl.lit(False),
        ejected_at=pl.lit(None, dtype=pl.Float64),
    ).select(pg.columns)  # fmt: skip
    # A distinct placeholder game per player keeps team joins one-to-one.
    placeholder = placeholder.with_columns(game_id=-pl.int_range(1, pl.len() + 1, dtype=pl.Int64))
    state = build_pregame(pl.concat([pg, placeholder])).filter(pl.col("game_id") < 0)
    keep = [
        "person_id", "team", "team_id", "season", "games_prior", "decay_weight",
        "k_ej", "k_tech", "k_flag", "d_ej", "d_tech", "d_flag", "mu_ej", "mu_tech", "mu_flag",
        "recent_fouls", "recent_involvement", "techs_last10", "last_tech_game", "last_ej_game",
    ]  # fmt: skip
    team = (
        pg.filter(pl.col("season") == config.LAST_SEASON)
        .group_by("game_id", "date", "team", "opp")
        .agg(techs=pl.col("techs").sum())
    )
    opp = team.select("game_id", opp="team", opp_techs="techs")
    team = (
        team.join(opp, on=["game_id", "opp"])
        .sort("team", "date")
        .group_by("team", maintain_order=True)
        .agg(
            team_techs_recent=pl.col("techs").cast(pl.Float64).ewm_mean(half_life=20).last(),
            draws_techs_recent=pl.col("opp_techs").cast(pl.Float64).ewm_mean(half_life=20).last(),
        )
    )
    return state.select(keep), team


def player_tables(pg: pl.DataFrame, names: pl.DataFrame, reports: dict):
    totals = [
        pl.len().alias("games"),
        pl.col("ejected").sum().cast(pl.Int32).alias("ejections"),
        pl.col("techs").sum().cast(pl.Int32).alias("technicals"),
        (pl.col("flagrant1") + pl.col("flagrant2")).sum().cast(pl.Int32).alias("flagrants"),
        (pl.col("techs") > 0).sum().cast(pl.Int32).alias("games_with_technical"),
        (pl.col("label_status") == "unverified").sum().cast(pl.Int32).alias("unverified_labels"),
    ]
    pg = pg.sort("date")
    seasons = (
        pg.group_by("person_id", "season")
        .agg(pl.col("team").unique(maintain_order=True).str.join("/"), *totals)
        .sort("person_id", "season")
    )
    players = (
        pg.group_by("person_id")
        .agg(
            pl.col("team").last(),
            pl.col("season").min().alias("first_season"),
            pl.col("season").max().alias("last_season"),
            *totals,
        )
        .join(names, on="person_id")
        # Two 1996-97 players are unnamed in every source file.
        .with_columns(
            pl.col("name").fill_null(pl.format("Unnamed player (NBA id {})", "person_id"))
        )
    )
    # Career posterior for the ejection rate under the final league prior.
    m = float(PRIOR_GAMES["ej"])
    mu = league_priors(add_targets(pg)).sort("season")["mu_ej"].last()
    from scipy.stats import beta

    k, n = players["ejections"].to_numpy(), players["games"].to_numpy()
    a, b = mu * m + k, (1 - mu) * m + n - k
    players = players.with_columns(
        rate_shrunk=pl.Series(a / (a + b)),
        rate_lo=pl.Series(beta.ppf(0.025, a, b)),
        rate_hi=pl.Series(beta.ppf(0.975, a, b)),
    ).sort("games", descending=True)
    return players, seasons


def export(tables: dict[str, pl.DataFrame], preds: dict[str, pl.DataFrame], reports: dict) -> None:
    out = config.ARTIFACT_DIR
    if (out / "tables").exists():
        shutil.rmtree(out / "tables")
    (out / "tables").mkdir(parents=True)
    key = ["game_id", "person_id"]
    pg = tables["player_games"]

    def write(name: str, table: pl.DataFrame) -> None:
        table.write_parquet(out / "tables" / f"{name}.parquet", compression="zstd",
                            compression_level=19)  # fmt: skip

    games = pg.filter(pl.col("season") >= config.BACKTEST_FIRST_SEASON).select(
        *key, "season", "date", "playoffs", "is_home", "team", "opp", "fouls", "techs",
        "flagrant1", "flagrant2", "ejected", pl.col("ejected_at").cast(pl.Float32), "label_status",
    )  # fmt: skip
    for t in config.PREGAME_TARGETS:
        cols = {f"p_{t}": reports[t]["served_column"]}
        if t == "ejection":
            cols["p_baseline"] = reports[t]["variant_columns"]["player_eb"]
        games = games.join(
            preds[t].select(*key, *[pl.col(c).round_sig_figs(4).cast(pl.Float32).alias(a)
                                    for a, c in cols.items()]),
            on=key, how="left",
        )  # fmt: skip
    write("player_games", games.sort("person_id", "date"))

    # Timelines: every player-game in the test seasons, and any earlier one
    # with a disciplinary event (the rest are flat lines).
    served = reports[config.INGAME_TARGET]["served_column"]
    notable = games.filter(
        (pl.col("season") >= config.TEST_SEASONS[0])
        | (pl.col("techs") > 0) | (pl.col("flagrant1") > 0) | (pl.col("flagrant2") > 0)
        | pl.col("ejected")
    ).select(key)  # fmt: skip
    write(
        "timelines",
        preds[config.INGAME_TARGET]
        .join(notable, on=key, how="semi")
        .sort("person_id", "game_id", "minute")
        .select(*key, pl.col("minute").cast(pl.UInt8),
                pl.col(served).round_sig_figs(3).cast(pl.Float32).alias("p"))
        .group_by(key, maintain_order=True)
        .agg("minute", "p"),
    )  # fmt: skip
    write(
        "events",
        tables["discipline_events"]
        .filter((pl.col("role") == "player") & (pl.col("kind") != "no_ejection"))
        .select(*key, "season", pl.col("elapsed").cast(pl.Float32), "kind")
        .sort("person_id", "game_id", "elapsed"),
    )
    players, seasons = player_tables(pg, tables["players"], reports)
    write("players", players)
    write("player_seasons", seasons)
    state, team = next_game_state(pg)
    write("player_state", state)
    write("team_state", team)
