"""Model families, from a constant to gradient boosting.

    league_rate     recent league base rate; ignores the player entirely
    player_rate     player's own career frequency, no pooling
    player_eb       beta-binomial shrinkage of the player toward the league
    logit_context   league-wide logistic model without player history
    logit           L2 logistic model on every pregame feature
    logit_player    logistic model with a penalised intercept per player
                    (hierarchical: the ridge penalty is a Gaussian prior)
    lightgbm        gradient-boosted trees on every pregame feature

All models return probabilities on the natural scale. Imbalance handling, when
used, happens inside `fit` on training rows only, and predictions are mapped
back to the original base rate before anyone scores them.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import lightgbm as lgb
import numpy as np
import polars as pl
from scipy import sparse
from sklearn.linear_model import LogisticRegression

from . import config, metrics
from .features import CONTEXT_FEATURES, INGAME_FEATURES, MATCHUP_FEATURES, PREGAME_FEATURES

# scikit-learn compares `tol` with the gradient of the *mean* loss. With 0.26%
# positives spread over 2,000 players, one player's share of that gradient is
# ~1e-5, so the default 1e-4 stops before any player effect is learned.
TOL = 1e-7

SHORT = {"ejection": "ej", "technical": "tech", "flagrant": "flag"}


def sigmoid(z):
    return 1 / (1 + np.exp(-z))


def logit(p):
    p = metrics.clip(p)
    return np.log(p) - np.log1p(-p)


# --------------------------------------------------------------------------
# Imbalance handling
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class Imbalance:
    """`none`, `balanced` (positive class weight) or `downsample` (negatives).

    `offset` is the log-odds shift that undoes the changed base rate:
    keeping a fraction r of negatives inflates the odds by 1/r, and weighting
    positives by w inflates them by w.
    """

    kind: str = "none"
    keep: float = 0.1

    def apply(self, y: np.ndarray, seed: int) -> tuple[np.ndarray, np.ndarray | None, float]:
        rows = np.arange(len(y))
        if self.kind == "none":
            return rows, None, 0.0
        if self.kind == "balanced":
            w_pos = (len(y) - y.sum()) / max(y.sum(), 1)
            return rows, np.where(y == 1, w_pos, 1.0), float(np.log(w_pos))
        if self.kind == "downsample":
            rng = np.random.default_rng(seed)
            kept = rows[(y == 1) | (rng.random(len(y)) < self.keep)]
            return kept, None, float(-np.log(self.keep))
        raise ValueError(self.kind)


# --------------------------------------------------------------------------
# Baselines
# --------------------------------------------------------------------------
@dataclass
class LeagueRate:
    target: str

    def fit(self, train: pl.DataFrame) -> LeagueRate:
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        return rows[f"mu_{SHORT[self.target]}"].to_numpy()


@dataclass
class PlayerRate:
    """Raw k/n. Falls back to the league rate only for a player's first game."""

    target: str

    def fit(self, train: pl.DataFrame) -> PlayerRate:
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        s = SHORT[self.target]
        n = rows["games_prior"].to_numpy().astype(float)
        k, mu = rows[f"k_{s}"].to_numpy(), rows[f"mu_{s}"].to_numpy()
        return np.where(n > 0, k / np.maximum(n, 1), mu)


@dataclass
class PlayerEB:
    """Posterior mean under Beta(mu*m, (1-mu)*m); m is fitted on training rows."""

    target: str
    m: float | None = None

    def fit(self, train: pl.DataFrame) -> PlayerEB:
        y = train[f"y_{self.target}"].to_numpy()
        grid = np.geomspace(5, 5000, 40)
        losses = [metrics.log_loss(y, PlayerEB(self.target, m).predict(train)) for m in grid]
        self.m = float(grid[int(np.argmin(losses))])
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        s = SHORT[self.target]
        n = rows["games_prior"].to_numpy().astype(float)
        k, mu = rows[f"k_{s}"].to_numpy(), rows[f"mu_{s}"].to_numpy()
        return (k + self.m * mu) / (n + self.m)


