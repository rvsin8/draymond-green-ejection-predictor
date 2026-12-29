import { act, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import App from '../app/App';
import { mockGames } from '../app/demo/mockGames';
import { niceScale } from '../app/lib/chart';
import { percent, seasonLabel } from '../app/lib/format';
import { backtest, game, meta, player, scenario, timeline } from './fixtures';

type Handler = (url: URL, init?: RequestInit) => unknown;
const ROUTES: [RegExp, Handler][] = [
  [/\/meta$/, () => meta],
  [/\/timeline$/, () => timeline],
  [/\/games$/, () => [game]],
  [/\/players\/\d+$/, () => player],
  [/\/players$/, (url) => (url.searchParams.get('q') === 'nobody' ? [] : [player])],
  [/\/scenario\//, () => scenario],
  [/\/backtest\/\w+\/top$/, () => []],
  [/\/backtest\/\w+$/, () => backtest],
];

const calls: { path: string; body: unknown }[] = [];
let online = true;
let asleep: Promise<void> | null = null;

beforeEach(() => {
  online = true;
  asleep = null;
  calls.length = 0;
  vi.stubGlobal('fetch', async (input: string, init?: RequestInit) => {
    await asleep;
    if (!online) throw new TypeError('Failed to fetch');
    const url = new URL(input, 'http://test');
    calls.push({ path: url.pathname, body: init?.body ? JSON.parse(String(init.body)) : null });
    const route = ROUTES.find(([pattern]) => pattern.test(url.pathname));
    if (!route) return new Response('{"detail":"not found"}', { status: 404 });
    return new Response(JSON.stringify(route[1](url, init)), { status: 200 });
  });
});
afterEach(() => vi.unstubAllGlobals());

const open = (path: string) =>
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );

describe('provenance labelling', () => {
  it('labels player predictions as a backtest and shows data limits', async () => {
    open('/player/203110');
    expect(await screen.findByRole('heading', { name: 'Test Forward' })).toBeInTheDocument();
    expect(screen.getAllByText(/Backtest: past games/).length).toBeGreaterThan(0);
    expect(screen.getByText(/starts in 1996-97/)).toBeInTheDocument();
    expect(screen.getByText(/imply an ejection but no recorded/)).toBeInTheDocument();
    expect(screen.queryByText(/MOCK DATA/)).not.toBeInTheDocument();
  });

  it('labels the prototype as mock, including inside the detail sheet', async () => {
    open('/demo');
    expect(screen.getByText(/MOCK DATA/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /Boston Celtics/ }));
    expect(await screen.findByRole('button', { name: 'Close' })).toBeInTheDocument();
    expect(screen.getAllByText(/MOCK DATA/)).toHaveLength(2);
  });

  it('says plainly when the model is worse or no better than the reference', async () => {
    open('/backtest');
    expect(await screen.findByText('log loss: better')).toBeInTheDocument();
    expect(screen.getByText('PR-AUC: worse')).toBeInTheDocument();
    expect(screen.getAllByText('Brier score: no clear difference')).toHaveLength(2);
    expect(screen.getByText(/14.*% too low/)).toBeInTheDocument();
    expect(screen.getByText(/0\.71 times/)).toHaveTextContent(/repeat test, not fresh proof/);
  });

  it('labels the original frozen film-room figures separately from the API report', async () => {
    open('/backtest');
    expect(await screen.findByRole('heading', { name: 'The evidence film room' })).toBeInTheDocument();
    expect(screen.getByText(/Published aggregate figures from the committed snapshot/)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Open Rare events make poor alarms as a larger image' })).toHaveAttribute('href', '/evidence/filmroom-alerts.svg');
  });

  it('does not display the film-room figures while the API is unavailable', async () => {
    online = false;
    open('/backtest');
    expect((await screen.findAllByRole('alert'))[0]).toHaveTextContent('not reachable');
    expect(screen.queryByRole('heading', { name: 'The evidence film room' })).not.toBeInTheDocument();
  });

  it('labels scenarios as hypothetical', async () => {
    open('/scenario');
    expect(screen.getByText(/Hypothetical scenario, not a live forecast/)).toBeInTheDocument();
    expect(await screen.findByText('2.1%')).toBeInTheDocument();
    expect(screen.getByText(/8.2× the league average/)).toBeInTheDocument();
  });

  it.each(['/player/203110', '/compare', '/scenario', '/backtest', '/data'])(
    'shows an error, never mock numbers, when the API is down: %s',
    async (path) => {
      online = false;
      open(path);
      expect((await screen.findAllByRole('alert'))[0]).toHaveTextContent('not reachable');
      for (const g of mockGames) expect(screen.queryByText(`${g.probability}%`)).toBeNull();
    },
  );
});

describe('interaction', () => {
  it('finds a player with the keyboard', async () => {
    open('/scenario');
    const box = screen.getByRole('combobox', { name: 'Change player' });
    await userEvent.type(box, 'forward');
    expect(await screen.findByRole('option', { name: /Test Forward/ })).toBeInTheDocument();
    await userEvent.keyboard('{Enter}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });

  it('never offers results for text that has since changed', async () => {
    open('/player/203110');
    const box = await screen.findByRole('combobox', { name: 'Search players' });
    await userEvent.click(box);
    await screen.findByRole('option', { name: /Test Forward/ });
    await userEvent.type(box, 'n');
    expect(screen.queryByRole('option', { name: /Test Forward/ })).toBeNull();
    expect(screen.getByText('Searching…')).toBeInTheDocument();
    expect(await screen.findByRole('option', { name: /Test Forward/ })).toBeInTheDocument();
  });

  it('says so when no player matches', async () => {
    open('/player/203110');
    await userEvent.type(screen.getByRole('combobox'), 'nobody');
    expect(await screen.findByText(/No player matches/)).toBeInTheDocument();
  });

  it('sends changed scenario inputs to the API', async () => {
    open('/scenario');
    await userEvent.selectOptions(await screen.findByLabelText('Opponent'), 'BBB');
    await waitFor(() => expect(calls.at(-1)?.body).toMatchObject({ opponent: 'BBB' }));
    await userEvent.click(screen.getByRole('button', { name: 'During the game' }));
    await waitFor(() => expect(calls.at(-1)?.path).toMatch(/in-game$/));
  });

  it('offers a table alternative to the season chart', async () => {
    open('/player/203110');
    const table = await screen.findByRole('table', { name: /Predicted and actual/, hidden: true });
    expect(within(table).getByText('Ejected')).toBeInTheDocument();
  });
});

describe('a sleeping server', () => {
  const message = /Waking up the server/;
  const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));
  let wake = () => {};
  beforeEach(() => {
    vi.useFakeTimers();
    asleep = new Promise((resolve) => (wake = resolve));
  });
  afterEach(() => vi.useRealTimers());

  it('is explained after a few seconds, until the data arrives', async () => {
    open('/player/203110');
    await wait(3_900);
    expect(screen.queryByText(message)).toBeNull();
    await wait(200);
    expect(screen.getByText(message).closest('[role=status]')).not.toBeNull();
    wake();
    await wait(0);
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.getByRole('heading', { name: 'Test Forward' })).toBeInTheDocument();
  });

  it('gives way to the error if the server never comes up', async () => {
    open('/player/203110');
    await wait(5_000);
    online = false;
    wake();
    await wait(0);
    expect(screen.queryByText(message)).toBeNull();
    expect(screen.getAllByText(/not reachable/).length).toBeGreaterThan(0);
  });

  it('is not mentioned on the mock page, which needs no server', async () => {
    open('/demo');
    await wait(5_000);
    expect(screen.queryByText(message)).toBeNull();
    wake();
    await wait(0);
  });
});

describe('formatting', () => {
  it.each([[0, '0%'], [0.00001, '<0.01%'], [0.0026, '0.26%'], [0.031, '3.1%'], [0.41, '41%']])(
    'percent(%s) is %s',
    (p, text) => expect(percent(p)).toBe(text),
  );
  it('labels seasons across the century', () => {
    expect([1996, 1999, 2025].map(seasonLabel)).toEqual(['1996-97', '1999-00', '2025-26']);
  });
  it('covers the data with round ticks', () => {
    for (const max of [0.0031, 0.047, 0.6, 38]) {
      const s = niceScale(max);
      expect(s.max).toBeGreaterThanOrEqual(max);
      expect(s.ticks[0]).toBe(0);
      expect(s.ticks.length).toBeLessThanOrEqual(6);
    }
  });
});
