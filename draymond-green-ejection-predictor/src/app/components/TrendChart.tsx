import { LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from 'recharts';

interface TrendChartProps {
  currentRisk: number;
}

export function TrendChart({ currentRisk }: TrendChartProps) {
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
    { opponent: 'CHI', risk: currentRisk, logo: '🐂', location: 'vs' },
  ];

  return (
    <div className="backdrop-blur-xl bg-white/5 rounded-[20px] p-6 border border-white/10 shadow-2xl">
      <h3 className="text-xl font-bold text-white mb-6">10-Game Trend (mock)</h3>
      <ResponsiveContainer width="100%" height={240}>
        <LineChart data={trendData} margin={{ bottom: 25, left: 5, right: 5 }}>
          <defs>
            <linearGradient id="lineGradient" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#fbbf24" stopOpacity={0.8} />
              <stop offset="100%" stopColor="#f59e0b" stopOpacity={0.8} />
            </linearGradient>
            <filter id="glow">
              <feGaussianBlur stdDeviation="4" result="coloredBlur" />
              <feMerge>
                <feMergeNode in="coloredBlur" />
                <feMergeNode in="SourceGraphic" />
              </feMerge>
            </filter>
          </defs>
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
                    fontSize={18}
                  >
                    {data.logo}
                  </text>
                  <text
                    x={0}
                    y={0}
                    dy={30}
                    textAnchor="middle"
                    fill="rgba(255,255,255,0.5)"
                    fontSize={10}
                  >
                    {data.location} {payload.value}
                  </text>
                </g>
              );
            }}
            height={65}
            axisLine={{ stroke: 'rgba(255,255,255,0.2)' }}
          />
          <YAxis
            tick={{ fontSize: 12, fill: 'rgba(255,255,255,0.5)' }}
            axisLine={{ stroke: 'rgba(255,255,255,0.2)' }}
            domain={[0, 100]}
            label={{
              value: 'Ejection %',
              angle: -90,
              position: 'insideLeft',
              style: { fontSize: 12, fill: 'rgba(255,255,255,0.5)' },
            }}
          />
          <Tooltip
            content={({ active, payload }) => {
              if (active && payload && payload.length) {
                const data = payload[0].payload;
                return (
                  <div className="backdrop-blur-xl bg-black/80 border border-white/20 rounded-xl p-3 shadow-2xl">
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
            stroke="url(#lineGradient)"
            strokeWidth={4}
            dot={{
              fill: '#fbbf24',
              r: 6,
              strokeWidth: 3,
              stroke: 'rgba(251, 191, 36, 0.3)',
              filter: 'url(#glow)',
            }}
            activeDot={{
              r: 8,
              strokeWidth: 3,
              stroke: 'rgba(251, 191, 36, 0.5)',
            }}
          />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
