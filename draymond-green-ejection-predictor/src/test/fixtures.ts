/** Test-only payloads. The names and numbers are invented. */
import type { BacktestReport, GameRisk, GameTimeline, Meta, PlayerDetail, ScenarioResult } from '../app/api/types';

export const meta: Meta = {
  version: 'test',
  live_forecasts: false,
  disclaimer: 'Retrospective statistical estimates, not live forecasts.',
  data: {
    games: 10, scheduled_games: 11, player_games: 200, players: 2, ejections: 1, technicals: 5, flagrants: 1,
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

const interval = (ci95: [number, number], diff: [number, number] | null) => ({
  ci95,
  diff_vs_reference_ci95: diff,
});
const metrics = (diff: [number, number] | null) => ({
  n: 1000, positives: 3, base_rate: 0.003, mean_prediction: 0.003, log_loss: 0.02, brier: 0.003,
  pr_auc: 0.01, roc_auc: 0.7, ece: 0.001,
  intervals: {
    log_loss: interval([0.01, 0.03], diff),
    brier: interval([0.002, 0.004], diff),
    pr_auc: interval([0.005, 0.02], diff),
  },
  diff_vs_reference: { log_loss: diff ? diff[0] : 0, brier: 0, pr_auc: 0 },
});

export const backtest = {
  target: 'ejection', served_model: 'lightgbm', reference_model: 'player_eb',
  validation: { seasons: [2018, 2019, 2020] },
  test: {
    seasons: [2021, 2022, 2023, 2024, 2025],
    models: { player_eb: metrics(null), lightgbm: metrics([-0.002, -0.001]) },
  },
  verdict: {
    model: 'lightgbm', reference: 'player_eb',
    outcome: { log_loss: 'better', brier: 'unclear', pr_auc: 'worse' },
  },
  trees_vs_logit: {
    model: 'lightgbm', reference: 'logit',
    outcome: { log_loss: 'unclear', brier: 'unclear', pr_auc: 'unclear' },
  },
  totals: {
    lightgbm: { expected: 86, observed: 100, ratio: 0.86, ratio_ci95: [0.75, 0.97], verdict: 'too low' },
  },
  daily_update: {
    half_life_game_dates: 80,
    without_update: { totals: { ratio: 0.71, ratio_ci95: [0.6, 0.8] } },
  },
  reliability: { lightgbm: [{ n: 500, predicted: 0.003, observed: 0.004, lo: 0.001, hi: 0.01 }] },
  thresholds: [], by_season: [], spotlight: [],
} as unknown as BacktestReport;
