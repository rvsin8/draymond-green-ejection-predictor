# NBA Ejection Lab

How likely is an NBA player to be ejected, pick up a technical or commit a flagrant foul? This
project answers that from 30 seasons of recorded play-by-play (1996-97 to 2025-26), and shows how
often the answer was right.

It began as a mock-data prototype about Draymond Green. That prototype is still in the app, labelled
as mock. Everything else comes from recorded games.

**There are no live forecasts.** Past games show the probability a model trained only on earlier
seasons would have given. The Scenarios page answers what-if questions. Neither uses current
schedules, injuries or lineups.

## The evidence film room

An original graphical reading of the published test results. The first visual shows exact rare-event alert counts; the second uses the original paired loss intervals. These are archived figures, not a live feed or a new result.

![Frozen ejection alert decisions: 388 of 140,306 player-games had an ejection; 10 of 362 alerts were correct](draymond-green-ejection-predictor/public/evidence/filmroom-alerts.svg)

![Historical paired log loss gain for four served models against their own original reference, with 95 percent intervals](draymond-green-ejection-predictor/public/evidence/filmroom-margin.svg)

[Exact values, limits, and figure reproduction](ml/verification/FILMROOM.md).

## What the backtest shows

The frozen backtest covers 2021-22 through 2025-26; each season is predicted by models trained only
on earlier seasons. Model settings were chosen on 2018-19 through 2020-21. The later daily level
correction was chosen after reviewing backtest outcomes and is a post-hoc repeat evaluation, not
an untouched holdout. The baseline is the
player's own past rate pulled toward the league average; in-game, it is the past frequency for the
same clock, technicals and flagrants. Lower is better for log loss and Brier, higher for PR-AUC.

| Target | Model | Log loss | Brier | PR-AUC |
|---|---|---|---|---|
| **Ejection, pregame** | LightGBM (used) | 0.01773 | 0.002749 | 0.0095 |
| 388 in 140,306 player-games | Logistic regression | 0.01775 | 0.002751 | 0.0093 |
| | Historical rate | 0.01850 | 0.002753 | 0.0075 |
| **Technical, pregame** | LightGBM (used) | 0.12525 | 0.029500 | 0.1024 |
| 4,441 in 140,306 | Logistic regression | 0.12600 | 0.029583 | 0.0983 |
| | Historical rate | 0.12801 | 0.029685 | 0.0940 |
| **Flagrant, pregame** | LightGBM | 0.04076 | 0.006991 | 0.0157 |
| 991 in 140,306 | Logistic regression (used) | 0.04073 | 0.006990 | 0.0160 |
| | Historical rate | 0.04142 | 0.007002 | 0.0126 |
| **Ejection, rest of game** | LightGBM (used) | 0.01440 | 0.002174 | 0.0087 |
| 1,815 in 830,651 checkpoints | Logistic regression | 0.01445 | 0.002175 | 0.0082 |
| | Historical frequency | 0.01519 | 0.002177 | 0.0053 |

What the paired 95% intervals support:

- **The model used beats the baseline** on log loss and Brier for all four targets, and on PR-AUC for
  all but pregame ejections, where the interval ends almost exactly at zero. The gains are small: 1.7%
  to 5.2% lower log loss.
- **LightGBM clearly beats logistic regression only for technicals.** For pregame ejections and
  flagrants there is no clear difference. In-game it is ahead on Brier score alone, by about 0.000002.
- **Nobody can call ejections in advance.** Of the 362 highest-risk pregame alerts, 10 were ejections
  (2.8%). The top 5% rule raised 8,251 alerts and caught 93 of 388.

What did not hold up:

- **Ejection totals were too low, and the fix was chosen after seeing that.** Without correction the
  models predicted 0.86 of the ejections that happened (95% interval 0.75 to 0.97), and 0.88 in-game.
  A selection rule fixed in advance on older seasons rejected every correction. The project owner then
  chose one anyway: after every game date, the overall level is re-centred using earlier results. The
  ratios are now 1.01 (0.89 to 1.14) and 1.02 (0.89 to 1.15). This is a repeat test, not fresh proof;
  a new, frozen evaluation on later seasons is required. Technicals (0.99) and flagrants (1.02) needed no correction.
- **The update fixes totals, not accuracy.** Log loss, Brier and PR-AUC show no clear change. All
  three are very slightly worse, enough that the pregame PR-AUC lead over the baseline is no longer
  clear. The full story is in [the protocol](ml/verification/CALIBRATION_PROTOCOL.md).
