import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router';
import { api, useApi, useServerWaking } from './api/client';
import { DemoPage } from './demo/DemoPage';
import { shortDate } from './lib/format';
import { MetaContext } from './lib/meta';
import { BacktestPage } from './pages/BacktestPage';
import { ComparePage } from './pages/ComparePage';
import { DataPage } from './pages/DataPage';
import { PlayerPage } from './pages/PlayerPage';
import { ScenarioPage } from './pages/ScenarioPage';

const DRAYMOND = '/player/203110';
const NAV = [
  { to: DRAYMOND, match: '/player', label: 'Players' },
  { to: '/compare', label: 'Compare' },
  { to: '/scenario', label: 'Scenarios' },
  { to: '/backtest', label: 'Backtest' },
  { to: '/data', label: 'Data quality' },
  { to: '/demo', label: 'Prototype (mock)' },
];

function App() {
  const meta = useApi('meta', (s) => api.meta(s));
  return (
    <MetaContext.Provider value={meta.data}>
      <div className="min-h-screen bg-slate-950 relative overflow-x-hidden">
        <CourtBackground />
        <div className="relative z-10 max-w-6xl mx-auto px-4 py-6 md:py-8">
          <header className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 mb-6">
            <Link to={DRAYMOND} className="flex items-center gap-3">
              <span className="text-3xl" aria-hidden>
                🏀
              </span>
              <span>
                <span className="block text-xl font-bold text-white leading-tight">
                  NBA Ejection Lab
                </span>
                <span className="block text-xs text-slate-400">
                  {meta.data
                    ? `Past games through ${shortDate(meta.data.data.last_date)}. No live forecasts.`
                    : 'Past games only. No live forecasts.'}
                </span>
              </span>
            </Link>
            <nav aria-label="Main" className="flex flex-wrap gap-1">
              {NAV.map(({ to, match, label }) => (
                <NavLink
                  key={to}
                  to={to}
                  className={({ isActive }) => {
                    const on = isActive || (match && window.location.hash.startsWith(`#${match}`));
                    return `px-3 py-2 rounded-xl text-sm transition-colors ${
                      on ? 'bg-white/15 text-white' : 'text-slate-300 hover:bg-white/10'
                    }`;
                  }}
                >
                  {label}
                </NavLink>
              ))}
            </nav>
          </header>
          <main>
            <Routes>
              <Route path="/player/:playerId" element={<PlayerPage />} />
              <Route path="/compare" element={<ComparePage />} />
              <Route path="/scenario" element={<ScenarioPage />} />
              <Route path="/backtest" element={<BacktestPage />} />
              <Route path="/data" element={<DataPage />} />
              <Route path="/demo" element={<DemoPage />} />
              <Route path="*" element={<Navigate to={DRAYMOND} replace />} />
            </Routes>
          </main>
          {meta.data && (
            <footer className="mt-8 text-xs text-slate-400 max-w-3xl">
              {meta.data.disclaimer}
            </footer>
          )}
        </div>
        <WakingNotice />
      </div>
    </MetaContext.Provider>
  );
}

function WakingNotice() {
  const waking = useServerWaking();
  const mock = useLocation().pathname === '/demo'; // needs no server
  return (
    <div
      role="status"
      className="fixed inset-x-4 bottom-4 z-50 flex justify-center pointer-events-none"
    >
      {waking && !mock && (
        <p className="rounded-xl border border-amber-400/40 bg-slate-900 px-4 py-3 text-sm text-amber-100 shadow-lg">
          Waking up the server, this can take a minute.
        </p>
      )}
    </div>
  );
}

function CourtBackground() {
  return (
    <div className="fixed inset-0 z-0" aria-hidden>
      {/* Hardwood texture base */}
      <div className="absolute inset-0 bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 opacity-90" />
      {/* Court lines. Percentages are invalid inside a path, so the arcs use a
          stretched viewBox. */}
      <svg className="absolute inset-0 w-full h-full opacity-5" xmlns="http://www.w3.org/2000/svg">
        <line x1="50%" y1="0" x2="50%" y2="100%" stroke="white" strokeWidth="3" />
        <circle cx="50%" cy="50%" r="120" fill="none" stroke="white" strokeWidth="3" />
        <svg viewBox="0 0 100 100" preserveAspectRatio="none" width="100%" height="100%">
          <g fill="none" stroke="white" strokeWidth="2">
            <path d="M 0 15 Q 35 50 0 85" vectorEffect="non-scaling-stroke" />
            <path d="M 100 15 Q 65 50 100 85" vectorEffect="non-scaling-stroke" />
          </g>
        </svg>
      </svg>
      {/* Spotlight glow */}
      <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-blue-600/10 rounded-full blur-[150px]" />
      <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[600px] bg-amber-500/10 rounded-full blur-[120px]" />
    </div>
  );
}

export default App;
