# Film room — original frozen-report graphics

This is a visual reading of the archived 2021–22 to 2025–26 test results, not a new experiment or an operational forecast. The renderer verifies the committed manifest hash and all four metric report SHA-256 values before drawing.

Figure 1: 388 ejections among 140,306 player-games (2.77 per 1,000). The validation top 0.1% threshold flagged 362 held-out player-games: 10 ejections, 352 non-ejections. Precision 2.76%, recall 2.58%. Diamonds (ejections) and dots (non-ejections) are exact counts arranged arbitrarily, not a chronological or court-position reconstruction. The scoreboard-style alert tally is explicitly not a game score.

Figure 2: reference log loss minus model log loss, scaled by 1,000 (larger positive is better on this metric). The horizontal intervals are original paired game-clustered difference intervals with sign reversed, not new confidence intervals for the percentage gains. Diamonds identify both ejection comparisons, which include a daily level update chosen after test results were inspected. The gain against the in-game reference also overstates the gain against a later stronger player-aware reference. See the existing [results](../reports/RESULTS.md) and [calibration protocol](CALIBRATION_PROTOCOL.md).

| Target | Model | Reference | Absolute loss gain ×1,000 (approx.) | Relative gain |
| --- | --- | --- | ---: | ---: |
| Pregame ejection | LightGBM | Historical player rate | 0.7704 | 4.2% |
| Pregame technical | LightGBM | Historical player rate | 2.7627 | 2.2% |
| Pregame flagrant | Logistic regression | Historical player rate | 0.6868 | 1.7% |
| In-game ejection | LightGBM | Historical player-independent state frequency | 0.7854 | 5.2% |

From ml/:

```sh
python -m pip install -r verification/requirements-filmroom.txt
python verification/render_filmroom.py --png
python -m unittest discover -s verification -p test_render_filmroom.py
```

The two SVGs are included as static evidence images on the Backtest page, independently labeled as a frozen report. Their generated PNGs were visually inspected, and repeated SVG generation was byte-identical. The images contain no third-party sports marks, photos, or copied design assets. Browser/GPU or device screenshot QA of the complete application is a separate requirement; the SVG plates themselves were rendered locally.