- **About 40% of the in-game log-loss gain comes from a weak baseline** that ignores who the player is.
  Against a baseline that knows the player, added after the fact, the model is still better on log loss
  and Brier, but its PR-AUC lead is no longer clear.

These results do not support production use. All tables, including thresholds and individual players,
are in [`ml/reports/RESULTS.md`](ml/reports/RESULTS.md).

## Where each number in the app comes from

| In the app | Source |
|---|---|
| Past-game risk and in-game timelines | Stored backtest predictions from models trained on earlier seasons, with the ejection level updated from earlier game dates. Those per-season models are not committed; a rebuild recreates them. |
| Scenarios | The four models in `ml/artifacts/models`, trained through 2025-26, with the ejection level as of the last game. No later-season evaluation of these exact artifacts is included, so the results above describe the method, not these exact files. |
| "Estimated ejection rate" on Players and Compare | A statistic: the career rate pulled toward the league average. Not a trained model. |
| Backtest and Data quality | `ml/reports` |
| Prototype (mock) | Invented numbers from the original design, marked "MOCK DATA" on the page and in its pop-up |

`ml/artifacts/manifest.json` records the source commit, library versions and a SHA-256 for every model,
table and report. The API refuses to start if any of them do not match.

## Run the app

You need Python 3.12+ with [uv](https://docs.astral.sh/uv/) and Node 20+. The trained models and
tables are committed, so nothing has to be downloaded or trained.

Start the API:

```bash
cd ml && uv sync --locked && uv run uvicorn ejection_lab.api:app --port 8000
```

In a second terminal, start the frontend and open the address it prints:

```bash
cd draymond-green-ejection-predictor && npm ci && npm run dev
```

API docs are at <http://localhost:8000/docs>.

To serve both from one port, build the frontend and point the API at it:

```bash
cd draymond-green-ejection-predictor && npm ci && npm run build
```

```bash
cd ml && EJECTION_LAB_STATIC=../draymond-green-ejection-predictor/dist uv run uvicorn ejection_lab.api:app --port 8000
```

## Put it online

[`docs/HOSTING.md`](docs/HOSTING.md) covers hosting the API in a container and connecting the Netlify
frontend to it.

## Rebuild the data and models

```bash
cd ml && uv run ejection-lab all
```

This takes about 35 minutes on 4 cores and 16 GB, plus the download. It fetches pinned, checksummed archives from
[`shufinskiy/nba_data`](https://github.com/shufinskiy/nba_data) (Apache-2.0), validates them, then
tunes, backtests and exports. [`ml/README.md`](ml/README.md) covers the individual steps, label
definitions, evaluation protocol and API.

## Test

```bash
cd ml && uv run pytest
```

```bash
cd draymond-green-ejection-predictor && npm run typecheck && npm test && npm run build
```

CI runs the same checks on every pull request. The heavier independent checks of the data, leakage,
metrics and artifacts are in [`ml/README.md`](ml/README.md#verification).

## Limitations

- Ejections are rare, and much of what causes one is not in the data. Even the highest-risk
  games usually end without one.
- Ejection totals drift from season to season. Even with the daily update, single test seasons were
  off by up to 17%, and flagrant totals by up to 48%.
- In-game scores count one ejection at up to seven checkpoints, so rows are not independent.
- Predictions assume the player appears in the game.
- Referee crews are not used: pregame assignments are not in the source.
- History starts in 1996-97, so earlier careers are cut off. Rasheed Wallace's rookie season is missing.
- 92 player-games look like ejections by rule but have no recorded ejection. They are excluded and
  reported, not guessed.
- Three 2019-20 games have no play-by-play, play-in games and the NBA Cup final are absent, and
  2025-26 exists only in a newer feed that cannot be compared with the older one.
- NBA.com's terms apply to the underlying data. This is an analysis project, not betting advice.

## Repository layout

- [`ml/`](ml/README.md): data pipeline, models, evaluation, API
- [`draymond-green-ejection-predictor/`](draymond-green-ejection-predictor/README.md): React frontend
- `.github/workflows/ci.yml`: CI

## Local production runtime verification

[Private loopback production browser evidence](docs/verification/LOCAL_RUNTIME_DEC29.md): all nine focused checks passed on ARM64 macOS, including actual archived report retrieval and unavailable-API behavior. This is not live or hosted validation.
