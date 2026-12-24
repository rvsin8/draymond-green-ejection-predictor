import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceDot,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import type { GameRisk } from '../api/types';
import { CRITICAL, GRID, INK_MUTED, SERIES, SURFACE, axisLine, axisTick, niceScale } from '../lib/chart';
import { percent, shortDate } from '../lib/format';
import { TooltipCard } from './Panel';

interface SeasonRiskChartProps {
  games: GameRisk[];
  selectedId: number | null;
  onSelect: (game: GameRisk) => void;
}

/** Pregame ejection probability for each game of a season, with outcomes. */
export function SeasonRiskChart({ games, selectedId, onSelect }: SeasonRiskChartProps) {
  const data = games.map((g, i) => ({ ...g, index: i + 1 }));
  const scale = niceScale(Math.max(...games.flatMap((g) => [g.p_ejection, g.p_baseline])) * 1.1);
  const ejected = data.filter((g) => g.ejected);
  const selected = data.find((g) => g.game_id === selectedId);

  return (
    <div>
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-300 mb-2">
        <li className="flex items-center gap-2">
          <span className="w-4 h-0.5" style={{ background: SERIES[0] }} /> Model
        </li>
        <li className="flex items-center gap-2">
          <span className="w-4 h-0.5" style={{ background: SERIES[1] }} /> Shrunken career rate
        </li>
        <li className="flex items-center gap-2">
          <span className="w-2.5 h-2.5 rounded-full" style={{ background: CRITICAL }} /> Actually
          ejected ({ejected.length})
        </li>
      </ul>
      <ResponsiveContainer width="100%" height={260}>
        <ComposedChart
          data={data}
          margin={{ top: 8, right: 12, bottom: 20, left: 4 }}
          onClick={(s) => {
            const g = s?.activePayload?.[0]?.payload as GameRisk | undefined;
            if (g) onSelect(g);
          }}
          style={{ cursor: 'pointer' }}
        >
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="index"
            type="number"
            domain={[1, Math.max(data.length, 2)]}
            tick={axisTick}
            axisLine={axisLine}
            tickLine={false}
            allowDecimals={false}
            label={{ value: 'Game played', position: 'bottom', offset: 2, fontSize: 12, fill: INK_MUTED }}
          />
          <YAxis
            domain={[0, scale.max]}
            ticks={scale.ticks}
            tickFormatter={(v: number) => `${+(v * 100).toFixed(2)}%`}
            tick={axisTick}
            axisLine={false}
            tickLine={false}
            width={52}
          />
          <Tooltip
            cursor={{ stroke: 'rgba(255,255,255,0.3)' }}
            content={({ active, payload }) => {
              const g = payload?.[0]?.payload as GameRisk | undefined;
              if (!active || !g) return null;
              return (
                <TooltipCard>
                  <p className="font-semibold text-white">
                    {shortDate(g.date)} {g.is_home ? 'vs' : '@'} {g.opponent}
                  </p>
                  <p>Model {percent(g.p_ejection)}</p>
                  <p>Shrunken career rate {percent(g.p_baseline)}</p>
                  <p>
                    Result: {g.ejected ? 'ejected' : 'not ejected'}, {g.technicals} technical
                    {g.technicals === 1 ? '' : 's'}
                  </p>
                </TooltipCard>
              );
            }}
          />
          <Line dataKey="p_baseline" stroke={SERIES[1]} strokeWidth={2} dot={false} isAnimationActive={false} />
          <Line dataKey="p_ejection" stroke={SERIES[0]} strokeWidth={2} dot={false} isAnimationActive={false} />
          {selected && (
            <ReferenceDot x={selected.index} y={selected.p_ejection} r={5} fill={SERIES[0]} stroke="#fff" strokeWidth={2} />
          )}
          {ejected.map((g) => (
            <ReferenceDot key={g.game_id} x={g.index} y={g.p_ejection} r={6} fill={CRITICAL} stroke={SURFACE} strokeWidth={2} />
          ))}
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
