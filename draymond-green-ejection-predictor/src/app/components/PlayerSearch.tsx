import { Search } from 'lucide-react';
import { useEffect, useId, useRef, useState } from 'react';
import { api, useApi } from '../api/client';
import type { PlayerSummary } from '../api/types';
import { seasonLabel } from '../lib/format';

interface PlayerSearchProps {
  onSelect: (player: PlayerSummary) => void;
  label?: string;
}

/** Combobox over all 2,800+ players since 1996-97. */
export function PlayerSearch({ onSelect, label = 'Search players' }: PlayerSearchProps) {
  const [text, setText] = useState('');
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const root = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const timer = setTimeout(() => setQuery(text.trim()), 150);
    return () => clearTimeout(timer);
  }, [text]);

  const results = useApi(open ? `search:${query}` : null, (s) => api.search(query, s));
  // Results for earlier text must not be selectable: a quick Enter or tap would
  // open the wrong player.
  const fresh = text.trim() === query && !results.loading;
  const items = (fresh && results.data) || [];
  const current = Math.min(active, items.length - 1);

  const choose = (player: PlayerSummary) => {
    setText('');
    setOpen(false);
    onSelect(player);
  };

  return (
    <div
      ref={root}
      className="relative w-full max-w-md"
      onBlur={(e) => {
        if (!root.current?.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" aria-hidden />
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && items[current] ? `${listId}-${current}` : undefined}
        placeholder={label}
        value={text}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
        }}
        onKeyDown={(e) => {
          if (e.key === 'ArrowDown') setActive(Math.min(current + 1, items.length - 1));
          else if (e.key === 'ArrowUp') setActive(Math.max(current - 1, 0));
          else if (e.key === 'Enter' && open && items[current]) choose(items[current]);
          else if (e.key === 'Escape') setOpen(false);
          else return;
          e.preventDefault();
        }}
        className="w-full rounded-xl bg-slate-800 border border-white/15 pl-9 pr-3 py-2 text-sm text-white placeholder:text-slate-400 focus-visible:outline-2 focus-visible:outline-blue-400"
      />
      {open && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Players"
          className="absolute z-30 mt-2 w-full rounded-xl bg-slate-900 border border-white/15 shadow-2xl overflow-hidden"
        >
          {results.error && <li className="px-3 py-2 text-sm text-red-300">{results.error}</li>}
          {!fresh && <li className="px-3 py-2 text-sm text-slate-400">Searching…</li>}
          {fresh && results.data && !items.length && (
            <li className="px-3 py-2 text-sm text-slate-400">No player matches “{query}”.</li>
          )}
          {items.map((p, i) => (
            <li
              key={p.player_id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === current}
              // mousedown keeps focus in the input so blur does not close first
              onMouseDown={(e) => {
                e.preventDefault();
                choose(p);
              }}
              onMouseEnter={() => setActive(i)}
              className={`px-3 py-2 cursor-pointer ${i === current ? 'bg-white/10' : ''}`}
            >
              <div className="text-sm text-white">{p.name}</div>
              <div className="text-xs text-slate-400">
                {p.team} · {seasonLabel(p.first_season)} to {seasonLabel(p.last_season)} ·{' '}
                {p.ejections} {p.ejections === 1 ? 'ejection' : 'ejections'}
              </div>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
