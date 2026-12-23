import { X, TrendingUp, TrendingDown } from 'lucide-react';
import { motion, AnimatePresence } from 'motion/react';
import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';
import { KindBadge } from './Panel';
import { RiskGauge } from './RiskGauge';
import type { GameForecast } from './ForecastCard';

interface Factor {
  label: string;
  impact: number;
  trend: 'up' | 'down';
  icon: 'radio' | 'alert' | 'calendar' | 'flame' | 'activity';
}

interface DetailSheetProps {
  game: GameForecast | null;
  isOpen: boolean;
  onClose: () => void;
}

export function DetailSheet({ game, isOpen, onClose }: DetailSheetProps) {
  if (!game) return null;

  // Mock data for the trend chart with actual opponents
  const trendData = [
    { opponent: 'BOS', risk: 75, logo: '🍀', location: 'vs' },
    { opponent: 'DEN', risk: 42, logo: '⛰️', location: 'vs' },
    { opponent: 'NOP', risk: 38, logo: '🦅', location: '@' },
    { opponent: 'MEM', risk: 65, logo: '🐻', location: '@' },
    { opponent: 'LAL', risk: 70, logo: '💜', location: 'vs' },
    { opponent: 'LAC', risk: 55, logo: '⛵', location: 'vs' },
    { opponent: 'HOU', risk: 45, logo: '🚀', location: '@' },
    { opponent: 'OKC', risk: 58, logo: '⚡', location: '@' },
    { opponent: 'UTA', risk: 35, logo: '🎵', location: '@' },
    { opponent: 'CHI', risk: game.probability, logo: '🐂', location: 'vs' },
  ];

  // Mock contributing factors
  const factors: Factor[] = [
    { label: 'Recent referee assignments', impact: game.probability > 50 ? 15 : -10, trend: game.probability > 50 ? 'up' : 'down', icon: 'radio' },
    { label: 'Days since last technical', impact: game.probability > 40 ? 12 : -5, trend: game.probability > 40 ? 'up' : 'down', icon: 'alert' },
    { label: 'Playoff implications', impact: game.probability > 55 ? 10 : -8, trend: game.probability > 55 ? 'up' : 'down', icon: 'calendar' },
    { label: 'Historical matchup tension', impact: game.probability > 60 ? 8 : -6, trend: game.probability > 60 ? 'up' : 'down', icon: 'flame' },
    { label: 'Rest days between games', impact: -7, trend: 'down', icon: 'activity' },
  ];

  const changes = [
    'Example referee crew (+15% risk)',
    'Back-to-back game increases fatigue factor',
    'Opponent has 3 All-Stars: higher stakes intensity',
    'Recent 2-game winning streak: confidence boost (-5% risk)',
  ];

  return (
    <AnimatePresence>
      {isOpen && (
        <>
          {/* Backdrop */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="fixed inset-0 bg-black/50 z-40"
          />

          {/* Sheet */}
          <motion.div
            role="dialog"
            aria-modal="true"
            aria-label="Mock game details"
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', damping: 30, stiffness: 300 }}
            className="fixed inset-x-0 bottom-0 z-50 bg-slate-900 rounded-t-3xl shadow-2xl max-h-[90vh] overflow-y-auto border-t border-white/10"
          >
            {/* Header */}
            <div className="sticky top-0 bg-slate-900/95 backdrop-blur-xl border-b border-white/10 px-6 py-4 flex items-center justify-between">
              <div>
                <h2 className="text-lg font-bold text-white">
                  {game.day}, {game.date}
                </h2>
                <p className="text-sm text-gray-400">
                  {game.isHome ? 'vs' : '@'} {game.opponent} • {game.tipoff}
                </p>
              </div>
              <button
                onClick={onClose}
                aria-label="Close"
                className="w-10 h-10 rounded-full bg-white/10 flex items-center justify-center hover:bg-white/20 transition-colors"
              >
                <X className="w-5 h-5 text-white" />
              </button>
            </div>

            {/* Content */}
            <div className="px-6 py-6 space-y-8 bg-slate-900">
              <KindBadge kind="mock" />

              {/* Gauge */}
              <div className="backdrop-blur-xl bg-white/5 rounded-2xl p-6 border border-white/10">
                <RiskGauge probability={game.probability} />
              </div>

              {/* Contributing Factors */}
              <div>
                <h3 className="text-lg font-bold text-white mb-4">
                  Contributing Factors (mock)
                </h3>
                <div className="space-y-3">
                  {factors.map((factor, index) => (
                    <div
                      key={index}
                      className="flex items-center justify-between backdrop-blur-md bg-white/5 rounded-xl p-4 border border-white/10"
                    >
                      <div className="flex items-center gap-3 flex-1">
                        {factor.impact > 0 ? (
                          <TrendingUp className="w-5 h-5 text-red-400" />
                        ) : (
                          <TrendingDown className="w-5 h-5 text-green-400" />
                        )}
                        <span className="text-sm font-medium text-gray-300">
                          {factor.label}
                        </span>
                      </div>
                      <span
                        className={`text-sm font-bold ${
                          factor.impact > 0 ? 'text-red-400' : 'text-green-400'
                        }`}
                      >
                        {factor.impact > 0 ? '+' : ''}
                        {factor.impact}%
                      </span>
                    </div>
                  ))}
                </div>
              </div>

              {/* Trend Chart */}
              <div>
                <h3 className="text-lg font-bold text-white mb-4">
                  Recent Trend (mock)
                </h3>
                <div className="backdrop-blur-xl bg-white/5 rounded-2xl p-4 border border-white/10">
                  <ResponsiveContainer width="100%" height={220}>
                    <LineChart data={trendData} margin={{ bottom: 20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.1)" />
                      <XAxis
                        dataKey="opponent"
                        tick={(props) => {
                          const { x, y, payload } = props;
                          const data = trendData[payload.index];
                          return (
                            <g transform={`translate(${x},${y})`}>
                              <text
                                x={0}
                                y={0}
                                dy={12}
                                textAnchor="middle"
                                fill="rgba(255,255,255,0.7)"
                                fontSize={16}
                              >
                                {data.logo}
                              </text>
                              <text
                                x={0}
                                y={0}
                                dy={28}
                                textAnchor="middle"
                                fill="rgba(255,255,255,0.5)"
                                fontSize={10}
                              >
                                {data.location} {payload.value}
                              </text>
                            </g>
                          );
                        }}
                        height={60}
                        axisLine={{ stroke: 'rgba(255,255,255,0.2)' }}
                      />
                      <YAxis
                        tick={{ fontSize: 12, fill: 'rgba(255,255,255,0.5)' }}
                        axisLine={{ stroke: 'rgba(255,255,255,0.2)' }}
                        domain={[0, 100]}
                        label={{ value: 'Risk %', angle: -90, position: 'insideLeft', style: { fontSize: 12, fill: 'rgba(255,255,255,0.5)' } }}
                      />
                      <Tooltip
                        content={({ active, payload }) => {
                          if (active && payload && payload.length) {
                            const data = payload[0].payload;
                            return (
                              <div className="backdrop-blur-xl bg-black/80 border border-white/20 rounded-lg p-3 shadow-lg">
                                <p className="text-sm font-semibold text-white">
                                  {data.logo} {data.location} {data.opponent}
                                </p>
                                <p className="text-sm text-gray-300">
                                  Ejection Risk: <span className="font-bold text-amber-400">{data.risk}%</span>
                                </p>
                              </div>
                            );
                          }
                          return null;
                        }}
                      />
                      <Line
                        type="monotone"
                        dataKey="risk"
                        stroke="#fbbf24"
                        strokeWidth={3}
                        dot={{ fill: '#fbbf24', r: 5, strokeWidth: 2, stroke: '#fff' }}
                        activeDot={{ r: 7, strokeWidth: 2 }}
                      />
                    </LineChart>
                  </ResponsiveContainer>
                </div>
              </div>

              {/* What Changed */}
              <div>
                <h3 className="text-lg font-bold text-white mb-4">
                  What Changed Since Last Game (mock)
                </h3>
                <div className="space-y-2">
                  {changes.map((change, index) => (
                    <div
                      key={index}
                      className="flex items-start gap-3 backdrop-blur-md bg-blue-500/10 rounded-xl p-3 border border-blue-500/20"
                    >
                      <div className="w-1.5 h-1.5 rounded-full bg-blue-400 mt-2 flex-shrink-0" />
                      <p className="text-sm text-gray-300">{change}</p>
                    </div>
                  ))}
                </div>
              </div>
            </div>
          </motion.div>
        </>
      )}
    </AnimatePresence>
  );
}