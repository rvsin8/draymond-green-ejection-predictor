import { useState } from 'react';
import { ForecastCard, type GameForecast } from './components/ForecastCard';
import { DetailSheet } from './components/DetailSheet';
import { TrendChart } from './components/TrendChart';
import { ContributingFactors } from './components/ContributingFactors';

// Mock data for 7 days of games
const mockGames: GameForecast[] = [
  {
    id: '1',
    day: 'Thursday',
    date: 'Feb 19',
    opponent: 'Boston Celtics (BOS)',
    opponentLogo: '🍀',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 82,
    riskLevel: 'High',
  },
  {
    id: '2',
    day: 'Sunday',
    date: 'Feb 22',
    opponent: 'Denver Nuggets (DEN)',
    opponentLogo: '⛰️',
    isHome: true,
    tipoff: '12:30 PM PT',
    probability: 45,
    riskLevel: 'Medium',
  },
  {
    id: '3',
    day: 'Tuesday',
    date: 'Feb 24',
    opponent: 'New Orleans Pelicans (NOP)',
    opponentLogo: '🦅',
    isHome: false,
    tipoff: '5:00 PM PT • New Orleans, LA',
    probability: 38,
    riskLevel: 'Medium',
  },
  {
    id: '4',
    day: 'Wednesday',
    date: 'Feb 25',
    opponent: 'Memphis Grizzlies (MEM)',
    opponentLogo: '🐻',
    isHome: false,
    tipoff: '4:30 PM PT • Memphis, TN',
    probability: 68,
    riskLevel: 'High',
  },
  {
    id: '5',
    day: 'Saturday',
    date: 'Feb 28',
    opponent: 'Los Angeles Lakers (LAL)',
    opponentLogo: '💜',
    isHome: true,
    tipoff: '5:30 PM PT',
    probability: 75,
    riskLevel: 'High',
  },
  {
    id: '6',
    day: 'Monday',
    date: 'Mar 2',
    opponent: 'LA Clippers (LAC)',
    opponentLogo: '⛵',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 52,
    riskLevel: 'Medium',
  },
  {
    id: '7',
    day: 'Thursday',
    date: 'Mar 5',
    opponent: 'Houston Rockets (HOU)',
    opponentLogo: '🚀',
    isHome: false,
    tipoff: '4:30 PM PT • Houston, TX',
    probability: 41,
    riskLevel: 'Medium',
  },
  {
    id: '8',
    day: 'Saturday',
    date: 'Mar 7',
    opponent: 'Oklahoma City Thunder (OKC)',
    opponentLogo: '⚡',
    isHome: false,
    tipoff: '5:30 PM PT • Oklahoma City, OK',
    probability: 55,
    riskLevel: 'Medium',
  },
  {
    id: '9',
    day: 'Monday',
    date: 'Mar 9',
    opponent: 'Utah Jazz (UTA)',
    opponentLogo: '🎵',
    isHome: false,
    tipoff: '6:00 PM PT • Utah',
    probability: 35,
    riskLevel: 'Low',
  },
  {
    id: '10',
    day: 'Tuesday',
    date: 'Mar 10',
    opponent: 'Chicago Bulls (CHI)',
    opponentLogo: '🐂',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 28,
    riskLevel: 'Low',
  },
  {
    id: '11',
    day: 'Friday',
    date: 'Mar 13',
    opponent: 'Minnesota Timberwolves (MIN)',
    opponentLogo: '🐺',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 42,
    riskLevel: 'Medium',
  },
  {
    id: '12',
    day: 'Sunday',
    date: 'Mar 15',
    opponent: 'New York Knicks (NYK)',
    opponentLogo: '🗽',
    isHome: false,
    tipoff: '5:00 PM PT • New York, NY',
    probability: 61,
    riskLevel: 'High',
  },
  {
    id: '13',
    day: 'Monday',
    date: 'Mar 16',
    opponent: 'Washington Wizards (WAS)',
    opponentLogo: '🧙',
    isHome: false,
    tipoff: '4:00 PM PT • Washington, DC',
    probability: 25,
    riskLevel: 'Low',
  },
  {
    id: '14',
    day: 'Wednesday',
    date: 'Mar 18',
    opponent: 'Boston Celtics (BOS)',
    opponentLogo: '🍀',
    isHome: false,
    tipoff: '4:00 PM PT • Boston, MA',
    probability: 78,
    riskLevel: 'High',
  },
  {
    id: '15',
    day: 'Friday',
    date: 'Mar 20',
    opponent: 'Detroit Pistons (DET)',
    opponentLogo: '🔧',
    isHome: false,
    tipoff: '4:30 PM PT • Detroit, MI',
    probability: 32,
    riskLevel: 'Low',
  },
  {
    id: '16',
    day: 'Saturday',
    date: 'Mar 21',
    opponent: 'Atlanta Hawks (ATL)',
    opponentLogo: '🦅',
    isHome: false,
    tipoff: '5:00 PM PT • Atlanta, GA',
    probability: 44,
    riskLevel: 'Medium',
  },
  {
    id: '17',
    day: 'Monday',
    date: 'Mar 23',
    opponent: 'Dallas Mavericks (DAL)',
    opponentLogo: '🐴',
    isHome: false,
    tipoff: '6:30 PM PT • Dallas, TX',
    probability: 58,
    riskLevel: 'Medium',
  },
  {
    id: '18',
    day: 'Wednesday',
    date: 'Mar 25',
    opponent: 'Brooklyn Nets (BKN)',
    opponentLogo: '🌉',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 39,
    riskLevel: 'Medium',
  },
  {
    id: '19',
    day: 'Friday',
    date: 'Mar 27',
    opponent: 'Washington Wizards (WAS)',
    opponentLogo: '🧙',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 30,
    riskLevel: 'Low',
  },
  {
    id: '20',
    day: 'Sunday',
    date: 'Mar 29',
    opponent: 'Denver Nuggets (DEN)',
    opponentLogo: '⛰️',
    isHome: false,
    tipoff: '7:00 PM PT • Denver, CO',
    probability: 52,
    riskLevel: 'Medium',
  },
  {
    id: '21',
    day: 'Wednesday',
    date: 'Apr 1',
    opponent: 'San Antonio Spurs (SAS)',
    opponentLogo: '⚫',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 35,
    riskLevel: 'Low',
  },
  {
    id: '22',
    day: 'Thursday',
    date: 'Apr 2',
    opponent: 'Cleveland Cavaliers (CLE)',
    opponentLogo: '🍷',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 48,
    riskLevel: 'Medium',
  },
  {
    id: '23',
    day: 'Sunday',
    date: 'Apr 5',
    opponent: 'Houston Rockets (HOU)',
    opponentLogo: '🚀',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 43,
    riskLevel: 'Medium',
  },
  {
    id: '24',
    day: 'Tuesday',
    date: 'Apr 7',
    opponent: 'Sacramento Kings (SAC)',
    opponentLogo: '👑',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 56,
    riskLevel: 'Medium',
  },
  {
    id: '25',
    day: 'Thursday',
    date: 'Apr 9',
    opponent: 'Los Angeles Lakers (LAL)',
    opponentLogo: '💜',
    isHome: true,
    tipoff: '7:00 PM PT',
    probability: 72,
    riskLevel: 'High',
  },
  {
    id: '26',
    day: 'Friday',
    date: 'Apr 10',
    opponent: 'Sacramento Kings (SAC)',
    opponentLogo: '👑',
    isHome: false,
    tipoff: '7:00 PM PT • Sacramento, CA',
    probability: 50,
    riskLevel: 'Medium',
  },
  {
    id: '27',
    day: 'Sunday',
    date: 'Apr 12',
    opponent: 'LA Clippers (LAC)',
    opponentLogo: '⛵',
    isHome: false,
    tipoff: '5:30 PM PT • Inglewood, CA',
    probability: 60,
    riskLevel: 'High',
  },
];

