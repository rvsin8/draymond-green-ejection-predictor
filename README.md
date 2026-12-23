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

_Results pending: the backtest is still running._

Full tables: [`ml/reports/RESULTS.md`](ml/reports/RESULTS.md).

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

This downloads pinned, checksummed archives from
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

CI runs the same checks on every pull request.

## Limitations

- Ejections are rare, and much of what causes one is not in the data. Even the highest-risk
  games usually end without one.
- Predictions assume the player appears in the game.
- Referee crews are not used: pregame assignments are not in the source.
- History starts in 1996-97, so earlier careers are cut off. Rasheed Wallace's rookie season is missing.
- 92 player-games look like ejections by rule but have no recorded ejection. They are excluded and
  reported, not guessed.
- NBA.com's terms apply to the underlying data. This is an analysis project, not betting advice.

## Repository layout

- [`ml/`](ml/README.md): data pipeline, models, evaluation, API
- [`draymond-green-ejection-predictor/`](draymond-green-ejection-predictor/README.md): React frontend
- `.github/workflows/ci.yml`: CI
