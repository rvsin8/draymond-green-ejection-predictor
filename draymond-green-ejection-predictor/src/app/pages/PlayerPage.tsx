import { useState } from 'react';
import { useNavigate, useParams } from 'react-router';
import { api, useApi } from '../api/client';
import type { GameRisk, PlayerDetail } from '../api/types';
import { DataTable, KindBadge, LoadState, Panel, StatTile, selectClass } from '../components/Panel';
import { PlayerSearch } from '../components/PlayerSearch';
import { RiskTimeline } from '../components/RiskTimeline';
import { SeasonRiskChart } from '../components/SeasonRiskChart';
import { oneIn, percent, seasonLabel, shortDate } from '../lib/format';
import { useMeta } from '../lib/meta';

export function PlayerPage() {
  const id = Number(useParams().playerId);
  const navigate = useNavigate();
  const meta = useMeta();
  const player = useApi(`player:${id}`, (s) => api.player(id, s));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-3">
        <PlayerSearch onSelect={(p) => navigate(`/player/${p.player_id}`)} />
        <div className="flex flex-wrap gap-2">
          {meta?.spotlight_players.map((p) => (
            <button
              key={p.player_id}
              onClick={() => navigate(`/player/${p.player_id}`)}
              aria-current={p.player_id === id ? 'page' : undefined}
              className={`rounded-full border px-3 py-1.5 text-xs transition-colors ${
                p.player_id === id
                  ? 'bg-white/15 border-white/30 text-white'
                  : 'border-white/10 text-slate-300 hover:bg-white/10'
              }`}
            >
              {p.name}
            </button>
          ))}
        </div>
      </div>
      <LoadState state={player}>{(p) => <Profile key={p.player_id} player={p} />}</LoadState>
    </div>
  );
}

function Profile({ player }: { player: PlayerDetail }) {
  const { raw, shrunk, ci95 } = player.ejection_rate;
  return (
    <div className="space-y-6">
      <Panel>
        <h1 className="text-3xl font-bold text-white">{player.name}</h1>
        <p className="text-slate-400 text-sm mt-1">
          {player.team} · {seasonLabel(player.first_season)} to {seasonLabel(player.last_season)}
        </p>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 mt-5">
          <StatTile
            label="Ejections"
            value={player.ejections}
            detail={`in ${player.games.toLocaleString()} games`}
          />
          <StatTile
            label="Estimated ejection rate"
            value={percent(shrunk)}
            detail={`95% interval ${percent(ci95[0])} to ${percent(ci95[1])}; raw ${percent(raw)}`}
          />
          <StatTile
            label="Unsportsmanlike technicals"
            value={player.technicals}
            detail="excludes hanging, delay, defensive 3s"
          />
          <StatTile label="Flagrant fouls" value={player.flagrants} detail="type 1 and type 2" />
        </div>
        <ul className="mt-4 space-y-1 text-xs text-slate-400">
          <li>
            The estimated rate describes the career record, pulled toward the league average for
            small samples: {oneIn(shrunk)} games. It is not a model prediction.
          </li>
          {player.history_truncated && (
            <li>Play-by-play starts in 1996-97. Any earlier career is missing from these totals.</li>
          )}
          {player.unverified_labels > 0 && (
            <li>
              {player.unverified_labels} game(s) have fouls that imply an ejection but no recorded
              one. They are not counted as ejections.
            </li>
          )}
        </ul>
      </Panel>
      <SeasonSection player={player} />
      <Panel title="Season by season" subtitle="Regular season and playoffs combined">
        <DataTable
          caption={`Disciplinary events by season for ${player.name}`}
          align={[0, 1]}
          head={['Season', 'Team', 'Games', 'Technicals', 'Flagrants', 'Ejections']}
          rows={[...player.seasons].reverse().map((s) => ({
            key: s.season,
            cells: [seasonLabel(s.season), s.team, s.games, s.technicals, s.flagrants, s.ejections],
          }))}
        />
      </Panel>
    </div>
  );
}

