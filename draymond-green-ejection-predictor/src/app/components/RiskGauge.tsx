import { motion } from 'motion/react';

interface RiskGaugeProps {
  probability: number;
}

export function RiskGauge({ probability }: RiskGaugeProps) {
  // Convert probability to angle (0-180 degrees for a half circle gauge)
  const angle = (probability / 100) * 180 - 90;

  const getGaugeColor = () => {
    if (probability < 30) return '#22c55e'; // green
    if (probability < 60) return '#eab308'; // yellow
    return '#ef4444'; // red
  };

  return (
    <div className="relative w-full max-w-[280px] mx-auto">
      {/* Gauge background */}
      <svg viewBox="0 0 200 120" className="w-full">
        {/* Background arc */}
        <path
          d="M 20 100 A 80 80 0 0 1 180 100"
          fill="none"
          stroke="#334155"
          strokeWidth="20"
          strokeLinecap="round"
        />
        {/* Active arc */}
        <motion.path
          d="M 20 100 A 80 80 0 0 1 180 100"
          fill="none"
          stroke={getGaugeColor()}
          strokeWidth="20"
          strokeLinecap="round"
          strokeDasharray="251.2"
          initial={{ strokeDashoffset: 251.2 }}
          animate={{ strokeDashoffset: 251.2 - (probability / 100) * 251.2 }}
          transition={{ duration: 1, ease: 'easeOut' }}
        />
        {/* Needle */}
        <motion.line
          x1="100"
          y1="100"
          x2="100"
          y2="30"
          stroke="#e2e8f0"
          strokeWidth="3"
          strokeLinecap="round"
          initial={{ rotate: -90 }}
          animate={{ rotate: angle }}
          transition={{ duration: 1, ease: 'easeOut' }}
          style={{ transformOrigin: '100px 100px' }}
        />
        {/* Center dot */}
        <circle cx="100" cy="100" r="6" fill="#e2e8f0" />
      </svg>
      
      {/* Percentage text */}
      <div className="text-center -mt-6">
        <div className="text-4xl font-bold text-white">{probability}%</div>
        <div className="text-sm text-gray-400">Ejection Risk (mock)</div>
      </div>
    </div>
  );
}
