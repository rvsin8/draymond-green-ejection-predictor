import { useEffect, useState, type ReactNode } from 'react';
import { api, useApi } from '../api/client';
import type { PlayerDetail, PregameTarget, ScenarioResult } from '../api/types';
import { ContributingFactors } from '../components/ContributingFactors';
import { KindBadge, LoadState, Panel, selectClass } from '../components/Panel';
import { PlayerSearch } from '../components/PlayerSearch';
import { percent, shortDate, times } from '../lib/format';
import { useMeta } from '../lib/meta';

const CHECKPOINTS: [number, string][] = [
  [6, 'Mid Q1'],
  [12, 'End of Q1'],
  [18, 'Mid Q2'],
  [24, 'Halftime'],
  [30, 'Mid Q3'],
  [36, 'End of Q3'],
  [42, 'Mid Q4'],
];

function useDebounced<T>(value: T, ms = 200): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(timer);
  }, [value, ms]);
  return settled;
}

export function ScenarioPage() {
  const meta = useMeta();
  const [playerId, setPlayerId] = useState(203110);
  const [mode, setMode] = useState<'pregame' | 'ingame'>('pregame');
  const player = useApi(`player:${playerId}`, (s) => api.player(playerId, s));
  return (
    <div className="space-y-6">
      <Panel
        title="Scenario explorer"
        subtitle={`Describe a situation and see what the model estimates from a player's history through ${meta ? shortDate(meta.data.last_date) : 'the last game in the data'}. It does not know today's schedule, rosters or injuries.`}
        action={<KindBadge kind="scenario" />}
      >
        <div className="flex flex-wrap items-center gap-3">
          <PlayerSearch label="Change player" onSelect={(p) => setPlayerId(p.player_id)} />
          <div role="group" aria-label="Scenario type" className="flex rounded-xl border border-white/15 overflow-hidden">
            {(['pregame', 'ingame'] as const).map((m) => (
              <button
                key={m}
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
                className={`px-4 py-2 text-sm ${mode === m ? 'bg-white/15 text-white' : 'text-slate-300 hover:bg-white/5'}`}
              >
                {m === 'pregame' ? 'Before the game' : 'During the game'}
              </button>
            ))}
          </div>
        </div>
      </Panel>
      <LoadState state={player}>
        {(p) =>
          !p.scenario_available ? (
            <p className="text-sm text-slate-300">
              {p.name} did not play in the latest season, so there is no current history to build on.
              Their backtested seasons are on the player page.
            </p>
          ) : mode === 'pregame' ? (
            <Pregame player={p} teams={meta?.teams ?? []} />
          ) : (
            <InGame player={p} />
          )
        }
      </LoadState>
    </div>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block text-sm text-slate-300">
      <span className="block mb-1">{label}</span>
      {children}
    </label>
  );
}

function Choice<T extends string | number>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: [T, string][];
  onChange: (value: T) => void;
}) {
  return (
    <Field label={label}>
      <select
        className={`${selectClass} w-full`}
        value={value}
        onChange={(e) => onChange(options.find(([v]) => String(v) === e.target.value)![0])}
      >
        {options.map(([v, text]) => (
          <option key={v} value={v}>
            {text}
          </option>
        ))}
      </select>
    </Field>
  );
}

const range = (lo: number, hi: number): [number, string][] =>
  Array.from({ length: hi - lo + 1 }, (_, i) => [lo + i, String(lo + i)]);

