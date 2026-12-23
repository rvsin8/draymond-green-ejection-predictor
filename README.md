# NBA Ejection Lab

How likely is an NBA player to be ejected, pick up a technical or commit a flagrant foul? This
project answers that from 30 seasons of recorded play-by-play (1996-97 to 2025-26), and shows how
often the answer was right.

It began as a mock-data prototype about Draymond Green. That prototype is still in the app, labelled
as mock. Everything else comes from recorded games.

**There are no live forecasts.** Past games show the probability a model trained only on earlier
seasons would have given. The Scenarios page answers what-if questions. Neither uses current
schedules, injuries or lineups.

## What the backtest shows

Every number is out of sample: the 2021-22 to 2025-26 seasons, each predicted by models trained only
on earlier seasons. Models and settings were chosen on 2018-19 to 2020-21. The baseline is the
player's own past rate pulled toward the league average; in-game, it is the past frequency for the
same clock, technicals and flagrants. Lower is better for log loss and Brier, higher for PR-AUC.

| Target | Model | Log loss | Brier | PR-AUC |
|---|---|---|---|---|
| **Ejection, pregame** | LightGBM (used) | 0.01773 | 0.002749 | 0.0095 |
| 388 in 140,306 player-games | Logistic regression | 0.01772 | 0.002750 | 0.0096 |
| | Historical rate | 0.01850 | 0.002753 | 0.0075 |
| **Technical, pregame** | LightGBM (used) | 0.12525 | 0.029500 | 0.1024 |
| 4,441 in 140,306 | Logistic regression | 0.12600 | 0.029583 | 0.0983 |
| | Historical rate | 0.12801 | 0.029685 | 0.0940 |
| **Flagrant, pregame** | LightGBM | 0.04076 | 0.006991 | 0.0157 |
| 991 in 140,306 | Logistic regression (used) | 0.04073 | 0.006990 | 0.0160 |
| | Historical rate | 0.04142 | 0.007002 | 0.0126 |
| **Ejection, rest of game** | LightGBM (used) | 0.01440 | 0.002173 | 0.0088 |
| 1,815 in 830,651 checkpoints | Logistic regression | 0.01442 | 0.002175 | 0.0085 |
| | Historical frequency | 0.01519 | 0.002177 | 0.0053 |

What the paired 95% intervals support:

- **The model used beats the baseline** on all three scores for all four targets. The gains are
  small: 1.7% to 5.2% lower log loss.
- **LightGBM clearly beats logistic regression only for technicals.** For pregame ejections and
  flagrants there is no clear difference. In-game it is ahead on Brier score alone, by about 0.000002.
- **Nobody can call ejections in advance.** Of the 185 highest-risk pregame alerts, 6 were ejections
  (3.2%). The top 5% rule raised 6,084 alerts and caught 77 of 388.

What did not hold up:

- **The ejection models predict too few ejections.** Pregame they expected 334 and 388 happened (ratio
  0.86, 95% interval 0.75 to 0.97). In-game the ratio is 0.88 (0.77 to 0.999). Technicals (0.99) and
  flagrants (1.02) match overall. Single seasons drift much further for every target.
  A fix was tried under a rule written down in advance, using only seasons before 2021-22, and the
  rule kept the models as they are. It also showed that the shortfall goes back to about 2012-13.
  Updating the risk level after every game date looks promising but is not in use; see
  [the protocol and outcome](ml/verification/CALIBRATION_PROTOCOL.md).
- **About 40% of the in-game log-loss gain comes from a weak baseline** that ignores who the player is.
  Against a baseline that knows the player, added after the fact, the model is still better on log loss
  and Brier, but its PR-AUC lead is no longer clear.

These results do not support production use. All tables, including thresholds and individual players,
are in [`ml/reports/RESULTS.md`](ml/reports/RESULTS.md).

## Where each number in the app comes from

| In the app | Source |
|---|---|
| Past-game risk and in-game timelines | Stored backtest predictions from models trained on earlier seasons. Those per-season models are not committed; a rebuild recreates them. |
| Scenarios | The four models in `ml/artifacts/models`, trained through 2025-26. No later season exists yet to score them on, so the results above describe the method, not these exact files. |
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

## Rebuild the data and models

```bash
cd ml && uv run ejection-lab all
```

This takes about 30 minutes on 4 cores and 16 GB, plus the download. It fetches pinned, checksummed archives from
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
- Ejection totals run about 12% to 14% low on the test seasons, and drift from season to season.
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
