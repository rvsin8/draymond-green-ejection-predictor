import { TrendingUp, TrendingDown, Radio, AlertTriangle, Calendar, Flame, Activity } from 'lucide-react';

interface Factor {
  label: string;
  impact: number;
  icon: 'radio' | 'alert' | 'calendar' | 'flame' | 'activity';
}

interface MockFactorsProps {
  risk: number;
}

/** Prototype factors. The impacts are hard-coded, not estimated. */
export function MockFactors({ risk }: MockFactorsProps) {
  const factors: Factor[] = [
    { label: 'Referee Assignment', impact: risk > 50 ? 15 : -10, icon: 'radio' },
    { label: 'Days Since Last Tech', impact: risk > 40 ? 12 : -8, icon: 'alert' },
    { label: 'Rest Days', impact: -7, icon: 'calendar' },
    { label: 'Matchup Tension', impact: risk > 60 ? 8 : -5, icon: 'flame' },
    { label: 'Recent Trend', impact: risk > 55 ? 10 : -6, icon: 'activity' },
  ];

  const getIcon = (iconType: string) => {
    const iconClass = "w-5 h-5";
    switch (iconType) {
      case 'radio':
        return <Radio className={iconClass} />;
      case 'alert':
        return <AlertTriangle className={iconClass} />;
      case 'calendar':
        return <Calendar className={iconClass} />;
      case 'flame':
        return <Flame className={iconClass} />;
      case 'activity':
        return <Activity className={iconClass} />;
      default:
        return <Activity className={iconClass} />;
    }
  };

  return (
    <div className="backdrop-blur-xl bg-white/5 rounded-[20px] p-6 border border-white/10 shadow-2xl">
      <h3 className="text-xl font-bold text-white mb-6">Contributing factors (mock)</h3>
      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
        {factors.map((factor, index) => (
          <div
            key={index}
            className="backdrop-blur-md bg-white/5 rounded-2xl p-5 border border-white/10 hover:bg-white/10 transition-all group"
          >
            <div className="flex items-center justify-between mb-3">
              <div className={`p-2 rounded-xl ${
                factor.impact > 0 ? 'bg-red-500/20 text-red-400' : 'bg-green-500/20 text-green-400'
              }`}>
                {getIcon(factor.icon)}
              </div>
              {factor.impact > 0 ? (
                <TrendingUp className="w-5 h-5 text-red-400" />
              ) : (
                <TrendingDown className="w-5 h-5 text-green-400" />
              )}
            </div>
            <div className="text-xs text-gray-400 mb-2 font-medium">{factor.label}</div>
            <div
              className={`text-3xl font-bold ${
                factor.impact > 0 ? 'text-red-400' : 'text-green-400'
              }`}
            >
              {factor.impact > 0 ? '+' : ''}
              {factor.impact}%
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}