# ejection-lab: data pipeline, models and API

Python package behind NBA Ejection Lab. Results: [`reports/RESULTS.md`](reports/RESULTS.md).
Per-season coverage: [`reports/data_quality.json`](reports/data_quality.json).

## Run it

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/). From this directory:

```bash
uv sync --locked
```

Serve the committed artifacts (no data download needed), with interactive docs at
<http://localhost:8000/docs>:

```bash
uv run uvicorn ejection_lab.api:app --port 8000
```

Test and lint:

```bash
uv run pytest
```

```bash
uv run ruff check . && uv run ruff format --check .
```

Rebuild everything from the source archives:

```bash
uv run ejection-lab all
```

Each step can also run alone: `fetch`, `build`, `features`, `tune`, `backtest`, `evaluate`,
`export`. `--target` limits the modelling steps to one target; `--source-dir` reuses an existing
clone of the source repository.
Raw and intermediate data go to `data/`, which git ignores.

Environment variables: `EJECTION_LAB_DATA` (data directory), `EJECTION_LAB_ARTIFACTS` (artifact
directory), `EJECTION_LAB_THREADS` (threads per model fit), `EJECTION_LAB_CORS_ORIGINS`
(comma-separated origins), `EJECTION_LAB_STATIC` (a built frontend to serve next to the API).

## Data provenance