function App() {
  const [selectedGame, setSelectedGame] = useState<GameForecast | null>(null);
  const [isSheetOpen, setIsSheetOpen] = useState(false);

  const handleCardClick = (game: GameForecast) => {
    setSelectedGame(game);
    setIsSheetOpen(true);
  };

  const handleCloseSheet = () => {
    setIsSheetOpen(false);
  };

  const nextGame = mockGames[0];

  const getRiskColor = () => {
    if (nextGame.probability < 30) return 'text-green-400';
    if (nextGame.probability < 60) return 'text-amber-400';
    return 'text-red-400';
  };

  const getRiskBadgeStyles = () => {
    switch (nextGame.riskLevel) {
      case 'Low':
        return 'bg-green-500/20 text-green-400 border-green-500/30';
      case 'Medium':
        return 'bg-amber-500/20 text-amber-400 border-amber-500/30';
      case 'High':
        return 'bg-red-500/20 text-red-400 border-red-500/30';
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 relative overflow-hidden">
      {/* Background Layer - NBA Court Theme */}
      <div className="fixed inset-0 z-0">
        {/* Hardwood texture base */}
        <div className="absolute inset-0 bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 opacity-90" />
        
        {/* Court lines */}
        <div className="absolute inset-0 opacity-5">
          <svg className="w-full h-full" xmlns="http://www.w3.org/2000/svg">
            {/* Half court line */}
            <line x1="50%" y1="0" x2="50%" y2="100%" stroke="white" strokeWidth="3" />
            {/* Center circle */}
            <circle cx="50%" cy="50%" r="120" fill="none" stroke="white" strokeWidth="3" />
            {/* Three-point arc left */}
            <path d="M 20% 20% Q 10% 50% 20% 80%" fill="none" stroke="white" strokeWidth="2" />
            {/* Three-point arc right */}
            <path d="M 80% 20% Q 90% 50% 80% 80%" fill="none" stroke="white" strokeWidth="2" />
          </svg>
        </div>

        {/* Spotlight glow */}
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[800px] h-[800px] bg-blue-600/10 rounded-full blur-[150px]" />
        <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-[600px] h-[600px] bg-amber-500/10 rounded-full blur-[120px]" />

        {/* Floating decorative elements */}
        <div className="absolute top-10 left-10 text-white/5 text-9xl">🏀</div>
        <div className="absolute top-20 right-20 text-white/5 text-7xl rotate-12">📊</div>
        <div className="absolute bottom-20 left-20 text-white/5 text-6xl">⏱️</div>
        <div className="absolute bottom-10 right-10 text-white/5 text-8xl">🏆</div>
        <div className="absolute top-1/3 left-5 text-white/5 text-5xl rotate-45">🔥</div>
        <div className="absolute top-2/3 right-5 text-white/5 text-5xl -rotate-12">⚠️</div>
      </div>

      {/* Main Centered Dashboard */}
      <div className="relative z-10 min-h-screen flex items-center justify-center p-4 md:p-8">
        <div className="w-full max-w-6xl">
          {/* Centered Glass Card */}
          <div className="backdrop-blur-2xl bg-white/5 rounded-[32px] border border-white/10 shadow-2xl overflow-hidden">
            {/* Header Section */}
            <div className="bg-gradient-to-r from-blue-600/20 via-slate-800/40 to-amber-600/20 border-b border-white/10 px-8 py-6">
              <div className="flex items-center gap-4">
                <div className="relative">
                  <img
                    src="https://images.unsplash.com/photo-1651004929383-1452af064874?crop=entropy&cs=tinysrgb&fit=max&fm=jpg&ixid=M3w3Nzg4Nzd8MHwxfHNlYXJjaHwxfHxnb2xkZW4lMjBzdGF0ZSUyMHdhcnJpb3JzJTIwbG9nbyUyMGJsdWUlMjB5ZWxsb3d8ZW58MXx8fHwxNzcxNDQ2NTI2fDA&ixlib=rb-4.1.0&q=80&w=1080&utm_source=figma&utm_medium=referral"
                    alt="Warriors Logo"
                    className="w-16 h-16 rounded-full object-cover border-4 border-white/20 shadow-2xl bg-white p-2"
                  />
                  <div className="absolute -bottom-1 -right-1 w-5 h-5 bg-blue-500 rounded-full border-2 border-slate-900" />
                </div>
                <div>
                  <h1 className="text-3xl font-bold text-white">Draymond Green</h1>
                  <p className="text-gray-400">Golden State Warriors • #23 • Forward</p>
                </div>
              </div>
            </div>

            {/* Main Content Grid */}
            <div className="p-8 space-y-8">
              {/* Top Section - Hero Risk + Next Game */}
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
                {/* Current Risk Card */}
                <div className="backdrop-blur-md bg-white/5 rounded-3xl p-8 border border-white/10 shadow-xl">
                  <div className="text-center">
                    <div className="text-sm text-gray-400 mb-3">Current Ejection Risk</div>
                    <div className={`text-8xl font-bold mb-4 ${getRiskColor()}`}>
                      {nextGame.probability}%
                    </div>
                    <div
                      className={`inline-block px-8 py-3 rounded-full text-base font-bold border-2 ${getRiskBadgeStyles()}`}
                    >
                      {nextGame.riskLevel} Risk
                    </div>
                  </div>
                </div>

                {/* Next Game Card */}
                <div className="backdrop-blur-md bg-white/5 rounded-3xl p-8 border border-white/10 shadow-xl">
                  <div className="text-xs text-gray-400 mb-4">Next Game</div>
                  <div className="flex items-center justify-between mb-4">
                    <div>
                      <div className="text-2xl font-bold text-white mb-1">
                        vs {nextGame.opponent.split('(')[0].trim()}
                      </div>
                      <div className="text-sm text-gray-400">{nextGame.tipoff}</div>
                    </div>
                    <div className="text-6xl">{nextGame.opponentLogo}</div>
                  </div>
                  <div className="flex items-center gap-2 text-xs text-gray-500">
                    <span className="bg-white/5 px-3 py-1.5 rounded-full">
                      {nextGame.day}, {nextGame.date}
                    </span>
                    <span className="bg-white/5 px-3 py-1.5 rounded-full">
                      {nextGame.isHome ? '🏠 Home' : '✈️ Away'}
                    </span>
                  </div>
                </div>
              </div>

              {/* 7-Day Forecast */}
              <div className="backdrop-blur-md bg-white/5 rounded-3xl p-6 border border-white/10 shadow-xl">
                <h2 className="text-xl font-bold text-white mb-6 px-2">7-Day Forecast</h2>
                <div className="overflow-x-auto -mx-2 px-2">
                  <div className="flex gap-4 pb-2">
                    {mockGames.slice(0, 7).map((game) => (
                      <ForecastCard
                        key={game.id}
                        game={game}
                        onClick={() => handleCardClick(game)}
                      />
                    ))}
                  </div>
                </div>
              </div>

              {/* Trend Chart */}
              <TrendChart currentRisk={nextGame.probability} />

              {/* Contributing Factors */}
              <ContributingFactors risk={nextGame.probability} />
            </div>
          </div>
        </div>
      </div>

      {/* Detail Sheet */}
      <DetailSheet
        game={selectedGame}
        isOpen={isSheetOpen}
        onClose={handleCloseSheet}
      />
    </div>
  );
}

export default App;