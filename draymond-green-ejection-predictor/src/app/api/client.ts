import { useEffect, useState, useSyncExternalStore } from 'react';
import type {
  BacktestReport,
  DataQuality,
  GameRisk,
  GameTimeline,
  InGameScenario,
  Meta,
  PlayerDetail,
  PlayerSummary,
  PregameScenario,
  ScenarioResult,
  Target,
  TopGame,
} from './types';

const BASE = `${(import.meta.env.VITE_API_URL ?? '').replace(/\/+$/, '')}/api/v1`;

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

// A free host stops the API when idle and takes about a minute to start it again.
// Answers normally take well under a second, so a longer wait usually means that.
const SLOW_MS = 4_000;
let slowRequests = 0;
const listeners = new Set<() => void>();
const changeSlow = (by: number) => {
  slowRequests += by;
  listeners.forEach((notify) => notify());
};
const subscribe = (notify: () => void) => {
  listeners.add(notify);
  return () => void listeners.delete(notify);
};

/** True while any request has been waiting longer than `SLOW_MS`. */
export const useServerWaking = () => useSyncExternalStore(subscribe, () => slowRequests > 0);

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let slow = false;
  const timer = setTimeout(() => {
    slow = true;
    changeSlow(1);
  }, SLOW_MS);
  try {
    return await send<T>(path, init);
  } finally {
    clearTimeout(timer);
    if (slow) changeSlow(-1);
  }
}

async function send<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(BASE + path, init);
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error;
    throw new ApiError(0, 'The prediction API is not reachable.');
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = typeof body?.detail === 'string' ? body.detail : null;
    // The dev proxy answers 500 with an empty body when the API is down.
    throw new ApiError(
      response.status,
      detail ??
        (response.status >= 500
          ? 'The prediction API is not reachable.'
          : `Request failed (${response.status}).`),
    );
  }
  return response.json() as Promise<T>;
}

const post = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(body),
  signal,
});

export const api = {
  meta: (signal?: AbortSignal) => request<Meta>('/meta', { signal }),
  search: (q: string, signal?: AbortSignal) =>
    request<PlayerSummary[]>(`/players?limit=8&q=${encodeURIComponent(q)}`, { signal }),
  player: (id: number, signal?: AbortSignal) =>
    request<PlayerDetail>(`/players/${id}`, { signal }),
  games: (id: number, season: number, signal?: AbortSignal) =>
    request<GameRisk[]>(`/players/${id}/games?season=${season}`, { signal }),
  timeline: (id: number, gameId: number, signal?: AbortSignal) =>
    request<GameTimeline>(`/players/${id}/games/${gameId}/timeline`, { signal }),
  compare: (ids: number[], signal?: AbortSignal) =>
    request<PlayerDetail[]>(`/compare?${ids.map((i) => `ids=${i}`).join('&')}`, { signal }),
  backtest: (target: Target, signal?: AbortSignal) =>
    request<BacktestReport>(`/backtest/${target}`, { signal }),
  top: (season: number, signal?: AbortSignal) =>
    request<TopGame[]>(`/backtest/ejection/top?season=${season}&limit=10`, { signal }),
  quality: (signal?: AbortSignal) => request<DataQuality>('/data-quality', { signal }),
  pregame: (body: PregameScenario, signal?: AbortSignal) =>
    request<ScenarioResult>('/scenario/pregame', post(body, signal)),
  ingame: (body: InGameScenario, signal?: AbortSignal) =>
    request<ScenarioResult>('/scenario/in-game', post(body, signal)),
};

export interface Loadable<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

/** Runs `load` whenever `key` changes; a null key means "nothing to load". */
export function useApi<T>(
  key: string | null,
  load: (signal: AbortSignal) => Promise<T>,
): Loadable<T> {
  const [state, setState] = useState<Loadable<T> & { key: string | null }>({
    key: null,
    data: null,
    error: null,
    loading: key !== null,
  });
  useEffect(() => {
    if (key === null) return;
    const controller = new AbortController();
    setState((s) => ({ ...s, key, loading: true, error: null }));
    load(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ key, data, error: null, loading: false });
      },
      (error: Error) => {
        if (!controller.signal.aborted)
          setState({ key, data: null, error: error.message, loading: false });
      },
    );
    return () => controller.abort();
    // `load` is recreated each render; `key` captures everything it depends on.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  if (key === null) return { data: null, error: null, loading: false };
  // On the render where `key` changes, the state still belongs to the old key.
  return state.key === key ? state : { ...state, loading: true };
}
