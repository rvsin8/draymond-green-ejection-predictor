import { useState } from 'react';
import { DetailSheet } from '../components/DetailSheet';
import { ForecastCard, type GameForecast } from '../components/ForecastCard';
import { KindBadge } from '../components/Panel';
import { TrendChart } from '../components/TrendChart';
import { MockFactors } from './MockFactors';
import { mockGames } from './mockGames';

/** The original prototype, kept as a design reference. Nothing here is real. */
export function DemoPage() {
  const [selectedGame, setSelectedGame] = useState<GameForecast | null>(null);
  const [isSheetOpen, setIsSheetOpen] = useState(false);
  const nextGame = mockGames[0];

  const riskColor =
    nextGame.probability < 30
      ? 'text-green-400'
      : nextGame.probability < 60
        ? 'text-amber-400'
        : 'text-red-400';

  return (
    <div className="space-y-6">
      <div role="note" className="rounded-2xl border-2 border-amber-400/50 bg-amber-500/10 p-4">
        <KindBadge kind="mock" />
        <p className="text-sm text-slate-200 mt-2">
          This is the original design prototype for Draymond Green. Every percentage, trend and
          factor below was made up. Real pregame ejection probabilities are almost always below 5%, even
          for the most-ejected players.
        </p>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <div className="backdrop-blur-md bg-white/5 rounded-3xl p-8 border border-white/10 shadow-xl text-center">
          <div className="text-sm text-gray-400 mb-3">Ejection risk (mock)</div>
          <div className={`text-8xl font-bold mb-4 ${riskColor}`}>{nextGame.probability}%</div>
          <div className="text-sm text-gray-300">{nextGame.riskLevel} risk (mock)</div>
        </div>
        <div className="backdrop-blur-md bg-white/5 rounded-3xl p-8 border border-white/10 shadow-xl">
          <div className="text-xs text-gray-400 mb-4">Next game (mock)</div>
          <div className="flex items-center justify-between mb-4">
            <div>
              <div className="text-2xl font-bold text-white mb-1">
                {nextGame.isHome ? 'vs' : '@'} {nextGame.opponent.split('(')[0].trim()}
              </div>
              <div className="text-sm text-gray-400">{nextGame.tipoff}</div>
            </div>
            <div className="text-6xl">{nextGame.opponentLogo}</div>
          </div>
        </div>
      </div>
      <div className="backdrop-blur-md bg-white/5 rounded-3xl p-6 border border-white/10 shadow-xl">
        <h2 className="text-xl font-bold text-white mb-6 px-2">7-game forecast (mock)</h2>
        <div className="overflow-x-auto -mx-2 px-2">
          <div className="flex gap-4 pb-2">
            {mockGames.slice(0, 7).map((game) => (
              <ForecastCard
                key={game.id}
                game={game}
                onClick={() => {
                  setSelectedGame(game);
                  setIsSheetOpen(true);
                }}
              />
            ))}
          </div>
        </div>
      </div>
      <TrendChart currentRisk={nextGame.probability} />
      <MockFactors risk={nextGame.probability} />
      <DetailSheet game={selectedGame} isOpen={isSheetOpen} onClose={() => setIsSheetOpen(false)} />
    </div>
  );
}
