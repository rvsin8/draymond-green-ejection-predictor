import { X } from 'lucide-react';
import { useSearchParams } from 'react-router';
import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { api, useApi } from '../api/client';
import type { PlayerDetail } from '../api/types';
import { DataTable, LoadState, Panel, TooltipCard } from '../components/Panel';
import { PlayerSearch } from '../components/PlayerSearch';
import { GRID, INK_MUTED, SERIES, SURFACE, axisLine, axisTick, niceScale } from '../lib/chart';
import { percent, seasonLabel } from '../lib/format';

/** Three is the most the palette can keep distinguishable when lines cross. */
const MAX_PLAYERS = SERIES.length;
const DEFAULT_IDS = [203110, 1628415, 739];

const perHundred = (events: number, games: number) => (100 * events) / games;

export function ComparePage() {
  const [params, setParams] = useSearchParams();
  const parsed = (params.get('ids') ?? '').split(',').map(Number).filter(Boolean);
  const ids = (parsed.length ? parsed : DEFAULT_IDS).slice(0, MAX_PLAYERS);
  const setIds = (next: number[]) => setParams({ ids: next.join(',') }, { replace: true });
  const state = useApi(ids.length >= 2 ? `compare:${ids}` : null, (s) => api.compare(ids, s));

  return (
    <div className="space-y-6">
      <Panel
        title="Compare players"
        subtitle={`Up to ${MAX_PLAYERS} players, any era since 1996-97. Raw rates are what happened; estimated rates account for how many games each player played.`}
      >
        {ids.length < MAX_PLAYERS ? (
          <PlayerSearch
            label="Add a player"
            onSelect={(p) => !ids.includes(p.player_id) && setIds([...ids, p.player_id])}
          />
        ) : (
          <p className="text-sm text-slate-400">Remove a player to add another.</p>
        )}
      </Panel>
      {ids.length < 2 ? (
        <p className="text-sm text-slate-400">Add at least two players.</p>
      ) : (
        <LoadState state={state}>
          {(players) => (
            <div className="space-y-6">
              <Intervals
                players={players}
                onRemove={ids.length > 2 ? (id) => setIds(ids.filter((i) => i !== id)) : undefined}
              />
              <CareerLines players={players} />
              <Panel title="Career totals">
                <DataTable
                  caption="Career totals for the selected players"
                  align={[0, 1]}
                  head={['Player', 'Seasons', 'Games', 'Technicals', 'Per 100 games', 'Flagrants', 'Ejections', 'Per 100 games (ej.)']}
                  rows={players.map((p) => ({
                    key: p.player_id,
                    cells: [
                      p.name,
                      `${seasonLabel(p.first_season)}${p.history_truncated ? '*' : ''} to ${seasonLabel(p.last_season)}`,
                      p.games.toLocaleString(),
                      p.technicals,
                      perHundred(p.technicals, p.games).toFixed(1),
                      p.flagrants,
                      p.ejections,
                      perHundred(p.ejections, p.games).toFixed(2),
                    ],
                  }))}
                />
                {players.some((p) => p.history_truncated) && (
                  <p className="text-xs text-slate-400 mt-2">
                    * Play-by-play starts in 1996-97, so earlier seasons are missing.
                  </p>
                )}
              </Panel>
            </div>
          )}
        </LoadState>
      )}
    </div>
  );
}