function SeasonSection({ player }: { player: PlayerDetail }) {
  const range = player.backtest_seasons;
  const [season, setSeason] = useState(range?.[1] ?? 0);
  const [picked, setPicked] = useState<GameRisk | null>(null);
  const games = useApi(range ? `games:${player.player_id}:${season}` : null, (s) =>
    api.games(player.player_id, season, s),
  );
  // Without a pick, open on the most eventful game so the timeline has a story.
  const fallback = games.data?.reduce<GameRisk | null>((best, g) => {
    const weight = (x: GameRisk) => (x.ejected ? 10 : 0) + x.technicals * 2 + x.flagrants;
    return !best || weight(g) > weight(best) ? g : best;
  }, null);
  const inSeason = picked && games.data?.some((g) => g.game_id === picked.game_id);
  const game = (inSeason ? picked : fallback) ?? null;
  const timeline = useApi(game ? `timeline:${player.player_id}:${game.game_id}` : null, (s) =>
    api.timeline(player.player_id, game!.game_id, s),
  );

  if (!range)
    return (
      <Panel title="Backtested risk">
        <p className="text-sm text-slate-400">
          Predictions start in 2000-01, once there are enough earlier seasons to train on. This
          player has no games after that.
        </p>
      </Panel>
    );
  const seasons = player.seasons.map((s) => s.season).filter((s) => s >= range[0]);
  return (
    <>
      <Panel
        title="Pregame ejection risk by game"
        subtitle="The model is trained only on earlier seasons, and its overall level is updated after each game date. Select a game to see it unfold."
        action={
          <div className="flex flex-wrap items-center gap-3">
            <KindBadge kind="backtest" />
            <select
              aria-label="Season"
              className={selectClass}
              value={season}
              onChange={(e) => setSeason(Number(e.target.value))}
            >
              {[...seasons].reverse().map((s) => (
                <option key={s} value={s}>
                  {seasonLabel(s)}
                </option>
              ))}
            </select>
          </div>
        }
      >
        <LoadState state={games}>
          {(rows) => (
            <>
              <SeasonRiskChart games={rows} selectedId={game?.game_id ?? null} onSelect={setPicked} />
              <details className="mt-3 text-sm text-slate-300">
                <summary className="cursor-pointer text-slate-400">Show as a table</summary>
                <div className="max-h-80 overflow-y-auto mt-2">
                  <DataTable
                    caption="Predicted and actual results by game"
                    align={[0, 1, 5]}
                    head={['Date', 'Opponent', 'Model', 'Career rate', 'Techs', 'Result', '']}
                    rows={rows.map((g) => ({
                      key: g.game_id,
                      highlight: g.game_id === game?.game_id,
                      cells: [
                        shortDate(g.date),
                        `${g.is_home ? 'vs' : '@'} ${g.opponent}${g.playoffs ? ' (playoffs)' : ''}`,
                        percent(g.p_ejection),
                        percent(g.p_baseline),
                        g.technicals,
                        g.ejected
                          ? 'Ejected'
                          : g.label_status === 'unverified'
                            ? 'Unverified'
                            : 'Not ejected',
                        <button
                          onClick={() => setPicked(g)}
                          className="text-blue-300 hover:underline"
                          aria-label={`Show timeline for ${shortDate(g.date)}`}
                        >
                          Timeline
                        </button>,
                      ],
                    }))}
                  />
                </div>
              </details>
            </>
          )}
        </LoadState>
      </Panel>
      <Panel title="In-game risk timeline" action={<KindBadge kind="backtest" />}>
        {game ? (
          <LoadState state={timeline}>{(t) => <RiskTimeline timeline={t} />}</LoadState>
        ) : (
          <p className="text-sm text-slate-400">No games in this season.</p>
        )}
      </Panel>
    </>
  );
}