function Pregame({ player, teams }: { player: PlayerDetail; teams: string[] }) {
  const [target, setTarget] = useState<PregameTarget>('ejection');
  const [opponent, setOpponent] = useState('');
  const [venue, setVenue] = useState<'home' | 'away'>('home');
  const [stage, setStage] = useState<'regular' | 'playoffs'>('regular');
  const [rest, setRest] = useState(2);
  const [techs, setTechs] = useState(0);
  const body = useDebounced(
    JSON.stringify({
      player_id: player.player_id,
      target,
      opponent: opponent || null,
      is_home: venue === 'home',
      playoffs: stage === 'playoffs',
      rest_days: rest,
      season_techs: techs,
    }),
  );
  const result = useApi(`pregame:${body}`, (s) => api.pregame(JSON.parse(body), s));
  return (
    <Layout
      player={player}
      result={<LoadState state={result}>{(r) => <Result r={r} what={target} />}</LoadState>}
      factors={result.data}
    >
      <Choice label="Event" value={target} onChange={setTarget} options={[['ejection', 'Ejection'], ['technical', 'Technical foul'], ['flagrant', 'Flagrant foul']]} />
      <Choice label="Opponent" value={opponent} onChange={setOpponent} options={[['', 'Average opponent'], ...teams.filter((t) => t !== player.team).map((t): [string, string] => [t, t])]} />
      <Choice label="Venue" value={venue} onChange={setVenue} options={[['home', 'Home'], ['away', 'Away']]} />
      <Choice label="Stage" value={stage} onChange={setStage} options={[['regular', 'Regular season'], ['playoffs', 'Playoffs']]} />
      <Choice label="Days since last game" value={rest} onChange={setRest} options={range(1, 10)} />
      <Choice label="Technicals this season" value={techs} onChange={setTechs} options={range(0, 20)} />
    </Layout>
  );
}

function InGame({ player }: { player: PlayerDetail }) {
  const [minute, setMinute] = useState(24);
  const [technicals, setTechnicals] = useState(1);
  const [flagrants, setFlagrants] = useState(0);
  const [fouls, setFouls] = useState(2);
  const [margin, setMargin] = useState(0);
  const body = useDebounced(
    JSON.stringify({ player_id: player.player_id, minute, technicals, flagrants, fouls, margin }),
  );
  const result = useApi(`ingame:${body}`, (s) => api.ingame(JSON.parse(body), s));
  return (
    <Layout
      player={player}
      result={<LoadState state={result}>{(r) => <Result r={r} what="ejection in the rest of the game" />}</LoadState>}
      factors={result.data}
    >
      <Choice label="Point in the game" value={minute} onChange={setMinute} options={CHECKPOINTS} />
      <Choice label="Technicals so far" value={technicals} onChange={setTechnicals} options={range(0, 1)} />
      <Choice label="Flagrants so far" value={flagrants} onChange={setFlagrants} options={range(0, 1)} />
      <Choice label="Personal fouls" value={fouls} onChange={setFouls} options={range(0, 6)} />
      <Field label={`Score: ${margin === 0 ? 'tied' : margin > 0 ? `up ${margin}` : `down ${-margin}`}`}>
        <input
          type="range"
          min={-30}
          max={30}
          value={margin}
          onChange={(e) => setMargin(Number(e.target.value))}
          className="w-full accent-blue-400"
        />
      </Field>
    </Layout>
  );
}

function Layout({
  player,
  children,
  result,
  factors,
}: {
  player: PlayerDetail;
  children: ReactNode;
  result: ReactNode;
  factors: ScenarioResult | null;
}) {
  return (
    <div className="space-y-6">
      <div className="grid lg:grid-cols-2 gap-6">
        <Panel title={player.name} subtitle={player.team}>
          <div className="grid sm:grid-cols-2 gap-4">{children}</div>
        </Panel>
        <Panel title="Estimate">{result}</Panel>
      </div>
      {factors && (
        <ContributingFactors
          title="What moved the estimate"
          subtitle="How much each input multiplies the odds compared with an average player-game. These are associations in past data, not causes."
          factors={factors.contributions.map((c) => ({ label: c.label, multiplier: c.odds_multiplier }))}
        />
      )}
    </div>
  );
}

function Result({ r, what }: { r: ScenarioResult; what: string }) {
  return (
    <div className="text-center py-4">
      <div className="text-6xl font-bold text-white">{percent(r.probability)}</div>
      <p className="text-slate-300 mt-3">modelled chance of {what === 'technical' || what === 'flagrant' ? `a ${what} foul` : what === 'ejection' ? 'an ejection' : what}</p>
      <p className="text-sm text-slate-400 mt-1">
        {times(r.relative_risk)} the league average of {percent(r.league_rate)}
      </p>
      <p className="text-xs text-slate-400 mt-4 max-w-md mx-auto">{r.note}</p>
    </div>
  );
}
