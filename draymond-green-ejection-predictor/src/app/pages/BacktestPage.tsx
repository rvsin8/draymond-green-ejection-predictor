import { Check, Minus, X } from 'lucide-react';
import { useState } from 'react';
import { Link } from 'react-router';
import { api, useApi } from '../api/client';
import type { BacktestReport, ReliabilityBin, Target, Verdict } from '../api/types';
import { DataTable, KindBadge, LoadState, Panel, StatTile, selectClass } from '../components/Panel';
import { FrozenFilmRoom } from '../components/FrozenFilmRoom';
import { GRID, INK_MUTED, SERIES, SURFACE, niceScale } from '../lib/chart';
import { MODEL_LABELS, TARGET_LABELS, percent, seasonLabel, shortDate } from '../lib/format';

const METRIC_NAMES = { log_loss: 'log loss', brier: 'Brier score', pr_auc: 'PR-AUC' } as const;
const OUTCOMES = {
  better: { Icon: Check, color: 'text-green-400', text: 'better' },
  worse: { Icon: X, color: 'text-red-400', text: 'worse' },
  unclear: { Icon: Minus, color: 'text-slate-400', text: 'no clear difference' },
} as const;
const name = (m: string) => MODEL_LABELS[m] ?? m;

export function BacktestPage() {
  const [target, setTarget] = useState<Target>('ejection');
  const report = useApi(`backtest:${target}`, (s) => api.backtest(target, s));
  return (
    <div className="space-y-6">
      <Panel
        title="Historical backtest"
        subtitle="Scored on 2021-22 to 2025-26. Each season is predicted by models trained only on earlier ones and chosen on 2018-19 to 2020-21."
        action={
          <div className="flex flex-wrap items-center gap-3">
            <KindBadge kind="backtest" />
            <select
              aria-label="Prediction target"
              className={selectClass}
              value={target}
              onChange={(e) => setTarget(e.target.value as Target)}
            >
              {Object.entries(TARGET_LABELS).map(([k, v]) => (
                <option key={k} value={k}>
                  {v}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <LoadState state={report}>{(r) => <Headline report={r} />}</LoadState>
      </Panel>
      {report.data && <Details report={report.data} />}
      {report.data && !report.loading && <FrozenFilmRoom />}
      <TopGames />
    </div>
  );
}

function Headline({ report }: { report: BacktestReport }) {
  const served = report.test.models[report.served_model];
  const totals = report.totals[report.served_model];
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <StatTile
          label="Events in test seasons"
          value={served.positives.toLocaleString()}
          detail={`${percent(served.base_rate)} of ${served.n.toLocaleString()} rows`}
        />
        <StatTile
          label="PR-AUC"
          value={served.pr_auc.toFixed(3)}
          detail={`95% interval ${served.intervals.pr_auc.ci95.map((x) => x.toFixed(3)).join(' to ')}; chance is ${served.base_rate.toFixed(3)}`}
        />
        <StatTile label="ROC-AUC" value={served.roc_auc.toFixed(2)} detail="0.5 is chance" />
        <StatTile
          label="Predicted vs actual events"
          value={`${Math.round(totals.expected).toLocaleString()} vs ${totals.observed.toLocaleString()}`}
          detail={
            totals.verdict === 'consistent'
              ? 'totals agree within the 95% interval'
              : `${percent(Math.abs(1 - totals.ratio))} ${totals.verdict}; the 95% interval rules out a match`
          }
        />
      </div>
      <div className="rounded-2xl bg-white/5 border border-white/10 p-4 text-sm text-slate-200">
        <p>
          <strong className="text-white">{name(report.served_model)}</strong> was picked on
          validation seasons. Against <strong className="text-white">{name(report.reference_model)}</strong> on
          the test seasons:
        </p>
        <Outcomes verdict={report.verdict} />
        <p className="mt-3">Gradient boosting against logistic regression, both using every feature:</p>
        <Outcomes verdict={report.trees_vs_logit} />
        <p className="text-xs text-slate-400 mt-2">
          “Better” and “worse” mean the 95% interval of the difference, resampling whole games, excludes zero.
        </p>
      </div>
      {report.daily_update && (
        <p className="text-sm text-slate-400">
          The overall ejection level is updated after every game date, using earlier results only.
          Without that, the total was {report.daily_update.without_update.totals.ratio.toFixed(2)} times
          what happened. The update was added after these test results had been seen, so treat the
          match as a repeat test, not fresh proof.
        </p>
      )}
    </div>
  );
}

function Outcomes({ verdict }: { verdict: Verdict }) {
  const entries = Object.entries(verdict.outcome) as [
    keyof typeof METRIC_NAMES,
    keyof typeof OUTCOMES,
  ][];
  return (
    <ul className="mt-2 flex flex-wrap gap-x-6 gap-y-1">
      {entries.map(([metric, outcome]) => {
        const { Icon, color, text } = OUTCOMES[outcome];
        return (
          <li key={metric} className="flex items-center gap-1.5">
            <Icon className={`w-4 h-4 ${color}`} aria-hidden />
            {METRIC_NAMES[metric]}: {text}
          </li>
        );
      })}
    </ul>
  );
}

function Details({ report }: { report: BacktestReport }) {
  const models = Object.entries(report.test.models).sort(([, a], [, b]) => a.log_loss - b.log_loss);
  return (
    <>
      <Panel
        title="Model comparison"
        subtitle="Test seasons only. Lower is better for log loss, Brier and calibration error; higher is better for PR-AUC. Bars show each model's log-loss difference from the reference, with its 95% interval."
      >
        <DifferenceChart report={report} />
        <div className="mt-5">
          <DataTable
            caption="Test metrics by model"
            align={[0]}
            head={['Model', 'Log loss', 'Brier', 'PR-AUC', 'ROC-AUC', 'Calibration error']}
            rows={models.map(([m, v]) => ({
              key: m,
              highlight: m === report.served_model,
              cells: [
                <>
                  {name(m)}
                  {m === report.served_model && <span className="text-slate-400"> (used in app)</span>}
                  {m === report.reference_model && <span className="text-slate-400"> (reference)</span>}
                </>,
                v.log_loss.toFixed(5),
                v.brier.toFixed(6),
                v.pr_auc.toFixed(4),
                v.roc_auc.toFixed(3),
                v.ece.toFixed(5),
              ],
            }))}
          />
        </div>
      </Panel>
      <div className="grid lg:grid-cols-2 gap-6">
        <Panel
          title="Calibration"
          subtitle="Test rows in ten equal groups by predicted risk. On the diagonal, predictions match reality; above it, the model was too low."
        >
          <Reliability bins={report.reliability[report.served_model]} />
        </Panel>
        <Panel
          title="If you acted on alerts"
          subtitle="Cut-offs were fixed on validation seasons, then applied to the test seasons."
        >
          <DataTable
            caption="Precision and recall at fixed alert thresholds"
            align={[0]}
            head={['Alert rule', 'Alerts', 'Correct', 'Precision', 'Recall']}
            rows={report.thresholds.map((t) => ({
              key: t.rule,
              cells: [
                t.rule.replace(' on validation', ''),
                t.flagged.toLocaleString(),
                t.true_positives,
                t.precision === null ? 'n/a' : percent(t.precision),
                t.recall === null ? 'n/a' : percent(t.recall),
              ],
            }))}
          />
        </Panel>
      </div>
      <Panel
        title="Season by season"
        subtitle="Expected events are the sum of the model's probabilities. Totals for a single season can be far off, because league-wide rates shift. 2018-19 to 2020-21 were used to choose the model."
      >
        <DataTable
          caption="Predicted and actual events by season"
          align={[0, 1]}
          head={['Season', 'Role', 'Expected', 'Actual', 'Log loss', 'PR-AUC']}
          rows={report.by_season
            .filter((s) => s.model === report.served_model)
            .reverse()
            .map((s) => ({
              key: s.season,
              cells: [
                seasonLabel(s.season),
                report.test.seasons.includes(s.season)
                  ? 'Test'
                  : report.validation.seasons.includes(s.season)
                    ? 'Validation'
                    : 'Earlier backtest',
                s.expected.toFixed(0),
                s.positives.toLocaleString(),
                s.log_loss.toFixed(5),
                s.pr_auc?.toFixed(3) ?? 'n/a',
              ],
            }))}
        />
      </Panel>
      {report.spotlight.length > 0 && (
        <Panel
          title="Spotlight players"
          subtitle="All out-of-sample seasons. One player has too few events to judge a model on; treat gaps here as anecdotes."
        >
          <DataTable
            caption="Expected and actual events for spotlight players"
            align={[0, 1]}
            head={['Player', 'Seasons scored', 'Rows', 'Actual', 'Expected (model)', 'Expected (reference)']}
            rows={report.spotlight.map((s) => ({
              key: s.player_id,
              cells: [
                <Link className="text-blue-300 hover:underline" to={`/player/${s.player_id}`}>
                  {s.player}
                </Link>,
                `${seasonLabel(s.seasons[0])} to ${seasonLabel(s.seasons[1])}`,
                s.n.toLocaleString(),
                s.events,
                s.expected_events[report.served_model].toFixed(1),
                s.expected_events[report.reference_model].toFixed(1),
              ],
            }))}
          />
        </Panel>
      )}
    </>
  );
}

/** Horizontal difference-from-reference bars with intervals; left is better. */
function DifferenceChart({ report }: { report: BacktestReport }) {
  const rows = Object.entries(report.test.models)
    .filter(([m]) => m !== report.reference_model)
    .map(([m, v]) => ({
      model: m,
      diff: v.diff_vs_reference.log_loss,
      ci: v.intervals.log_loss.diff_vs_reference_ci95!,
    }))
    .sort((a, b) => a.diff - b.diff);
  const extent = niceScale(Math.max(...rows.flatMap((r) => r.ci.map(Math.abs))), 2).max;
  const at = (x: number) => 50 + (50 * x) / extent;
  return (
    <div className="space-y-2">
      <div className="grid sm:grid-cols-[minmax(8rem,15rem)_1fr] gap-x-4 text-xs text-slate-400">
        <span className="hidden sm:block" />
        <div className="flex justify-between">
          <span>← better than reference</span>
          <span>worse →</span>
        </div>
      </div>
      {rows.map((r) => (
        <div
          key={r.model}
          className="grid sm:grid-cols-[minmax(8rem,15rem)_1fr] gap-x-4 items-center"
          title={`${name(r.model)}: ${r.diff.toFixed(5)} (95% ${r.ci.map((x) => x.toFixed(5)).join(' to ')})`}
        >
          <span className="text-sm text-slate-200">{name(r.model)}</span>
          <div
            className="relative h-6"
            role="img"
            aria-label={`Log loss difference ${r.diff.toFixed(5)}, interval ${r.ci.map((x) => x.toFixed(5)).join(' to ')}`}
          >
            <div className="absolute left-1/2 inset-y-0 w-px bg-white/30" />
            <div
              className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full opacity-50"
              style={{ left: `${at(r.ci[0])}%`, width: `${at(r.ci[1]) - at(r.ci[0])}%`, background: SERIES[0] }}
            />
            <div
              className="absolute top-1/2 w-3 h-3 -translate-x-1/2 -translate-y-1/2 rounded-full"
              style={{ left: `${at(r.diff)}%`, background: SERIES[0], boxShadow: `0 0 0 2px ${SURFACE}` }}
            />
          </div>
        </div>
      ))}
      <div className="grid sm:grid-cols-[minmax(8rem,15rem)_1fr] gap-x-4 text-xs text-slate-400 tabular-nums">
        <span className="hidden sm:block" />
        <div className="relative h-4">
          <span className="absolute left-0">{(-extent).toPrecision(2)}</span>
          <span className="absolute left-1/2 -translate-x-1/2">0</span>
          <span className="absolute right-0">+{extent.toPrecision(2)}</span>
        </div>
      </div>
    </div>
  );
}

/** Log-log axes: risk deciles span two orders of magnitude. */
function Reliability({ bins }: { bins: ReliabilityBin[] }) {
  const shown = bins.filter((b) => b.predicted > 0);
  const values = shown.flatMap((b) => [b.predicted, b.observed, b.hi]).filter((v) => v > 0);
  const lo = Math.floor(Math.log10(Math.min(...values)));
  const hi = Math.min(0, Math.ceil(Math.log10(Math.max(...values))));
  const [W, H, L, B] = [420, 300, 52, 40];
  const span = hi - lo;
  const pos = (v: number) => (Math.log10(Math.max(v, 10 ** lo)) - lo) / span;
  const x = (v: number) => L + pos(v) * (W - L - 12);
  const y = (v: number) => H - B - pos(v) * (H - B - 12);
  const ticks = Array.from({ length: span + 1 }, (_, i) => 10 ** (lo + i));
  const label = (t: number) => `${+(t * 100).toPrecision(1)}%`;
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Predicted against observed rate by risk decile; the same numbers are in the table below">
        {ticks.map((t) => (
          <g key={t} fontSize={12} fill={INK_MUTED}>
            <line x1={x(t)} x2={x(t)} y1={12} y2={H - B} stroke={GRID} />
            <line x1={L} x2={W - 12} y1={y(t)} y2={y(t)} stroke={GRID} />
            <text x={x(t)} y={H - B + 16} textAnchor="middle">{label(t)}</text>
            <text x={L - 6} y={y(t) + 4} textAnchor="end">{label(t)}</text>
          </g>
        ))}
        <line x1={x(ticks[0])} y1={y(ticks[0])} x2={x(ticks[span])} y2={y(ticks[span])} stroke={INK_MUTED} strokeWidth={1.5} strokeDasharray="6 4" />
        {shown.map((b, i) => (
          <g key={i}>
            <title>{`Predicted ${percent(b.predicted)}, observed ${percent(b.observed)} (95% ${percent(b.lo)} to ${percent(b.hi)})`}</title>
            <line x1={x(b.predicted)} x2={x(b.predicted)} y1={y(b.lo)} y2={y(b.hi)} stroke={SERIES[0]} strokeWidth={2} opacity={0.5} />
            <circle cx={x(b.predicted)} cy={y(b.observed)} r={5} fill={SERIES[0]} stroke={SURFACE} strokeWidth={2} />
            <rect x={x(b.predicted) - 12} y={12} width={24} height={H - B - 12} fill="transparent" />
          </g>
        ))}
        <text x={(L + W) / 2} y={H - 4} textAnchor="middle" fontSize={12} fill={INK_MUTED}>Predicted rate (log scale)</text>
      </svg>
      <p className="text-xs text-slate-400">
        Vertical axis: observed rate, with 95% intervals. A dot on the bottom edge had no events.
      </p>
      <details className="mt-2 text-sm">
        <summary className="cursor-pointer text-slate-400">Show as a table</summary>
        <DataTable
          caption="Calibration by risk decile"
          align={[]}
          head={['Rows', 'Predicted', 'Observed', '95% interval']}
          rows={bins.map((b, i) => ({
            key: i,
            cells: [b.n.toLocaleString(), percent(b.predicted), percent(b.observed), `${percent(b.lo)} to ${percent(b.hi)}`],
          }))}
        />
      </details>
    </>
  );
}

const FIRST_FOLD = 2000;
const LAST_FOLD = 2025;

function TopGames() {
  const [season, setSeason] = useState(LAST_FOLD);
  const top = useApi(`top:${season}`, (s) => api.top(season, s));
  return (
    <Panel
      title="Highest-risk player-games"
      subtitle="The ten highest pregame ejection risks of a season and what happened. Most end without an ejection, as risks of a few percent should."
      action={
        <select
          aria-label="Season for highest-risk games"
          className={selectClass}
          value={season}
          onChange={(e) => setSeason(Number(e.target.value))}
        >
          {Array.from({ length: LAST_FOLD - FIRST_FOLD + 1 }, (_, i) => LAST_FOLD - i).map((s) => (
            <option key={s} value={s}>
              {seasonLabel(s)}
            </option>
          ))}
        </select>
      }
    >
      <LoadState state={top}>
        {(games) => (
          <DataTable
            caption="Highest predicted ejection risks"
            align={[0, 1, 2, 4]}
            head={['Player', 'Date', 'Game', 'Pregame risk', 'Result']}
            rows={games.map((g) => ({
              key: `${g.player_id}-${g.game_id}`,
              cells: [
                <Link className="text-blue-300 hover:underline" to={`/player/${g.player_id}`}>
                  {g.name}
                </Link>,
                shortDate(g.date),
                `${g.team} ${g.is_home ? 'vs' : '@'} ${g.opponent}`,
                percent(g.p_ejection),
                g.ejected ? <strong className="text-white">Ejected</strong> : 'Not ejected',
              ],
            }))}
          />
        )}
      </LoadState>
    </Panel>
  );
}
