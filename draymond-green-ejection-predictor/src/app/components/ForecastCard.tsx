import { Sun, Cloud, CloudRain } from 'lucide-react';

export interface GameForecast {
  id: string;
  day: string;
  date: string;
  opponent: string;
  opponentLogo: string;
  isHome: boolean;
  tipoff: string;
  probability: number;
  riskLevel: 'Low' | 'Medium' | 'High';
}

interface ForecastCardProps {
  game: GameForecast;
  onClick: () => void;
}

export function ForecastCard({ game, onClick }: ForecastCardProps) {
  const getWeatherIcon = () => {
    if (game.probability < 30) {
      return <Sun className="w-10 h-10 text-green-400" />;
    } else if (game.probability < 60) {
      return <Cloud className="w-10 h-10 text-amber-400" />;
    } else {
      return <CloudRain className="w-10 h-10 text-red-400" />;
    }
  };

  const getRiskStyles = () => {
    switch (game.riskLevel) {
      case 'Low':
        return 'bg-green-500/20 text-green-400 border-green-500/30';
      case 'Medium':
        return 'bg-amber-500/20 text-amber-400 border-amber-500/30';
      case 'High':
        return 'bg-red-500/20 text-red-400 border-red-500/30';
    }
  };

  const getProbabilityColor = () => {
    if (game.probability < 30) return 'text-green-400';
    if (game.probability < 60) return 'text-amber-400';
    return 'text-red-400';
  };

  return (
    <button
      onClick={onClick}
      className="flex-shrink-0 w-[200px] backdrop-blur-xl bg-white/5 rounded-[20px] p-5 border border-white/10 shadow-2xl transition-all hover:bg-white/10 hover:scale-105 active:scale-95"
    >
      <div className="flex flex-col items-center text-center space-y-3">
        <div className="text-sm font-semibold text-gray-300">{game.day}</div>
        <div className="text-xs text-gray-400">{game.date}</div>

        <div className="text-3xl my-2">{game.opponentLogo}</div>

        <div className="text-xs text-gray-400 font-medium">
          {game.opponent.split('(')[0].trim()}
        </div>

        <div className="text-xs text-gray-500">
          {game.isHome ? '🏠 Home' : '✈️ Away'}
        </div>

        <div className="text-xs text-gray-500">
          {game.tipoff.split('•')[0].trim()}
        </div>

        {getWeatherIcon()}

        <div className={`text-4xl font-bold ${getProbabilityColor()}`}>
          {game.probability}%
        </div>

        <div
          className={`inline-block px-3 py-1.5 rounded-full text-xs font-semibold border ${getRiskStyles()}`}
        >
          {game.riskLevel} (mock)
        </div>
      </div>
    </button>
  );
}