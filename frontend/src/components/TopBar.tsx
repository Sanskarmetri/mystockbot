import { useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { ds, isDemo } from '../api/source';
import { useFetch } from '../lib/hooks';
import { routeFor } from '../lib/nav';
import { Icon } from './icons';

export function refreshAll() {
  window.dispatchEvent(new CustomEvent('msb-refresh'));
}

export function TopBar() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const route = routeFor(pathname);
  const status = useFetch(() => ds.marketStatus(), []);
  const [q, setQ] = useState('');

  const items = status.data?.items ?? [];
  const suggestions = q.trim()
    ? items.filter((i) => i.symbol.includes(q.trim().toUpperCase())).slice(0, 6)
    : [];

  const go = (symbol: string, exchange: string) => {
    try {
      localStorage.setItem('msb-symbol', `${symbol}|${exchange}`);
    } catch {
      /* ignore */
    }
    setQ('');
    navigate('/markets');
    refreshAll();
  };

  return (
    <div className="sticky top-0 z-20 border-b border-mist-500/30 bg-ink-950/90 shadow-[0_2px_14px_rgba(94,114,89,0.08)] backdrop-blur-xl">
      <div className="mx-auto flex max-w-[1400px] items-center gap-3 px-4 py-3 sm:px-6">
        <div className="min-w-0">
          <p className="eyebrow">{route.blurb}</p>
          <h1 className="truncate text-lg font-semibold tracking-tight text-mist-100">
            {route.label}
          </h1>
        </div>

        <form
          className="relative ml-auto hidden w-64 sm:block"
          role="search"
          onSubmit={(e) => {
            e.preventDefault();
            if (suggestions[0]) go(suggestions[0].symbol, suggestions[0].exchange);
          }}
        >
          <span className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-mist-600">
            <Icon.search />
          </span>
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search instruments…"
            aria-label="Search instruments"
            className="w-full rounded-[10px] border border-mist-500/80 bg-ink-900 py-2 pl-9 pr-3 text-sm text-mist-100 placeholder:text-mist-600 focus:border-iris-500"
          />
          {suggestions.length > 0 && (
            <ul className="panel absolute mt-2 w-full overflow-hidden p-1">
              {suggestions.map((i) => (
                <li key={`${i.symbol}|${i.exchange}`}>
                  <button
                    type="button"
                    onClick={() => go(i.symbol, i.exchange)}
                    className="flex w-full items-center justify-between rounded-lg px-3 py-2 text-left text-sm text-mist-100 transition hover:bg-ink-800/70"
                  >
                    <span className="font-medium">{i.symbol}</span>
                    <span className="text-xs text-mist-500">{i.exchange}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </form>

        <span
          className="hidden items-center gap-1.5 rounded-full border border-mist-500/50 px-2.5 py-1 text-xs text-mist-500 md:inline-flex"
          title={isDemo() ? 'Demo fixtures' : `Data provider: ${status.data?.provider ?? '…'}`}
        >
          <span className={`inline-block h-1.5 w-1.5 rounded-full ${isDemo() ? 'bg-lavender-600' : status.data ? 'bg-profit-400' : 'bg-mist-600'}`} aria-hidden />
          {isDemo() ? 'DEMO' : status.data?.provider || '…'}
        </span>

        <button
          onClick={refreshAll}
          aria-label="Refresh all data"
          title="Refresh all data"
          className="rounded-[10px] border border-mist-500/70 p-2 text-mist-500 transition hover:border-mist-500 hover:bg-ink-800/60 hover:text-mist-100 active:scale-95"
        >
          <Icon.refresh />
        </button>
      </div>
    </div>
  );
}