@dataclass
class StateFrequency:
    """In-game baseline: historical rate by minute x technicals x flagrants."""

    pseudo: float = 200.0
    table: dict = field(default_factory=dict)

    @staticmethod
    def _keys(rows: pl.DataFrame) -> np.ndarray:
        return (
            rows["minute"].to_numpy().astype(int) * 100
            + np.minimum(rows["g_techs"].to_numpy().astype(int), 1) * 10
            + np.minimum(rows["g_flagrants"].to_numpy().astype(int), 1)
        )

    def fit(self, train: pl.DataFrame) -> StateFrequency:
        y, keys = train[f"y_{config.INGAME_TARGET}"].to_numpy(), self._keys(train)
        overall = y.mean()
        for key in np.unique(keys):
            hit = keys == key
            self.table[int(key)] = (y[hit].sum() + self.pseudo * overall) / (
                hit.sum() + self.pseudo
            )
        self.table[-1] = overall
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        return np.array([self.table.get(int(k), self.table[-1]) for k in self._keys(rows)])


# --------------------------------------------------------------------------
# Learned models
# --------------------------------------------------------------------------
@dataclass
class Logit:
    target: str
    features: list[str]
    C: float = 0.01
    imbalance: Imbalance = Imbalance()
    seed: int = config.SEED
    mean: np.ndarray | None = None
    scale: np.ndarray | None = None
    coef: np.ndarray | None = None
    intercept: float = 0.0

    def fit(self, train: pl.DataFrame) -> Logit:
        y = train[f"y_{self.target}"].to_numpy()
        rows, weight, offset = self.imbalance.apply(y, self.seed)
        x = train.select(self.features).to_numpy()[rows].astype(np.float64)
        self.mean, scale = x.mean(0), x.std(0)
        self.scale = np.where(scale > 1e-9, scale, 1.0)
        model = LogisticRegression(alpha=1 / self.C, max_iter=2000, tol=TOL)
        model.fit((x - self.mean) / self.scale, y[rows], sample_weight=weight)
        self.coef = model.coef_[0]
        self.intercept = float(model.intercept_[0]) - offset
        return self

    def contributions(self, rows: pl.DataFrame) -> np.ndarray:
        """Log-odds contribution of each feature relative to the average row."""
        x = rows.select(self.features).to_numpy().astype(np.float64)
        return (x - self.mean) / self.scale * self.coef

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        return sigmoid(self.contributions(rows).sum(1) + self.intercept)


@dataclass
class LogitPlayer:
    """Logistic regression with one ridge-penalised intercept per player."""

    target: str
    features: list[str]
    C: float = 0.1
    players: np.ndarray | None = None
    mean: np.ndarray | None = None
    scale: np.ndarray | None = None
    model: LogisticRegression | None = None

    def _design(self, rows: pl.DataFrame) -> sparse.csr_matrix:
        x = (rows.select(self.features).to_numpy().astype(np.float64) - self.mean) / self.scale
        ids = rows["person_id"].to_numpy()
        pos = np.clip(np.searchsorted(self.players, ids), 0, len(self.players) - 1)
        known = self.players[pos] == ids  # unseen players get a zero intercept
        r = np.flatnonzero(known)
        onehot = sparse.csr_matrix(
            (np.ones(len(r)), (r, pos[known])), shape=(len(ids), len(self.players))
        )
        return sparse.hstack([sparse.csr_matrix(x), onehot], format="csr")

    def fit(self, train: pl.DataFrame) -> LogitPlayer:
        x = train.select(self.features).to_numpy().astype(np.float64)
        self.mean, scale = x.mean(0), x.std(0)
        self.scale = np.where(scale > 1e-9, scale, 1.0)
        self.players = np.unique(train["person_id"].to_numpy())
        # Newton needs ~10 steps here; L-BFGS needs hundreds for the same optimum.
        self.model = LogisticRegression(
            alpha=1 / self.C, solver="newton-cholesky", max_iter=100, tol=TOL
        )
        self.model.fit(self._design(train), train[f"y_{self.target}"].to_numpy())
        return self

    def predict(self, rows: pl.DataFrame) -> np.ndarray:
        return self.model.predict_proba(self._design(rows))[:, 1]


