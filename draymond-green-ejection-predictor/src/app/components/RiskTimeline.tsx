import {
  CartesianGrid,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { GameTimeline } from '../api/types';
import { CRITICAL, GRID, INK_MUTED, SERIES, SURFACE, axisLine, axisTick, niceScale } from '../lib/chart';
import { EVENT_LABELS, percent, shortDate } from '../lib/format';
import { TooltipCard } from './Panel';

const clock = (minute: number) => {
  if (minute > 48) return `overtime, ${Math.floor(minute)} min played`;
  const quarter = Math.min(4, Math.floor(minute / 12) + 1);
  const left = quarter * 12 - minute;
  const seconds = Math.round(left * 60);
  return `Q${quarter} ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}`;
};

/** In-game risk at the model's checkpoints, with what happened in between. */
export function RiskTimeline({ timeline }: { timeline: GameTimeline }) {
  const { game, points, events } = timeline;
  if (!points.length)
    return (
      <p className="text-sm text-slate-400">
        No in-game timeline is stored for this game. Before 2021-22, timelines are kept only for
        games with a technical, flagrant or ejection.
      </p>
    );
  const scale = niceScale(Math.max(...points.map((p) => p.p)) * 1.1);
  const end = Math.max(48, ...events.map((e) => e.minute));
  return (
    <div>
      <p className="text-sm text-slate-300 mb-3">
        {shortDate(game.date)} {game.is_home ? 'vs' : '@'} {game.opponent}. Each point is the
        chance of ejection in the <em>rest</em> of the game, using only what had happened by then.
      </p>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={points} margin={{ top: 12, right: 16, bottom: 20, left: 4 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="minute"
            type="number"
            domain={[0, end]}
            ticks={[0, 12, 24, 36, 48]}
            tickFormatter={(m: number) => (m === 0 ? 'Tip' : m === 24 ? 'Half' : m === 48 ? 'End' : `Q${m / 12} end`)}
            tick={axisTick}
            axisLine={axisLine}
            tickLine={false}
          />
          <YAxis
            domain={[0, scale.max]}
            ticks={scale.ticks}
            tickFormatter={(v: number) => `${+(v * 100).toFixed(2)}%`}
            tick={axisTick}
            axisLine={false}
            tickLine={false}
            width={56}
          />
          <Tooltip
            cursor={{ stroke: 'rgba(255,255,255,0.3)' }}
            content={({ active, payload }) => {
              const p = payload?.[0]?.payload as { minute: number; p: number } | undefined;
              return active && p ? (
                <TooltipCard>
                  <p className="font-semibold text-white">After {p.minute} minutes</p>
                  <p>Ejected later: {percent(p.p)}</p>
                </TooltipCard>
              ) : null;
            }}
          />
          {events.map((e, i) => (
            <ReferenceLine
              key={i}
              x={e.minute}
              stroke={e.kind === 'ejection' ? CRITICAL : INK_MUTED}
              strokeWidth={1.5}
              strokeDasharray={e.kind === 'ejection' ? undefined : '6 4'}
            />
          ))}
          <Line
            dataKey="p"
            stroke={SERIES[0]}
            strokeWidth={2}
            isAnimationActive={false}
            dot={{ r: 4, fill: SERIES[0], stroke: SURFACE, strokeWidth: 2 }}
            activeDot={{ r: 6 }}
          />
        </LineChart>
      </ResponsiveContainer>
      {events.length ? (
        <ol className="mt-2 space-y-1 text-sm text-slate-300">
          {events.map((e, i) => (
            <li key={i} className="flex items-center gap-2">
              <span
                aria-hidden
                className="w-0.5 h-4"
                style={{ background: e.kind === 'ejection' ? CRITICAL : INK_MUTED }}
              />
              <span className="text-slate-400 tabular-nums w-20">{clock(e.minute)}</span>
              {EVENT_LABELS[e.kind] ?? e.kind}
            </li>
          ))}
        </ol>
      ) : (
        <p className="text-sm text-slate-400">No technicals, flagrants or ejection in this game.</p>
      )}
    </div>
  );
}
