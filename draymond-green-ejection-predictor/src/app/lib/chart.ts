/** Categorical slots validated (all pairs, CVD-safe) on the slate-900 surface. */
export const SERIES = ['#338ced', '#e76624', '#00a888'] as const;
export const CRITICAL = '#dc3c3d';
export const SURFACE = '#0f172a';
export const GRID = 'rgba(255,255,255,0.08)';
export const INK = '#e2e8f0';
export const INK_MUTED = '#94a3b8';

export const axisTick = { fontSize: 12, fill: INK_MUTED };
export const axisLine = { stroke: 'rgba(255,255,255,0.2)' };

/** Round axis maximum and evenly spaced ticks, so labels stay clean numbers. */
export function niceScale(max: number, count = 4): { max: number; ticks: number[] } {
  const raw = Math.max(max, 1e-6) / count;
  const magnitude = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * magnitude).find((s) => s >= raw * 0.999)!;
  const n = Math.ceil(max / step - 1e-9) || 1;
  return { max: n * step, ticks: Array.from({ length: n + 1 }, (_, i) => i * step) };
}
