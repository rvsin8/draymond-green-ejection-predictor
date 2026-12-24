"""Render reports/RESULTS.md from the metrics JSON so prose cannot drift."""

from __future__ import annotations

import json

from . import config

TITLES = {
    "ejection": "Pregame: ejection",
    "technical": "Pregame: at least one unsportsmanlike technical",
    "flagrant": "Pregame: at least one flagrant foul",
    config.INGAME_TARGET: "In-game: ejection in the rest of the game",
}


def _fmt(x: float, digits: int = 5) -> str:
    return f"{x:.{digits}f}"


def _signed_ci(ci: list[float] | None, digits: int) -> str:
    return "reference" if ci is None else f"[{ci[0]:+.{digits}f}, {ci[1]:+.{digits}f}]"


def _outcome_line(v: dict) -> str:
    words = {"better": "better", "worse": "worse", "unclear": "no clear difference"}
    parts = [
        f"{word} on {', '.join(m for m, o in v['outcome'].items() if o == key)}"
        for key, word in words.items()
        if key in v["outcome"].values()
    ]
    return f"**`{v['model']}` vs `{v['reference']}`**, by 95% paired interval: {'; '.join(parts)}."


def section(r: dict) -> list[str]:
    test, ref = r["test"]["models"], r["reference_model"]
    first = next(iter(test.values()))
    lines = [
        f"## {TITLES[r['target']]}", "",
        f"Test: {first['n']:,} rows, {first['positives']:,} positives "
        f"({first['base_rate']:.3%}). Served model, chosen on validation: "
        f"`{r['served_model']}`. Differences are against `{ref}`.", "",
        "| Model | Log loss | diff 95% CI | Brier | diff 95% CI | PR-AUC [95% CI] "
        "| ROC-AUC | ECE |",
        "|---|---|---|---|---|---|---|---|",
    ]  # fmt: skip
    for name, m in sorted(test.items(), key=lambda kv: kv[1]["log_loss"]):
        iv = m["intervals"]
        ap = iv["pr_auc"]["ci95"]
        lines.append(
            f"| `{name}` | {_fmt(m['log_loss'])} "
            f"| {_signed_ci(iv['log_loss']['diff_vs_reference_ci95'], 5)} "
            f"| {_fmt(m['brier'], 6)} "
            f"| {_signed_ci(iv['brier']['diff_vs_reference_ci95'], 6)} "
            f"| {m['pr_auc']:.4f} [{ap[0]:.4f}, {ap[1]:.4f}] "
            f"| {m['roc_auc']:.3f} | {_fmt(m['ece'])} |"
        )
    for v in (r["verdict"], r["trees_vs_logit"]):
        if v["outcome"]:
            lines += ["", _outcome_line(v)]
    t = r["totals"][r["served_model"]]
    lo, hi = t["ratio_ci95"]
    lines += ["", f"**Calibration of `{r['served_model']}` on test:** {t['expected']:.0f} events "
              f"predicted, {t['observed']:,} happened. Ratio {t['ratio']:.2f} "
              f"[{lo:.2f}, {hi:.2f}]: {t['verdict']}."]  # fmt: skip
    if u := r.get("daily_update"):
        before = u["without_update"]
        t = before["totals"]
        lo, hi = t["ratio_ci95"]
        names = " and ".join(f"`{m}`" for m in u["models"])
        lines += ["", f"**Daily update.** The level of {names} "
                  "is re-centred after every game date from earlier results. It was adopted after "
                  "test results were known, so these scores are a repeat test. Without it "
                  f"`{r['served_model']}` had log loss {_fmt(before['log_loss'])}, Brier "
                  f"{_fmt(before['brier'], 6)}, PR-AUC {before['pr_auc']:.4f} and ratio "
                  f"{t['ratio']:.2f} [{lo:.2f}, {hi:.2f}].", "",
                  _outcome_line(u["vs_without_update"]), "",
                  _outcome_line(u["vs_reference_with_update"])]  # fmt: skip
    lines += [
        "", "Alert thresholds, fixed on validation and applied to test:", "",
        "| Rule | Flagged | Correct | Precision [95% CI] | Recall |",
        "|---|---|---|---|---|",
    ]  # fmt: skip
    for t in r["thresholds"]:
        lo, hi = t["precision_ci95"]
        prec = "n/a" if t["precision"] is None else f"{t['precision']:.2%} [{lo:.2%}, {hi:.2%}]"
        lines.append(
            f"| {t['rule']} | {t['flagged']:,} | {t['true_positives']:,} | {prec} "
            f"| {t['recall']:.2%} |"
        )
    fz = r["test_frozen_split"]["models"][r["served_model"]]
    lines += ["", f"Frozen-split check (one fit through 2017-18, never refitted or updated): "
              f"log loss {_fmt(fz['log_loss'])}, Brier {_fmt(fz['brier'], 6)}, "
              f"PR-AUC {fz['pr_auc']:.4f}."]  # fmt: skip
    if r["spotlight"]:
        lines += ["", "Spotlight players, all out-of-sample folds:", "",
                  "| Player | Seasons | Rows | Events | Observed | Expected (served) |"
                  f" Expected (`{ref}`) |", "|---|---|---|---|---|---|---|"]  # fmt: skip
        for s in r["spotlight"]:
            a, b = s["seasons"]
            lines.append(
                f"| {s['player']} | {config.season_label(a)} to {config.season_label(b)} "
                f"| {s['n']:,} | {s['events']} | {s['observed_rate']:.2%} "
                f"| {s['expected_events'][r['served_model']]:.1f} "
                f"| {s['expected_events'][ref]:.1f} |"
            )
    return [*lines, ""]


def write_markdown() -> None:
    folder = config.REPORT_DIR / "metrics"
    lines = [
        "# Backtest results", "",
        "Generated by `ejection-lab evaluate`; do not edit by hand.", "",
        "Test seasons are 2021-22 to 2025-26. Each season is predicted by models refitted on "
        "earlier seasons only. Hyperparameters, calibration, the served model and alert "
        "thresholds were chosen on 2018-19 to 2020-21. The daily update of the ejection models "
        "is the exception: it was adopted later, with test results known. "
        "Intervals resample whole games. "
        "Lower is better for log loss, Brier and ECE.", "",
    ]  # fmt: skip
    for target in TITLES:
        path = folder / f"{target}.json"
        if path.exists():
            lines += section(json.loads(path.read_text()))
    (config.REPORT_DIR / "RESULTS.md").write_text("\n".join(lines))
