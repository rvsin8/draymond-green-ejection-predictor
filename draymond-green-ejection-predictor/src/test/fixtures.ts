/** Test-only payloads. The names and numbers are invented. */
import type { GameRisk, GameTimeline, Meta, PlayerDetail, ScenarioResult } from '../app/api/types';

export const meta: Meta = {
  version: 'test',
  live_forecasts: false,
  disclaimer: 'Retrospective statistical estimates, not live forecasts.',
  data: {
    games: 10, player_games: 200, players: 2, ejections: 1, technicals: 5, flagrants: 1,
    unverified_labels: 0, ejection_rate: 0.005, first_date: '1996-11-01', last_date: '2026-06-13',
  },
  splits: { train: [1997, 2017], validation: [2018, 2020], test: [2021, 2025] },
  served_models: {} as Meta['served_models'],
  spotlight_players: [{ player_id: 203110, name: 'Test Forward' }],
  teams: ['AAA', 'BBB'],
  source: { repository: 'https://github.com/x/y', commit: 'a'.repeat(40), license: 'Apache-2.0' },
};

export const player: PlayerDetail = {
  player_id: 203110, name: 'Test Forward', team: 'AAA', first_season: 1996, last_season: 2025,
  games: 100, ejections: 3, technicals: 20, flagrants: 4, unverified_labels: 1,
  history_truncated: true,
  ejection_rate: { raw: 0.03, shrunk: 0.012, ci95: [0.004, 0.025] },
  seasons: [
    { season: 1996, team: 'AAA', games: 50, ejections: 1, technicals: 8, flagrants: 1 },
    { season: 2025, team: 'AAA', games: 50, ejections: 2, technicals: 12, flagrants: 3 },
  ],
  backtest_seasons: [2025, 2025],
  scenario_available: true,
};

export const game: GameRisk = {
  game_id: 7, season: 2025, date: '2025-11-02', team: 'AAA', opponent: 'BBB', is_home: true,
  playoffs: false, kind: 'backtest', p_ejection: 0.021, p_baseline: 0.012, p_technical: 0.1,
  p_flagrant: 0.01, technicals: 2, flagrants: 0, ejected: true, label_status: 'recorded',
};

export const timeline: GameTimeline = {
  player_id: 203110,
  game,
  points: [{ minute: 6, p: 0.02 }, { minute: 12, p: 0.08 }],
  events: [{ minute: 7.5, kind: 'tech' }, { minute: 14, kind: 'ejection' }],
};

export const scenario: ScenarioResult = {
  kind: 'scenario', target: 'ejection', probability: 0.0213, league_rate: 0.0026,
  relative_risk: 8.2, data_through: '2026-06-13',
  contributions: [{ feature: 'log_eb_tech', label: 'Career technical rate', value: -1.5, odds_multiplier: 2.4 }],
  note: 'Hypothetical scenario.',
};
