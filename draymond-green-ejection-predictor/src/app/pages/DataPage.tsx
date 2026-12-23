import { AlertTriangle, CheckCircle2 } from 'lucide-react';
import { api, useApi } from '../api/client';
import type { DataQuality, SeasonCoverage } from '../api/types';
import { DataTable, LoadState, Panel, StatTile } from '../components/Panel';
import { percent, seasonLabel, shortDate } from '../lib/format';
import { useMeta } from '../lib/meta';

const KNOWN_GAPS = [
  'Referee assignments are not used. The feed names only the official who called a foul, which is unknown before the game.',
  'Predictions assume the player appears in the game. Injuries, suspensions and lineups are not in the source.',
  'Technicals rescinded by the league after a game may still appear, because the feed is not always corrected.',
  'Play-in and NBA Cup final games are not in the upstream archive.',
  'Coach and bench ejections are recorded in the feed but are not a prediction target.',
];

export function DataPage() {
  const quality = useApi('quality', (s) => api.quality(s));
  return <LoadState state={quality}>{(q) => <Quality q={q} />}</LoadState>;
}

function Flag({ s }: { s: SeasonCoverage }) {
  const missing = s.expected_games - s.games;
  const notes = [
    missing > 0 && `${missing} games missing`,
    s.unverified_labels > 0 && `${s.unverified_labels} unverified`,
    s.feed === 'v3' && 'newer feed format',
  ].filter(Boolean);
  const Icon = notes.length ? AlertTriangle : CheckCircle2;
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
      <Icon className={`w-4 h-4 shrink-0 ${notes.length ? 'text-amber-300' : 'text-green-400'}`} aria-hidden />
      {notes.length ? notes.join(', ') : 'Complete'}
    </span>
  );
}

function Quality({ q }: { q: DataQuality }) {
  const meta = useMeta();
  const t = q.totals;
  const expected = q.seasons.reduce((n, s) => n + s.expected_games, 0);
  return (
    <div className="space-y-6">
      <Panel
        title="Data quality"
        subtitle={`Every number comes from recorded play-by-play, ${shortDate(t.first_date)} to ${shortDate(t.last_date)}. Nothing is imputed or simulated.`}
      >
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
          <StatTile
            label="Games covered"
            value={percent(t.games / expected)}
            detail={`${t.games.toLocaleString()} of ${expected.toLocaleString()}`}
          />
          <StatTile label="Player-games" value={t.player_games.toLocaleString()} detail={`${t.players.toLocaleString()} players`} />
          <StatTile label="Recorded player ejections" value={t.ejections.toLocaleString()} detail={`${percent(t.ejection_rate)} of player-games`} />
          <StatTile
            label="Unverified labels"
            value={t.unverified_labels}
            detail="fouls imply an ejection, none recorded; left out of training"
          />
        </div>
      </Panel>
      <Panel title="Coverage by season">
        <DataTable
          caption="Coverage and label quality by season"
          align={[0, 6]}
          head={['Season', 'Games', 'Ejections', 'Technicals', 'Flagrants', 'Other-reason ejections', 'Status']}
          rows={[...q.seasons].reverse().map((s) => ({
            key: `${s.season}-${s.playoffs}`,
            cells: [
              `${seasonLabel(s.season)}${s.playoffs ? ' playoffs' : ''}`,
              `${s.games.toLocaleString()} / ${s.expected_games.toLocaleString()}`,
              s.ejections,
              s.technicals.toLocaleString(),
              s.flagrants,
              s.ejections_other_reason,
              <Flag s={s} />,
            ],
          }))}
        />
        <p className="text-xs text-slate-400 mt-3">
          “Other-reason” ejections happened without two technicals or a flagrant 2 on record, for
          example fights, two flagrant 1s or a referee's discretion.
        </p>
      </Panel>
      <Panel title="Known gaps">
        <ul className="list-disc pl-5 space-y-1.5 text-sm text-slate-300">
          {KNOWN_GAPS.map((g) => (
            <li key={g}>{g}</li>
          ))}
        </ul>
        {meta && (
          <p className="text-sm text-slate-400 mt-4">
            Source:{' '}
            <a className="text-blue-300 hover:underline" href={meta.source.repository}>
              {meta.source.repository.replace('https://github.com/', '')}
            </a>{' '}
            at commit {meta.source.commit.slice(0, 8)} ({meta.source.license}), collected from
            stats.nba.com.
          </p>
        )}
      </Panel>
    </div>
  );
}
