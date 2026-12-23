"""Shared fixtures.

Everything generated here is SYNTHETIC and exists only to exercise code paths.
It is never written to reports/ or artifacts/, and no model shipped with the
project is trained on it.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import polars as pl
import pytest


def synthetic_player_games(seasons=range(1996, 2003), teams=6, roster=6, rounds=24, seed=1):
    """A small league with stable per-player technical and ejection rates."""
    rng = np.random.default_rng(seed)
    tech_rate = rng.beta(1, 12, size=teams * roster)
    rows, game_id = [], 0
    for season in seasons:
        for r in range(rounds):
            day = date(season, 11, 1) + timedelta(days=int(r * 3))
            order = rng.permutation(teams)
            for a, b in zip(order[::2], order[1::2], strict=True):
                game_id += 1
                for team, opp, home in ((a, b, True), (b, a, False)):
                    for i in range(roster):
                        pid = int(team * roster + i + 1)
                        techs = int(rng.random() < tech_rate[pid - 1])
                        techs += int(techs and rng.random() < 0.25)
                        ejected = techs >= 2
                        rows.append(
                            {
                                "game_id": game_id, "person_id": pid,
                                "involvement": int(rng.poisson(10)), "fouls": int(rng.poisson(2)),
                                "techs": techs, "techs_other": 0,
                                "flagrant1": int(rng.random() < 0.02), "flagrant2": 0,
                                "ejected": ejected, "ejected_at": 2000.0 if ejected else None,
                                "label_status": "recorded", "date": day, "season": season,
                                "playoffs": False, "is_home": home,
                                "team_id": int(team), "opp_id": int(opp),
                                "team": f"T{team}", "opp": f"T{opp}", "feed": "synthetic",
                            }
                        )  # fmt: skip
    return pl.DataFrame(rows, schema_overrides={"ejected_at": pl.Float64}, infer_schema_length=None)


@pytest.fixture(scope="session")
def league() -> pl.DataFrame:
    return synthetic_player_games()
