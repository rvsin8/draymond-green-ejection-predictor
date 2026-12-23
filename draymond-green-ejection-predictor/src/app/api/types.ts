/** Mirrors the pydantic schemas in ml/src/ejection_lab/api.py. */

export type PregameTarget = 'ejection' | 'technical' | 'flagrant';
export type Target = PregameTarget | 'ejection_rest_of_game';

export interface PlayerSummary {
  player_id: number;
  name: string;
  team: string;
  first_season: number;
  last_season: number;
  games: number;
  ejections: number;
  technicals: number;
  flagrants: number;
  unverified_labels: number;
  history_truncated: boolean;
}

export interface SeasonLine {
  season: number;
  team: string;
  games: number;
  ejections: number;
  technicals: number;
  flagrants: number;
}

export interface PlayerDetail extends PlayerSummary {
  ejection_rate: { raw: number; shrunk: number; ci95: [number, number] };
  seasons: SeasonLine[];
  backtest_seasons: [number, number] | null;
  scenario_available: boolean;
}

export interface GameRisk {
  game_id: number;
  season: number;
  date: string;
  team: string;
  opponent: string;
  is_home: boolean;
  playoffs: boolean;
  kind: 'backtest';
  p_ejection: number;
  p_baseline: number;
  p_technical: number;
  p_flagrant: number;
  technicals: number;
  flagrants: number;
  ejected: boolean;
  label_status: 'recorded' | 'unverified';
}

export interface TopGame extends GameRisk {
  player_id: number;
  name: string;
}

export interface GameTimeline {
  player_id: number;
  game: GameRisk;
  points: { minute: number; p: number }[];
  events: { minute: number; kind: string }[];
}

export interface Contribution {
  feature: string;
  label: string;
  value: number;
  odds_multiplier: number;
}

export interface ScenarioResult {
  kind: 'scenario';
  target: Target;
  probability: number;
  league_rate: number;
  relative_risk: number;
  data_through: string;
  contributions: Contribution[];
  note: string;
}

export interface PregameScenario {
  player_id: number;
  target: PregameTarget;
  opponent: string | null;
  is_home: boolean;
  playoffs: boolean;
  rest_days: number;
  season_techs: number;
}

export interface InGameScenario {
  player_id: number;
  minute: number;
  technicals: number;
  flagrants: number;
  fouls: number;
  margin: number;
}

export interface Verdict {
  model: string;
  reference: string;
  /** From the 95% interval of the paired difference on test seasons. */
  outcome: Partial<Record<'log_loss' | 'brier' | 'pr_auc', 'better' | 'worse' | 'unclear'>>;
}

export interface Meta {
  version: string;
  live_forecasts: false;
  disclaimer: string;
  data: DataTotals;
  splits: Record<'train' | 'validation' | 'test', [number, number]>;
  served_models: Record<
    Target,
    { backtest: string; scenario: string; reference: string; verdict: Verdict }
  >;
  spotlight_players: { player_id: number; name: string }[];
  teams: string[];
  source: { repository: string; commit: string; license: string };
}

export interface DataTotals {
  /** Games with play-by-play; `scheduled_games` also counts those without. */
  games: number;
  scheduled_games: number;
  player_games: number;
  players: number;
  ejections: number;
  technicals: number;
  flagrants: number;
  unverified_labels: number;
  ejection_rate: number;
  first_date: string;
  last_date: string;
}

type MetricName = 'log_loss' | 'brier' | 'pr_auc';

export interface PointMetrics {
  n: number;
  positives: number;
  base_rate: number;
  mean_prediction: number;
  log_loss: number;
  brier: number;
  pr_auc: number;
  roc_auc: number;
  ece: number;
}

export interface TestMetrics extends PointMetrics {
  intervals: Record<
    MetricName,
    { ci95: [number, number]; diff_vs_reference_ci95: [number, number] | null }
  >;
  diff_vs_reference: Record<MetricName, number>;
}

export interface ReliabilityBin {
  n: number;
  predicted: number;
  observed: number;
  lo: number;
  hi: number;
}

export interface BacktestReport {
  target: Target;
  reference_model: string;
  served_model: string;
  validation: { seasons: number[]; models: Record<string, PointMetrics> };
  test: { seasons: number[]; models: Record<string, TestMetrics> };
  test_frozen_split: { description: string; models: Record<string, PointMetrics> };
  verdict: Verdict;
  trees_vs_logit: Verdict;
  /** Ejection targets only: the level is re-centred after every game date. */
  daily_update?: {
    half_life_game_dates: number;
    without_update: PointMetrics & { totals: { ratio: number; ratio_ci95: [number, number] } };
    vs_without_update: Verdict;
    vs_reference_with_update: Verdict;
  } | null;
  totals: Record<
    string,
    {
      expected: number;
      observed: number;
      ratio: number;
      ratio_ci95: [number, number];
      verdict: 'too low' | 'too high' | 'consistent';
    }
  >;
  reliability: Record<string, ReliabilityBin[]>;
  thresholds: {
    rule: string;
    threshold: number;
    flagged: number;
    true_positives: number;
    precision: number | null;
    recall: number | null;
    precision_ci95: [number, number];
  }[];
  by_season: {
    season: number;
    model: string;
    n: number;
    positives: number;
    log_loss: number;
    brier: number;
    pr_auc: number | null;
    expected: number;
  }[];
  spotlight: {
    player_id: number;
    player: string;
    seasons: [number, number];
    n: number;
    events: number;
    observed_rate: number;
    observed_rate_ci95: [number, number];
    expected_events: Record<string, number>;
  }[];
}

export interface SeasonCoverage {
  season: number;
  playoffs: boolean;
  games: number;
  expected_games: number;
  player_games: number;
  ejections: number;
  technicals: number;
  flagrants: number;
  unverified_labels: number;
  ejections_other_reason: number;
  feed: 'v2' | 'v3';
}

export interface DataQuality {
  seasons: SeasonCoverage[];
  totals: DataTotals;
  exclusions: Record<string, number>;
  feed_crosscheck: Record<string, number | boolean>[];
}
