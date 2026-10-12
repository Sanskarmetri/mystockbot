import { useMemo, useState } from 'react';
import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import { dayChange, fmtNum } from '../lib/format';
import { Card, EmptyState, ErrorState, Spinner } from '../components/ui';
import { FreshBadge } from '../components/badges';
import type { MarketStatusItem } from '../api/types';

type SortKey = 'symbol' | 'close' | 'change';

export function Watchlist() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [query, setQuery] = useState('');
  const [sortKey, setSortKey] = useState<SortKey>('symbol');
  const [sortDir, setSortDir] = useState<1 | -1>(1);
  const [newSymbol, setNewSymbol] = useState('');
  const [newExchange, setNewExchange] = useState('NSE');
  const [formError, setFormError] = useState<string | null>(null);
  const [changes, setChanges] = useState<Record<string, number | null>>({});

  const items = status.data?.items ?? [];
  const filtered = useMemo(() => {
    const q = query.trim().toUpperCase();
    const rows = items.filter((i) => !q || i.symbol.includes(q));
    const key = (i: MarketStatusItem): string | number => {
      if (sortKey === 'close') return i.close ?? -1;
      if (sortKey === 'change') return changes[`${i.symbol}|${i.exchange}`] ?? -Infinity;
      return i.symbol;
    };
    return [...rows].sort((a, b) => {
      const ka = key(a);
      const kb = key(b);
      const cmp = typeof ka === 'number' && typeof kb === 'number' ? ka - kb : String(ka).localeCompare(String(kb));
      return cmp * sortDir;
    });
  }, [items, query, sortKey, sortDir, changes]);

  const loadChanges = async () => {
    const entries = await Promise.all(
      items.filter((i) => i.has_data).map(async (i) => {
        try {
          const b = await ds.bars(i.symbol, i.exchange, 2);
          const closes = b.bars.map((x) => x.close);
          return [`${i.symbol}|${i.exchange}`, dayChange(closes)] as const;
        } catch {
          return [`${i.symbol}|${i.exchange}`, null] as const;
        }
      }),
    );
    setChanges(Object.fromEntries(entries));
  };

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    if (!newSymbol.trim()) {
      setFormError('Enter a symbol.');
      return;
    }
    try {
      await ds.addWatch(newSymbol.trim().toUpperCase(), newExchange);
      setNewSymbol('');
      status.retry();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    }
  };

  const remove = async (symbol: string, exchange: string) => {
    try {
      await ds.removeWatch(symbol, exchange);
      status.retry();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    }
  };

  const toggleSort = (k: SortKey) => {
    if (k === sortKey) setSortDir((d) => (d === 1 ? -1 : 1));
    else {
      setSortKey(k);
      setSortDir(1);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Watchlist</h1>

      <Card title="Add instrument">
        <form onSubmit={add} className="flex flex-wrap items-end gap-2">
          <div>
            <label htmlFor="wl-sym" className="text-xs text-slate-400">Symbol</label>
            <input
              id="wl-sym"
              value={newSymbol}
              onChange={(e) => setNewSymbol(e.target.value.toUpperCase())}
              placeholder="RELIANCE"
              className="block rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            />
          </div>
          <div>
            <label htmlFor="wl-exch" className="text-xs text-slate-400">Exchange</label>
            <select
              id="wl-exch"
              value={newExchange}
              onChange={(e) => setNewExchange(e.target.value)}
              className="block rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            >
              <option>NSE</option>
              <option>BSE</option>
            </select>
          </div>
          <button type="submit" className="rounded-lg border border-violet-400/40 bg-violet-500/10 px-4 py-2 text-sm text-violet-200 transition hover:bg-violet-500/20">
            Add
          </button>
        </form>
        {formError && <p className="mt-2 text-sm text-rose-300" role="alert">{formError}</p>}
      </Card>

      {status.loading && <Spinner />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}

      {status.data && items.length === 0 && (
        <EmptyState title="Watchlist is empty" hint="Add your first instrument above." />
      )}

      {items.length > 0 && (
        <Card title={`Instruments (${filtered.length})`}>
          <div className="mb-3 flex flex-wrap gap-2">
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search symbols…"
              aria-label="Search symbols"
              className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            />
            <button onClick={loadChanges} className="rounded-lg border border-slate-600 px-3 py-2 text-sm text-slate-200 transition hover:bg-slate-500/10">
              Load day changes
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-xs uppercase tracking-wider text-slate-400">
                  {(['symbol', 'close', 'change'] as SortKey[]).map((k) => (
                    <th key={k} className="px-2 py-2">
                      <button onClick={() => toggleSort(k)} className="transition hover:text-white" aria-label={`Sort by ${k}`}>
                        {k === 'symbol' ? 'Symbol' : k === 'close' ? 'Close' : 'Day change'}
                        {sortKey === k ? (sortDir === 1 ? ' ▲' : ' ▼') : ''}
                      </button>
                    </th>
                  ))}
                  <th className="px-2 py-2">Freshness</th>
                  <th className="px-2 py-2"><span className="sr-only">Actions</span></th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((i) => {
                  const ch = changes[`${i.symbol}|${i.exchange}`];
                  return (
                    <tr key={`${i.symbol}|${i.exchange}`} className="border-t border-slate-700/50">
                      <td className="px-2 py-2 font-semibold text-slate-100">
                        {i.symbol} <span className="text-xs font-normal text-slate-400">({i.exchange})</span>
                      </td>
                      <td className="px-2 py-2">{i.close !== null ? `₹${fmtNum(i.close)}` : <span className="text-slate-500">—</span>}</td>
                      <td className={`px-2 py-2 ${ch === undefined || ch === null ? 'text-slate-500' : ch >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>
                        {ch === undefined ? '—' : ch === null ? 'n/a (need 2 closes)' : `${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%`}
                      </td>
                      <td className="px-2 py-2">
                        <FreshBadge freshness={i.freshness} stale={i.stale} hasData={i.has_data} />
                      </td>
                      <td className="px-2 py-2 text-right">
                        <button
                          onClick={() => remove(i.symbol, i.exchange)}
                          className="rounded-lg border border-rose-400/30 px-2 py-1 text-xs text-rose-300 transition hover:bg-rose-500/10"
                          aria-label={`Remove ${i.symbol}`}
                        >
                          Remove
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <p className="mt-2 text-xs text-slate-500">Day change appears only after “Load day changes” finds ≥2 stored closes per symbol.</p>
        </Card>
      )}
    </div>
  );
}
