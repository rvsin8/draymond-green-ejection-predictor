"""Render original film-room figures from the committed 2021–25 test reports."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle

ML = Path(__file__).resolve().parents[1]
FRONT = ML.parent / "draymond-green-ejection-predictor"
PIN = "94d89a80f329f586694c9ae6674deae6c246723405a6f2882f7d279fdc57e1e2"
NIGHT = "#f5e8cc"
PANEL = "#e8d6ae"
WHITE = "#182324"
MUTED = "#4f615b"
ORANGE = "#9d330b"
TEAL = "#185c59"
DIM = "#99835f"
TARGETS = [
    ("ejection", "Pregame ejection"),
    ("technical", "Pregame technical"),
    ("flagrant", "Pregame flagrant"),
    ("ejection_rest_of_game", "In-game ejection"),
]
NAMES = {
    "lightgbm": "Boosted trees",
    "logit": "Logistic regression",
    "player_eb": "Player history",
    "state_frequency": "Game-state frequency",
}

plt.rcParams.update(
    {"font.family": "DejaVu Sans", "svg.fonttype": "none", "svg.hashsalt": "nba-filmroom-dec29"}
)


def canvas(h):
    fig = plt.figure(figsize=(10.5, h / 100), facecolor=NIGHT, dpi=150)
    ax = fig.add_axes([0, 0, 1, 1], facecolor=NIGHT)
    ax.set_xlim(0, 1050)
    ax.set_ylim(h, 0)
    ax.axis("off")
    return fig, ax


def text(ax, x, y, value, size=12, color=WHITE, weight="normal", **kwargs):
    ax.text(x, y, value, fontsize=size, color=color, fontweight=weight, va="center", **kwargs)


def line(ax, y, color=DIM):
    ax.plot([36, 1014], [y, y], lw=0.8, color=color)


def masthead(ax, no, title, deck):
    # Coach's tabletop stat sheet: maple stock, printed film frame, numbered tab.
    ax.add_patch(Rectangle((0, 0), 1050, 52, color=WHITE, lw=0))
    ax.add_patch(Rectangle((36, 12), 95, 29, color=ORANGE, lw=0))
    text(
        ax,
        83.5,
        27,
        "FRAME " + no,
        10,
        "#fff5df",
        "bold",
        ha="center",
        fontfamily="DejaVu Sans Mono",
    )
    text(ax, 149, 27, "EJECTION LAB / BASKETBALL FILM ROOM", 11, "#fff5df", "bold")
    text(
        ax,
        1014,
        27,
        "2021–22 TO 2025–26  ·  TEST RECORD",
        10,
        "#d6cbaa",
        ha="right",
        fontfamily="DejaVu Sans Mono",
    )
    text(ax, 36, 82, title, 31, WHITE, "bold", fontfamily=["Barlow Condensed", "DejaVu Sans"])
    text(ax, 36, 119, deck, 11, MUTED)
    line(ax, 145)


def reports():
    mp = ML / "artifacts/manifest.json"
    digest = hashlib.sha256(mp.read_bytes()).hexdigest()
    if digest != PIN:
        raise ValueError("not the frozen serving report")
    manifest = json.loads(mp.read_text())["sha256"]
    out = {}
    for target, _ in TARGETS:
        path = f"reports/metrics/{target}.json"
        raw = (ML / path).read_bytes()
        if hashlib.sha256(raw).hexdigest() != manifest[path]:
            raise ValueError("changed report: " + target)
        out[target] = json.loads(raw)
    return out


def rare_events(all_reports):
    report = all_reports["ejection"]
    row = report["test"]["models"][report["served_model"]]
    alarm = next(t for t in report["thresholds"] if t["rule"] == "top 0.1% on validation")
    n, hits = alarm["flagged"], alarm["true_positives"]
    fig, ax = canvas(690)
    masthead(
        ax,
        "01",
        "Rare events make poor alarms.",
        "Actual ejection-alert decisions in the five held-out retrospective seasons.",
    )
    ax.add_patch(Rectangle((36, 173), 978, 99, facecolor=PANEL, lw=0))
    text(ax, 57, 198, "OBSERVED TEST EVENTS", 9, MUTED, "bold")
    text(ax, 57, 241, f"{row['positives']:,}", 29, WHITE, "bold")
    text(ax, 189, 238, f"of {row['n']:,} player-games", 14, MUTED)
    text(ax, 1010, 198, "BASE RATE PER 1,000", 9, MUTED, "bold", ha="right")
    text(ax, 995, 237, f"{1000 * row['positives'] / row['n']:.2f}", 29, TEAL, "bold", ha="right")
    text(ax, 44, 305, "EVERY MARK IS ONE ALERT", 11, WHITE, "bold")
    text(ax, 44, 328, "Diamond: ejection. Dot: non-ejection. Not location or sequence.", 10, MUTED)
    # 20 columns on a shot-chart-like court panel. Dot count is exact.
    ax.add_patch(Rectangle((36, 350), 480, 263, edgecolor=DIM, fill=False, lw=0.7))
    cols, dx, dy = 20, 22.3, 12.5
    for indexes, color, marker in ((range(hits), ORANGE, "D"), (range(hits, n), DIM, "o")):
        ax.scatter(
            [56 + (i % cols) * dx for i in indexes],
            [361 + (i // cols) * dy for i in indexes],
            s=28,
            c=color,
            edgecolors="none",
            marker=marker,
        )
    text(ax, 551, 313, f"{n:,} alerted player-games", 17, WHITE, "bold")
    text(ax, 551, 342, "Threshold: top 0.1% on validation only", 10, MUTED)
    # Scoreboard styling for the alarm decision tally; these are not game scores.
    ax.add_patch(Rectangle((551, 365), 463, 83, facecolor=WHITE, lw=0))
    text(
        ax,
        568,
        378,
        "ALERT TALLY · NOT GAME SCORE",
        8.5,
        "#d6cbaa",
        "bold",
        fontfamily="DejaVu Sans Mono",
    )
    text(ax, 568, 405, f"{hits:03d}", 25, "#efae75", "bold", fontfamily="DejaVu Sans Mono")
    text(ax, 777, 405, f"{n - hits:03d}", 25, "#fff5df", "bold", fontfamily="DejaVu Sans Mono")
    text(ax, 568, 431, f"{hits} ejections", 11, "#efae75", "bold")
    text(ax, 777, 431, f"{n - hits} non-ejections", 11, "#fff5df")
    ax.plot([756, 756], [389, 437], lw=0.7, color="#d6cbaa")
    text(ax, 555, 480, f"{100 * alarm['precision']:.1f}%", 29, ORANGE, "bold")
    text(ax, 700, 480, "precision", 13, MUTED)
    text(ax, 555, 525, f"{100 * alarm['recall']:.1f}%", 29, WHITE, "bold")
    text(ax, 700, 525, "recall of observed ejections", 13, MUTED)
    text(ax, 555, 575, "Most alerts were false positives.", 13, WHITE, "bold")
    line(ax, 634)
    text(
        ax,
        36,
        659,
        "RETROSPECTIVE ONLY  ·  NO LIVE FORECASTS  ·  NO BETTING SIGNAL",
        10,
        ORANGE,
        "bold",
    )
    return fig


def loss_margin(all_reports):
    fig, ax = canvas(575)
    masthead(
        ax,
        "02",
        "The models improved by small margins.",
        "Paired historical test log-loss gain against the original reference.",
    )
    x0, span = 325, 570
    axis_max = 3.4
    text(ax, 36, 178, "TARGET / MODEL", 10, MUTED, "bold")
    text(ax, x0, 178, "REFERENCE LOSS − MODEL LOSS (×1,000)", 9, MUTED, "bold")

    def scale(v):
        return x0 + span * v / axis_max

    for v in (0, 1, 2, 3):
        x = scale(v)
        ax.plot([x, x], [206, 456], lw=0.6, color=DIM)
        text(ax, x, 195, str(v), 9, MUTED, ha="center")
    for i, (target, title) in enumerate(TARGETS):
        r = all_reports[target]
        model, ref = r["served_model"], r["reference_model"]
        values = r["test"]["models"][model]
        reference = r["test"]["models"][ref]["log_loss"]
        gain = -values["diff_vs_reference"]["log_loss"]
        lo, hi = sorted(-x for x in values["intervals"]["log_loss"]["diff_vs_reference_ci95"])
        y = 241 + 60 * i
        color = ORANGE if target in ("ejection", "ejection_rest_of_game") else TEAL
        text(ax, 36, y - 9, title, 12, WHITE, "bold")
        text(ax, 36, y + 13, NAMES[model] + " vs " + NAMES[ref], 9, MUTED)
        ax.plot(
            [scale(1000 * lo), scale(1000 * hi)],
            [y, y],
            color=color,
            lw=2.3,
            solid_capstyle="round",
        )
        ax.scatter(
            [scale(1000 * gain)],
            [y],
            s=85,
            marker="D" if target in ("ejection", "ejection_rest_of_game") else "o",
            color=color,
            edgecolors="none",
        )
        text(ax, 1010, y, f"{gain / reference * 100:.1f}%", 15, color, "bold", ha="right")
        line(ax, y + 29, DIM)
    text(ax, 1010, 178, "REL. GAIN", 10, MUTED, "bold", ha="right")
    text(
        ax,
        36,
        489,
        "Mark: paired loss gain. Line: original game-clustered 95% interval.",
        10,
        MUTED,
    )
    text(
        ax,
        36,
        514,
        "Diamond: the ejection-level adjustment was chosen after test results were seen.",
        10,
        ORANGE,
    )
    text(
        ax,
        36,
        540,
        "These are original historical reference comparisons, not a new-season or causal result.",
        10,
        MUTED,
    )
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=FRONT / "public/evidence")
    parser.add_argument("--png", action="store_true")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    data = reports()
    for name, fig in [
        ("filmroom-alerts", rare_events(data)),
        ("filmroom-margin", loss_margin(data)),
    ]:
        fig.savefig(
            args.out / (name + ".svg"),
            format="svg",
            facecolor=NIGHT,
            metadata={"Date": None, "Title": name, "Creator": "Ejection Lab"},
        )
        if args.png:
            fig.savefig(args.out / (name + ".png"), dpi=150, facecolor=NIGHT)
        plt.close(fig)


if __name__ == "__main__":
    main()