Everything comes from [`shufinskiy/nba_data`](https://github.com/shufinskiy/nba_data)
(Apache-2.0), pinned to one commit in `src/ejection_lab/config.py`. `data_manifest.json` lists all
124 archives with their SHA-256, and `fetch` fails on any mismatch. That project republishes NBA.com
play-by-play and shot data. Its licence covers the compilation; NBA.com's own terms apply to the
underlying data, so check them before any commercial use.

| Archive | Used for |
|---|---|
| `nbastats_*` (play-by-play v2), 1996-97 to 2024-25 | fouls, technicals, flagrants, ejections, substitutions |
| `nbastatsv3_*` (play-by-play v3), 2025-26 | the same, because no v2 file exists for that season |
| `shotdetail_*`, all seasons | game dates and teams, player names |

No row is imputed or generated. Synthetic leagues exist only in `tests/`, where they check the code.

### What the labels mean

- **Ejection**: the play-by-play has an ejection event for the player ("No Ejection" rulings
  excluded).
- **Unverified**: a player had two counting technicals or a flagrant 2, which requires an ejection,
  but no event was recorded. These 92 player-games are neither positives nor negatives: they are
  left out of training and headline metrics. The metrics files report what changes if all of them
  are counted as ejections.
- **Technical**: unsportsmanlike technicals only. Defensive three-second, delay-of-game and other
  non-counting technicals are excluded.

### Checks that stop the build

`validate.py` raises on duplicate player-games, a player in two games on one date, teams per game
other than two, dates outside the season, missing games beyond the known schedule, implausible rates, and
disagreement between the two feeds. The 2023-24 and 2024-25 seasons are parsed from both feeds;
ejections agree for more than 99.99% of player-games.

### Known gaps

- Data starts in 1996-97. Careers that began earlier are truncated; Rasheed Wallace's 1995-96
  rookie season is missing.
- 2019-20 has 1,056 of 1,059 regular-season games.
- Play-in games and the NBA Cup final are not in the archives.
- Technicals rescinded by the league after the game may still be counted.
- There are no pregame referee assignments. The feed names some calling officials, but only after
  the foul, so using them would leak the outcome.
- 104 rows for players who never entered the game (7 ejections, mostly bench players) are excluded.
  Coaches are not modelled.
- One player-game (id 1032, 1997-11-15) has two flagrant-1 fouls and no ejection. It counts as not
  ejected and is not flagged as unverified.
- Two players (ids 471 and 775) have no name in any source and are shown as "Unnamed player".

## Prediction targets

| Target | Prediction time | One row is |
|---|---|---|
| `ejection`, `technical`, `flagrant` | before tip-off | a player who appears in the game |
| `ejection_rest_of_game` | after 6, 12, 18, 24, 30, 36 or 42 minutes | a player who has appeared so far and has not been ejected |

Pregame features use games on earlier dates only; league rates use completed earlier seasons only.
In-game features add events up to the checkpoint. `tests/test_features.py` checks this by changing
the outcome of a game and everything after it, then asserting that its features do not move.

Two limits of the framing: pregame predictions are conditional on the player appearing, which is not
known for certain before tip-off, and a player who enters late has no in-game rows before that.

## Models

| Name | What it is |
|---|---|
| `league_rate` | recent league frequency, the same for everyone |
| `player_rate` | the player's own past frequency, no pooling beyond a token prior |
| `player_eb` | beta-binomial shrinkage of the player's rate toward the league (pregame reference) |
| `logit_context` | regularised logistic regression on game context only (league-wide) |
| `logit_player` | the same plus one penalised intercept per player (partial pooling) |
| `logit` | regularised logistic regression on all features |
| `lightgbm` | gradient-boosted trees on all features |
| `state_frequency` | in-game reference: past frequency by clock, technicals and flagrants |

LightGBM was chosen over CatBoost because the only categorical feature that matters is player
identity, which shrunken history features already encode. CatBoost was not run.

## Evaluation protocol

1. 1996-97 only warms up player histories.
2. Hyperparameters are fitted on 1997-98 to 2017-18 and chosen on 2018-19 to 2020-21.
3. Rolling-origin backtest: for each season from 2000-01 to 2025-26, refit on earlier seasons and
   predict the whole season. Platt calibration uses the three preceding out-of-sample folds.
4. The served model, calibrated or raw variant and alert thresholds are chosen on the validation
   seasons.
5. The ejection models (`logit` and `lightgbm`) then get a daily level update: one common log-odds shift
   per game date, from outcomes on earlier dates, with a half-life of 80 game dates. It was adopted
   after test results were known; see [the protocol](verification/CALIBRATION_PROTOCOL.md).
6. 2021-22 to 2025-26 is the test period. A frozen-split check scores one fit that stops at 2017-18.
7. Intervals come from a bootstrap that resamples whole games. Differences between models are paired.

Class imbalance: tuning compares no rebalancing, class weights and downsampled negatives. Rebalancing
touches training rows only and is reversed in the predicted odds. Every score is computed on complete,
unresampled seasons.

Hyperparameters were chosen on 2018-19 to 2020-21, so backtest folds up to 2020-21 are mildly
optimistic. The test seasons are not affected.

## Verification

### Frozen serving snapshot — no training or raw-data download

The independent [serving replay](verification/verify_served_snapshot.py) reads the committed Parquet tables
through PyArrow and recomputes the held-out denominators, log loss, Brier score,
average precision and ROC-AUC for all four served models and the committed ejection baseline.
It pins the original artifact manifest, verifies all 24 files, checks unique
player-game/timeline keys and rejects any test checkpoint at or after ejection.
Reported original scores must lie inside the mathematical intervals allowed by their
decimal-rounded probabilities (four significant figures pregame, three in-game)
and all possible rankings within tied scores.

```sh
# from ml/, with a separately isolated Python environment
python -m pip install -r verification/requirements-serving.txt
python -B -m unittest discover -s verification -p test_verify_served_snapshot.py
python -B verification/verify_served_snapshot.py --output /tmp/serving-replay.json
```

The [frozen replay result](reports/verification/served_snapshot.json) records
all 20 metric comparisons, the original manifest SHA-256 and independently read
denominators. This is not a new season, retraining, a baseline victory claim,
or substitute for the raw-source/leakage verification below.

### Full rebuild and source verification

The scripts in `verification/` check the results without trusting the code that made them. Their
output is in [`reports/verification/`](reports/verification). They need the rebuilt `data/` directory
and the source archives, so CI does not run them. From this directory, get the archives (about 460 MB,
including the `cdnnba` files the pipeline never reads):

```bash
git clone --filter=blob:none --no-checkout https://github.com/shufinskiy/nba_data ../../nba_data
```

```bash
git -C ../../nba_data checkout 46488f0f8e1cab58fc1256511ea808166a443a15 -- datasets
```

Rebuild from them, about 35 minutes on 4 cores and 16 GB:

```bash
uv run ejection-lab --source-dir ../../nba_data all
```

Then run each check:

```bash
uv run python verification/audit_data.py ../../nba_data
```

```bash
uv run python verification/verify_leakage.py ../../nba_data
```

```bash
uv run python verification/verify_metrics.py
```

```bash
uv run python verification/verify_artifacts.py
```

```bash
uv run python verification/select_calibration.py
```

| Check | Result |
|---|---|
| Duplicates | none by player and game, or by player and date |
| Teams | 0 mismatches in 758,134 rows against play-by-play and 744,871 against the shot chart |
| Ejections re-read from text | 2,012 found, 2,008 by the pipeline. Six are players who never entered; two only the pipeline finds. |
| Test-season labels against `cdnnba` | all of its ejections of players who entered are here; 10 of ours are missing there, each backed by two technicals or a flagrant 2 |
| Player identity | 14 ids carry several spellings of one person's name; 12 pairs of different players share a name and stay separate |
| Future deleted, or same-day results scrambled | no feature changes; a planted leak is detected |
| Single folds refitted on earlier rows only | same predictions (LightGBM to 1e-17, logistic to 0.004%) |
| Log loss, Brier, PR-AUC, ROC-AUC, thresholds, totals | recomputed independently, all match |
| Paired intervals | verdicts hold with a second method that resamples games, except one tie: LightGBM against the pregame ejection baseline on PR-AUC, reported as unclear |
| Resampling players instead of games | one verdict changes: LightGBM against logistic regression on in-game Brier, from better to unclear |
| Served tables | equal the stored predictions to the rounding used (4 digits, timelines 3) |
| Second export | identical models and tables |
| Recalibrating the ejection models | the [rule fixed in advance](verification/CALIBRATION_PROTOCOL.md) chose no adjustment; the daily update was adopted by decision |
| Daily update | flipping every label from a date on changes later dates only; rebuilt separately, it matches the served tables |

The browser check opens every page at desktop and phone size against a running API that serves the
built frontend. It fails on errors, missing labels, sideways scrolling, or a percentage the API did
not send. It needs [Playwright](https://playwright.dev) with Chromium:

```bash
node verification/browser_smoke.cjs http://localhost:8000 screenshots
```

## API

Base path `/api/v1`. `/docs` has the schemas; `/openapi.json` the machine-readable version.

| Endpoint | Returns |
|---|---|
| `GET /health`, `GET /meta` | status; data window, splits, served models |
| `GET /players?q=` | accent-insensitive player search |
| `GET /players/{id}` | career totals, raw and shrunk rates, seasons, data-quality flags |
| `GET /players/{id}/games?season=` | out-of-sample pregame predictions next to outcomes |
| `GET /players/{id}/games/{game_id}/timeline` | in-game risk at each checkpoint, with events |
| `GET /compare?ids=1&ids=2` | 2 to 6 players side by side |
| `GET /backtest/{target}` | full metrics report |
| `GET /backtest/{target}/top?season=` | highest-ranked predictions of a season and what happened |
| `GET /data-quality` | coverage and label report |
| `POST /scenario/pregame` | what-if probability for a player active in the latest season |
| `POST /scenario/in-game` | what-if probability of ejection in the rest of a game |

Every historical probability served is out-of-sample: the model that made it was fitted on earlier
seasons, and ejection levels use results from earlier dates only. Scenario models are refitted on all seasons, so that exact fit has no score of its own. There
is no live feed.
