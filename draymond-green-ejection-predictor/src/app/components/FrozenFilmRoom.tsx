/** Authored, frozen editorial evidence from the committed 2021–25 reports.
 * These assets are distinct from whichever API version serves the app. */
export function FrozenFilmRoom() {
  const base = import.meta.env.BASE_URL;
  const panels = [
    {
      file: 'filmroom-alerts.svg',
      title: 'Rare events make poor alarms',
      alt: 'Of 140,306 player-games, 388 ejections occurred. A fixed alert threshold flagged 362; only 10 were ejections, with 352 false positives, 2.8% precision and 2.6% recall.',
    },
    {
      file: 'filmroom-margin.svg',
      title: 'The models improved by small margins',
      alt: 'Relative historical log-loss gains were 4.2% pregame ejection, 2.2% technical, 1.7% flagrant, and 5.2% in-game ejection. Ejection-level calibration was selected after test results were seen.',
    },
  ];
  return (
    <section aria-labelledby="frozen-filmroom-title" className="min-w-0 border-y border-orange-300/30 py-5 space-y-4">
      <div>
        <p className="text-xs text-orange-200 font-semibold">Frozen report · 2021–22 to 2025–26</p>
        <h2 id="frozen-filmroom-title" className="text-xl text-white font-bold mt-1">The evidence film room</h2>
        <p className="text-sm text-slate-300 mt-1">Published aggregate figures from the committed snapshot, not a new API response or a live forecast. Open the original vector image for a larger view.</p>
      </div>
      <div className="grid grid-cols-1 gap-6">
        {panels.map((p) => {
          const href = `${base}evidence/${p.file}`;
          return (
            <figure key={p.file} className="min-w-0 overflow-hidden border border-white/10">
              <a href={href} target="_blank" rel="noreferrer" aria-label={`Open ${p.title} as a larger image`} className="block focus-visible:outline-2 focus-visible:outline-orange-300">
                <img src={href} alt={p.alt} className="block w-full h-auto" loading="lazy" decoding="async" />
              </a>
              <figcaption className="text-sm text-slate-300 p-3"><strong className="text-white">{p.title}.</strong> {p.alt}</figcaption>
            </figure>
          );
        })}
      </div>
    </section>
  );
}
