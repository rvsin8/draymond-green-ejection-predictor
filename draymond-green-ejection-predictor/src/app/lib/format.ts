export const seasonLabel = (season: number) =>
  `${season}-${String((season + 1) % 100).padStart(2, '0')}`;

/** Small probabilities need more digits: 0.26%, 3.1%, 41%. */
export function percent(p: number): string {
  const x = p * 100;
  if (x === 0) return '0%';
  if (x < 0.01) return '<0.01%';
  return `${x.toFixed(x < 1 ? 2 : x < 10 ? 1 : 0)}%`;
}

export const oneIn = (p: number) => (p > 0 ? `about 1 in ${Math.round(1 / p).toLocaleString()}` : '');

export const times = (x: number) => `${x < 10 ? x.toFixed(1) : Math.round(x)}×`;

export function shortDate(iso: string): string {
  const [y, m, d] = iso.split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('en-US', {
    month: 'short',
    day: 'numeric',
    year: 'numeric',
  });
}

export const MODEL_LABELS: Record<string, string> = {
  league_rate: 'League rate',
  player_rate: 'Player frequency (raw)',
  player_eb: 'Player frequency (shrunk)',
  logit_context: 'Logistic, league context only',
  logit: 'Logistic, all features',
  logit_player: 'Logistic, hierarchical player effect',
  lightgbm: 'LightGBM, all features',
  state_frequency: 'Game-state frequency',
};

export const TARGET_LABELS: Record<string, string> = {
  ejection: 'Ejection (pregame)',
  technical: 'Technical foul (pregame)',
  flagrant: 'Flagrant foul (pregame)',
  ejection_rest_of_game: 'Ejection in rest of game (in-game)',
};

export const EVENT_LABELS: Record<string, string> = {
  tech: 'Technical',
  tech_other: 'Non-unsportsmanlike technical',
  flagrant1: 'Flagrant 1',
  flagrant2: 'Flagrant 2',
  ejection: 'Ejected',
};
