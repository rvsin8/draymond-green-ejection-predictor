import { TrendingDown, TrendingUp } from 'lucide-react';
import { times } from '../lib/format';

interface ContributingFactorsProps {
  title: string;
  subtitle: string;
  factors: { label: string; multiplier: number }[];
}

/** Model attributions as odds multipliers: above 1 raises risk, below 1 lowers it. */
export function ContributingFactors({ title, subtitle, factors }: ContributingFactorsProps) {
  return (
    <section
      aria-label={title}
      className="backdrop-blur-xl bg-white/5 rounded-3xl p-5 md:p-6 border border-white/10 shadow-2xl"
    >
      <h2 className="text-lg font-bold text-white">{title}</h2>
      <p className="text-sm text-slate-400 mt-0.5 mb-4">{subtitle}</p>
      <ul className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        {factors.map(({ label, multiplier }) => {
          // Below 0.05 in either direction the displayed value rounds to 1.0x.
          const flat = Math.abs(multiplier - 1) < 0.05;
          const up = multiplier > 1;
          const Icon = up ? TrendingUp : TrendingDown;
          return (
            <li key={label} className="bg-white/5 rounded-2xl p-4 border border-white/10">
              <div className="flex items-start justify-between gap-2">
                <span className="text-xs text-slate-300">{label}</span>
                {!flat && (
                  <Icon
                    className={`w-4 h-4 shrink-0 ${up ? 'text-red-400' : 'text-green-400'}`}
                    aria-label={up ? 'raises risk' : 'lowers risk'}
                  />
                )}
              </div>
              <div className="text-xl font-semibold text-white mt-2">
                {multiplier < 0.95 ? `${multiplier.toFixed(2)}×` : times(multiplier)}
              </div>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
