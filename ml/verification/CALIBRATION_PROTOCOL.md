# Ejection calibration protocol

Written and committed before any candidate below was scored.

**Problem.** On 2021-22 to 2025-26 the served models predicted 0.86 (pregame) and 0.88 (in-game) of
the ejections that happened. The calibration choice had been made on three seasons.

**What is already known.** Those test results have been seen, including that some other variants would
have come closer. The test seasons are therefore not used for any choice below, and their new score
is a repeat test, not a fresh one.

**Fixed.** The base models, their stored raw backtest predictions and the served family (LightGBM).
Nothing is retrained. Technical and flagrant models are not touched; their totals already match.

**Candidates.** All are fitted only on out-of-sample predictions with recorded labels, dated before
the predictions they adjust. With fewer than 50 past events the raw prediction is kept.

| Name | Adjustment |
|---|---|
| `raw` | none |
| `platt_3`, `platt_5`, `platt_10` | slope and intercept, refitted each season on the previous 3, 5 or 10 |
| `shift_1`, `shift_2`, `shift_3`, `shift_5` | intercept only, same schedule |
| `daily_80`, `daily_160`, `daily_320`, `daily_640` | intercept only, updated after each game date; past dates lose half their weight every 80, 160, 320 or 640 game dates |

**Selection data.** 2003-04 to 2020-21. The script drops later seasons when it loads the file.

**Rule, applied to each ejection target separately.**

1. Keep candidates whose total predicted/observed ratio has a 95% interval (whole games resampled)
   that contains 1.
2. Of those, take the lowest log loss.
3. If none passes step 1, change nothing and report that.

**Then** score the chosen variant once on 2021-22 to 2025-26 and report it whatever it shows,
including any metric that gets worse. The gate is the same as before: the 95% interval of the ratio
contains 1.

---

# Outcome

Added after the run. The text above is unchanged.

**The rule chose `raw` for both targets, so nothing in the app changed** and the test seasons were not
scored again. Every candidate passed step 1, and every adjustment had a higher log loss than `raw`,
though for the `daily` ones the difference is within noise. All numbers are in
[`calibration.json`](../reports/verification/calibration.json).

**The rule had a blind spot.** Step 1 pools 18 seasons, in which two opposite errors cancel. The
unadjusted models predict about the right number of ejections or too many before 2010, and too few
later:

| Predicted/observed | 2003-07 | 2012-16 | 2013-17 | 2014-18 | 2015-19 | 2016-20 |
|---|---|---|---|---|---|---|
| Pregame, `raw` | 1.04 | 0.85 | 0.84 | 0.86 | 0.88 | 0.88 |
| Pregame, `daily_80` | 1.00 | 0.96 | 1.00 | 0.99 | 1.01 | 1.00 |
| In-game, `raw` | 1.02 | 0.90 | 0.87 | 0.86 | 0.87 | 0.86 |
| In-game, `daily_80` | 1.00 | 0.97 | 0.99 | 0.99 | 1.01 | 1.00 |

Columns are overlapping five-season blocks, by starting year of the season. The shortfall on the test
seasons therefore continues one that was already visible before them.

**What this suggests, but does not establish.** Updating the overall level after each game date
(`daily_80`) removes the shortfall before 2021 and cuts the average error of a season's total from 24%
to 16% (pregame) and from 25% to 19% (in-game). It was not adopted: preferring it means changing the
rule after seeing the results. It has not been scored on the test seasons. A fair confirmation needs
2026-27 games, which the source does not have yet.

---

# Amendment: daily update adopted

Written and committed before the daily update was scored on the test seasons.

The project owner chose to use `daily_80` for both ejection targets after reading the outcome above.
This overrides the rule, so it is a judgement made with knowledge of the test shortfall, not a
result of the protocol.

**What changes.** After each game date, ejection predictions for later dates are shifted by one common
amount in log odds: the log of observed over predicted ejections on all earlier dates, where a date
loses half its weight every 80 game dates. LightGBM and logistic regression get the same treatment.
The historical-rate baselines, the technical and flagrant models, and all trained trees stay as they are.

**What will be reported on 2021-22 to 2025-26, whatever it shows**

1. Predicted/observed ratio with its 95% interval. The gate is unchanged: the interval contains 1.
2. Log loss, Brier and PR-AUC against the same model without the update.
3. The same scores against the baseline, both as it is and with the same daily update, because the
   update itself could otherwise be mistaken for skill of the model.

It is scored once. The half-life will not be adjusted afterwards.

## Result of the amendment

Scored once on 2021-22 to 2025-26, for the served LightGBM models.

| | Pregame, before | Pregame, updated | In-game, before | In-game, updated |
|---|---|---|---|---|
| Predicted/observed [95% interval] | 0.86 [0.75, 0.97] | **1.01 [0.89, 1.14]** | 0.88 [0.77, 0.999] | **1.02 [0.89, 1.15]** |
| Log loss | 0.017728 | 0.017729 | 0.014397 | 0.014405 |
| Brier | 0.0027486 | 0.0027491 | 0.0021731 | 0.0021737 |
| PR-AUC | 0.00953 | 0.00949 | 0.00883 | 0.00867 |

- The gate passes for both targets.
- Every other score is slightly worse, and none of those changes is clear of zero.
- In-game, the model stays better than the baseline on all three scores, with or without the same
  update applied to the baseline.
- Pregame, it stays better on log loss and Brier either way, but its PR-AUC lead is no longer clear.
  Against the baseline as it is, the interval ends within 0.0001 of zero, so this is a tie. Before the
  update the lead was clear.
- This was found by raising the resamples from 500 to 4,000 (in-game from 200 to 1,000) after an
  independent check disagreed on a borderline interval. No score changed, only interval ends.
- Single seasons range from 0.91 to 1.17 (pregame) and 0.92 to 1.09 (in-game).

Because the update was adopted with the shortfall known, this does not prove that it will hold.
2026-27 is the first season that can test it.
