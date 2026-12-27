import { AlertTriangle, FlaskConical, History, Loader2, type LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';
import type { Loadable } from '../api/client';

export function Panel({
  title,
  subtitle,
  action,
  children,
}: {
  title?: string;
  subtitle?: ReactNode;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      aria-label={title}
      className="backdrop-blur-md bg-white/5 rounded-3xl p-5 md:p-6 border border-white/10 shadow-xl min-w-0"
    >
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3 mb-4">
          <div className="min-w-0">
            {title && <h2 className="text-lg font-bold text-white">{title}</h2>}
            {subtitle && <p className="text-sm text-slate-400 mt-0.5 max-w-3xl">{subtitle}</p>}
          </div>
          {action}
        </div>
      )}
      {children}
    </section>
  );
}

export function StatTile({
  label,
  value,
  detail,
}: {
  label: string;
  value: ReactNode;
  detail?: ReactNode;
}) {
  return (
    <div className="bg-white/5 rounded-2xl p-4 border border-white/10">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="text-2xl font-semibold text-white mt-1">{value}</div>
      {detail && <div className="text-xs text-slate-400 mt-1">{detail}</div>}
    </div>
  );
}

const KINDS: Record<string, { icon: LucideIcon; text: string; className: string }> = {
  backtest: {
    icon: History,
    text: 'Backtest: past games, out-of-sample',
    className: 'bg-blue-500/15 text-blue-200 border-blue-400/30',
  },
  scenario: {
    icon: FlaskConical,
    text: 'Hypothetical scenario, not a live forecast',
    className: 'bg-violet-500/15 text-violet-200 border-violet-400/30',
  },
  mock: {
    icon: AlertTriangle,
    text: 'MOCK DATA: invented numbers, no model',
    className: 'bg-amber-500/20 text-amber-200 border-amber-400/50',
  },
};

/** Every view that shows a probability states where it came from. */
export function KindBadge({ kind }: { kind: 'backtest' | 'scenario' | 'mock' }) {
  const { icon: Icon, text, className } = KINDS[kind];
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 text-xs font-medium ${className}`}
    >
      <Icon className="w-3.5 h-3.5 shrink-0" aria-hidden />
      {text}
    </span>
  );
}

export function LoadState<T>({
  state,
  children,
}: {
  state: Loadable<T>;
  children: (data: T) => ReactNode;
}) {
  if (state.error)
    return (
      <div role="alert" className="flex gap-3 rounded-2xl border border-red-400/30 bg-red-500/10 p-4">
        <AlertTriangle className="w-5 h-5 text-red-300 shrink-0" aria-hidden />
        <div className="text-sm text-slate-200">
          {state.error}
          <div className="text-slate-400 mt-1">
            No placeholder numbers are shown in place of missing predictions.
          </div>
        </div>
      </div>
    );
  if (!state.data)
    return (
      <div role="status" className="flex items-center gap-2 text-sm text-slate-400 py-6">
        <Loader2 className="w-4 h-4 animate-spin" aria-hidden /> Loading
      </div>
    );
  return (
    <div className={state.loading ? 'opacity-60 transition-opacity' : undefined}>
      {children(state.data)}
    </div>
  );
}

export function DataTable({
  head,
  rows,
  caption,
  align,
}: {
  head: string[];
  rows: { key: string | number; cells: ReactNode[]; highlight?: boolean }[];
  caption: string;
  /** Column indexes that hold text; everything else is right-aligned. */
  align?: number[];
}) {
  const text = new Set(align ?? [0]);
  return (
    <div className="overflow-x-auto -mx-1 px-1">
      <table className="w-full text-sm text-slate-200 tabular-nums">
        <caption className="sr-only">{caption}</caption>
        <thead>
          <tr className="text-xs text-slate-400 border-b border-white/10">
            {head.map((h, i) => (
              <th
                key={h}
                scope="col"
                className={`py-2 px-2 font-medium whitespace-nowrap ${text.has(i) ? 'text-left' : 'text-right'}`}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr
              key={r.key}
              className={`border-b border-white/5 ${r.highlight ? 'bg-blue-500/10' : ''}`}
            >
              {r.cells.map((c, i) => (
                <td
                  key={i}
                  className={`py-2 px-2 ${text.has(i) ? 'text-left' : 'text-right'} ${
                    // Keep season labels on one line; long names may still wrap.
                    !text.has(i) || (typeof c === 'string' && c.length < 20) ? 'whitespace-nowrap' : ''
                  }`}
                >
                  {c}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export const selectClass =
  'bg-slate-800 border border-white/15 rounded-xl px-3 py-2 text-sm text-white focus-visible:outline-2 focus-visible:outline-blue-400';

export function TooltipCard({ children }: { children: ReactNode }) {
  return (
    <div className="bg-slate-950 border border-white/20 rounded-xl p-3 shadow-2xl text-sm text-slate-300">
      {children}
    </div>
  );
}