function Intervals({
  players,
  onRemove,
}: {
  players: PlayerDetail[];
  onRemove?: (id: number) => void;
}) {
  const { max, ticks } = niceScale(Math.max(...players.map((p) => p.ejection_rate.ci95[1])));
  const at = (p: number) => `${(100 * p) / max}%`;
  return (
    <Panel
      title="Estimated ejection rate per game"
      subtitle="Dot: estimate. Bar: 95% credible interval. Overlapping bars mean the data cannot cleanly separate the players."
    >
      <div className="space-y-4">
        {players.map((p, i) => {
          const { shrunk, ci95 } = p.ejection_rate;
          return (
            <div key={p.player_id} className="grid grid-cols-[1fr_auto] sm:grid-cols-[11rem_1fr_3.5rem] gap-x-4 items-center">
              <div className="flex items-center gap-2 text-sm text-white min-w-0">
                <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: SERIES[i] }} />
                <span className="truncate">{p.name}</span>
                {onRemove && (
                  <button
                    onClick={() => onRemove(p.player_id)}
                    aria-label={`Remove ${p.name}`}
                    className="p-1 rounded hover:bg-white/10 text-slate-400"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                )}
              </div>
              <div
                className="relative h-6 order-last col-span-2 sm:order-none sm:col-span-1"
                title={`${percent(ci95[0])} to ${percent(ci95[1])}`}
                role="img"
                aria-label={`${p.name}: ${percent(shrunk)}, interval ${percent(ci95[0])} to ${percent(ci95[1])}`}
              >
                <div className="absolute inset-x-0 top-1/2 h-px bg-white/10" />
                <div
                  className="absolute top-1/2 -translate-y-1/2 h-1.5 rounded-full opacity-50"
                  style={{ left: at(ci95[0]), width: at(ci95[1] - ci95[0]), background: SERIES[i] }}
                />
                <div
                  className="absolute top-1/2 w-3 h-3 -translate-x-1/2 -translate-y-1/2 rounded-full"
                  style={{ left: at(shrunk), background: SERIES[i], boxShadow: `0 0 0 2px ${SURFACE}` }}
                />
              </div>
              <div className="text-sm text-white text-right tabular-nums">{percent(shrunk)}</div>
            </div>
          );
        })}
        <div className="grid sm:grid-cols-[11rem_1fr_3.5rem] gap-x-4">
          <div className="hidden sm:block" />
          <div data-axis className="relative h-4 text-xs text-slate-400">
            {ticks.map((t) => (
            <span key={t} className="absolute -translate-x-1/2" style={{ left: at(t) }}>
              {+(t * 100).toFixed(2)}%
            </span>
          ))}
          </div>
          <div className="hidden sm:block" />
        </div>
      </div>
    </Panel>
  );
}

function CareerLines({ players }: { players: PlayerDetail[] }) {
  const longest = Math.max(...players.map((p) => p.seasons.length));
  const rows = Array.from({ length: longest }, (_, i) => ({
    year: i + 1,
    ...Object.fromEntries(
      players.map((p) => {
        const s = p.seasons[i];
        // Rates over a handful of games are noise that would set the scale.
        return [p.player_id, s && s.games >= 20 ? perHundred(s.technicals, s.games) : null];
      }),
    ),
  }));
  const scale = niceScale(
    Math.max(...rows.flatMap((r) => players.map((p) => Number((r as never)[p.player_id]) || 0))),
  );
  return (
    <Panel
      title="Technicals per 100 games, by season of career"
      subtitle="Lined up by season played so different eras can be compared. Seasons under 20 games are left out."
    >
      <ul className="flex flex-wrap gap-x-5 gap-y-1 text-xs text-slate-300 mb-2">
        {players.map((p, i) => (
          <li key={p.player_id} className="flex items-center gap-2">
            <span className="w-4 h-0.5" style={{ background: SERIES[i] }} /> {p.name}
          </li>
        ))}
      </ul>
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={rows} margin={{ top: 8, right: 12, bottom: 20, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis
            dataKey="year"
            tick={axisTick}
            axisLine={axisLine}
            tickLine={false}
            label={{ value: 'Season in the data', position: 'bottom', offset: 2, fontSize: 12, fill: INK_MUTED }}
          />
          <YAxis domain={[0, scale.max]} ticks={scale.ticks} tick={axisTick} axisLine={false} tickLine={false} width={40} />
          <Tooltip
            cursor={{ stroke: 'rgba(255,255,255,0.3)' }}
            content={({ active, label }) =>
              active ? (
                <TooltipCard>
                  <p className="font-semibold text-white mb-1">Season {label}</p>
                  {players.map((p, i) => {
                    const s = p.seasons[Number(label) - 1];
                    return s ? (
                      <p key={p.player_id} className="flex items-center gap-2">
                        <span className="w-2 h-2 rounded-full" style={{ background: SERIES[i] }} />
                        {p.name}, {seasonLabel(s.season)}: {s.technicals} in {s.games} games
                      </p>
                    ) : null;
                  })}
                </TooltipCard>
              ) : null
            }
          />
          {players.map((p, i) => (
            <Line
              key={p.player_id}
              dataKey={String(p.player_id)}
              stroke={SERIES[i]}
              strokeWidth={2}
              dot={{ r: 4, fill: SERIES[i], stroke: SURFACE, strokeWidth: 2 }}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </Panel>
  );
}