@dataclass
class LightGBM:
    target: str
    features: list[str]
    params: dict = field(default_factory=dict)
    rounds: int = 200
    imbalance: Imbalance = Imbalance()
    seed: int = config.SEED
    threads: int = config.THREADS
    booster: lgb.Booster | None = None
    offset: float = 0.0

    def _params(self) -> dict:
        return {
            "objective": "binary",
            "verbosity": -1,
            "num_threads": self.threads,
            "seed": self.seed,
            "deterministic": True,
            "force_row_wise": True,
            "learning_rate": 0.03,
            "num_leaves": 7,
            "min_data_in_leaf": 1000,
            "feature_fraction": 0.7,
            "lambda_l2": 10.0,
            **self.params,
        }

    def fit(self, train: pl.DataFrame) -> LightGBM:
        y = train[f"y_{self.target}"].to_numpy()
        rows, weight, self.offset = self.imbalance.apply(y, self.seed)
        x = train.select(self.features).to_numpy()[rows]
        data = lgb.Dataset(x, y[rows], weight=weight, feature_name=self.features)
        self.booster = lgb.train(self._params(), data, num_boost_round=self.rounds)
        return self

    def predict(self, rows: pl.DataFrame, rounds: int | None = None) -> np.ndarray:
        raw = self.booster.predict(
            rows.select(self.features).to_numpy(), raw_score=True, num_iteration=rounds
        )
        return sigmoid(raw - self.offset)


@dataclass
class Platt:
    """Logit-linear recalibration, fitted on earlier out-of-sample predictions."""

    slope: float = 1.0
    intercept: float = 0.0

    def fit(self, y: np.ndarray, p: np.ndarray) -> Platt:
        model = LogisticRegression(alpha=1e-6, max_iter=500, tol=1e-10).fit(logit(p)[:, None], y)
        self.slope, self.intercept = float(model.coef_[0, 0]), float(model.intercept_[0])
        return self

    def predict(self, p: np.ndarray) -> np.ndarray:
        return sigmoid(self.slope * logit(p) + self.intercept)


LEAGUE_WIDE_FEATURES = CONTEXT_FEATURES + [f for f in MATCHUP_FEATURES if f != "h2h_tech_excess"]


def build_model(name: str, target: str, tuned: dict, threads: int = config.THREADS):
    """Construct an unfitted model using hyperparameters chosen on validation."""
    features = INGAME_FEATURES if target == config.INGAME_TARGET else PREGAME_FEATURES
    imbalance = lambda t: Imbalance(**t["imbalance"]) if "imbalance" in t else Imbalance()  # noqa: E731
    t = tuned.get(name, {})
    if name == "league_rate":
        return LeagueRate(target)
    if name == "player_rate":
        return PlayerRate(target)
    if name == "player_eb":
        return PlayerEB(target)
    if name == "state_frequency":
        return StateFrequency()
    if name == "logit_context":
        return Logit(target, LEAGUE_WIDE_FEATURES, C=t.get("C", 0.01))
    if name == "logit":
        return Logit(target, features, C=t.get("C", 0.01), imbalance=imbalance(t))
    if name == "logit_player":
        return LogitPlayer(target, LEAGUE_WIDE_FEATURES, C=t.get("C", 0.1))
    if name == "lightgbm":
        return LightGBM(
            target, features, params=t.get("params", {}), rounds=t.get("rounds", 200),
            imbalance=imbalance(t), threads=threads,
        )  # fmt: skip
    raise ValueError(name)


PREGAME_MODELS = (
    "league_rate", "player_rate", "player_eb",
    "logit_context", "logit", "logit_player", "lightgbm",
)  # fmt: skip
INGAME_MODELS = ("state_frequency", "logit", "lightgbm")
