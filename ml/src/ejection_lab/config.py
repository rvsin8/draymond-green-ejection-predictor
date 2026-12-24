"""Single source of truth for data versions, splits, targets and rules.

Season labels are the *starting* year: 2025 means 2025-26.
"""

from __future__ import annotations

import os
from pathlib import Path

ML_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = Path(os.environ.get("EJECTION_LAB_DATA", ML_ROOT / "data"))
ARTIFACT_DIR = Path(os.environ.get("EJECTION_LAB_ARTIFACTS", ML_ROOT / "artifacts"))
REPORT_DIR = ML_ROOT / "reports"
MANIFEST_PATH = ML_ROOT / "data_manifest.json"

# --- Upstream -------------------------------------------------------------
UPSTREAM_REPO = "https://github.com/shufinskiy/nba_data"
UPSTREAM_COMMIT = "46488f0f8e1cab58fc1256511ea808166a443a15"
UPSTREAM_LICENSE = "Apache-2.0"

FIRST_SEASON = 1996
LAST_SEASON = 2025
SEASONS = tuple(range(FIRST_SEASON, LAST_SEASON + 1))
# The v2 play-by-play feed has structured ids for every participant, so it is
# preferred. Upstream has no v2 file after 2024-25; 2025-26 uses the v3 feed.
LAST_V2_SEASON = 2024
# Seasons where both feeds exist and are parsed twice to measure adapter drift.
V3_CROSSCHECK_SEASONS = (2023, 2024)

# Regular-season games actually scheduled/played, used for coverage checks.
EXPECTED_REGULAR_GAMES = {
    **{s: 1189 for s in range(1996, 2004)},
    **{s: 1230 for s in range(2004, 2026)},
    1998: 725,  # lockout, 50 games per team
    2011: 990,  # lockout, 66 games per team
    2012: 1229,  # BOS-IND cancelled after the Boston Marathon bombing
    2019: 1059,  # COVID-19: 971 before the hiatus + 88 seeding games
    2020: 1080,  # 72-game season
}

# Verified oddities in the source, removed with a reason instead of silently.
KNOWN_BAD_PLAYER_GAMES = {
    # The last 51.9 s of MIA-ATL (2007-12-19) were replayed on 2008-03-08, after
    # Shawn Marion had been traded to Miami. The feed files his replay minutes
    # under the original date, when he played for Phoenix.
    (20700367, 1890): "replayed game: player was on another team on the listed date",
}

# --- Chronological split --------------------------------------------------
BURN_IN_SEASONS = (1996,)  # history features only, never a training row
TRAIN_SEASONS = tuple(range(1997, 2018))  # 1997-98 .. 2017-18
VALID_SEASONS = (2018, 2019, 2020)  # tuning, calibration, model selection
TEST_SEASONS = (2021, 2022, 2023, 2024, 2025)  # reported, never tuned on
BACKTEST_FIRST_SEASON = 2000  # first rolling-origin fold
CALIBRATION_WINDOW = 3  # prior out-of-sample folds used to fit calibrators

# Targets whose level is re-centred after every game date, with the number of game
# dates over which a past date loses half its weight. Chosen by the project owner
# after the first test results were known: verification/CALIBRATION_PROTOCOL.md.
DAILY_UPDATE_HALF_LIFE = {"ejection": 80, "ejection_rest_of_game": 80}
DAILY_UPDATE_MODELS = ("logit", "lightgbm")  # baselines stay plain historical rates

# --- Targets --------------------------------------------------------------
PREGAME_TARGETS = ("ejection", "technical", "flagrant")
INGAME_TARGET = "ejection_rest_of_game"
SNAPSHOT_MINUTES = (6, 12, 18, 24, 30, 36, 42)

SEED = 20251015
# LightGBM threads per process. Keep processes x threads <= cores: oversubscribed
# OpenMP threads spin and slow training by an order of magnitude.
THREADS = int(os.environ.get("EJECTION_LAB_THREADS", os.cpu_count() or 1))

SPOTLIGHT_PLAYERS = {
    203110: "Draymond Green",
    1628415: "Dillon Brooks",
    1629029: "Luka Dončić",
    739: "Rasheed Wallace",
}


def season_label(season: int) -> str:
    return f"{season}-{(season + 1) % 100:02d}"
