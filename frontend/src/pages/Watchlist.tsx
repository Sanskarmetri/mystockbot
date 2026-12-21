import { useEffect, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import { dayChange, fmtNum } from '../lib/format';
import {
  Button,
  EmptyState,
  ErrorState,
  Field,
  PageHeader,
  Section,
  Select,
  SkeletonRows,
  TableWrap,
  TextInput,
} from '../components/ui';
import { FreshBadge, SignalBadge } from '../components/badges';
import type { MarketStatusItem, SignalResult } from '../api/types';

type SortKey = 'symbol' | 'close' | 'change' | 'freshness';

export function Watchlist() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [query, setQuery] = useState('');
  const [sortKey, setSortKey] = useState<SortKey>('symbol');
  const [sortDir, setSortDir] = useState<1 | -1>(1);
  const [newSymbol, setNewSymbol] = useState('');
  const [newExchange, setNewExchange] = useState('NSE');
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [changes, setChanges] = useState<Record<string, number | null>>({});
  const [signals, setSignals] = useState<Record<string, SignalResult | null>>({});

  const items = status.data?.items ?? [];

  // Local reads only: last two stored closes + rule evaluation per instrument.
  const loadDerived = async (rows: MarketStatusItem[]) => {
    await Promise.all(
      rows.filter((i) => i.has_data).map(async (i) => {
        const key = `${i.symbol}|${i.exchange}`;
        try {
          const b = await ds.bars(i.symbol, i.exchange, 2);
          setChanges((prev) => ({ ...prev, [key]: dayChange(b.bars.map((x) => x.close)) }));
        } catch {
          setChanges((prev) => ({ ...prev, [key]: null }));
        }
        try {
          const s = await ds.evaluate(i.symbol, i.exchange);
          setSignals((prev) => ({ ...prev, [key]: s }));
        } catch {
          setSignals((prev) => ({ ...prev, [key]: null }));
        }
      }),
    );
  };

  useEffect(() => {
    if (items.length > 0) void loadDerived(items);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status.data]);

  const filtered = useMemo(() => {
    const q = query.trim().toUpperCase();
    const rows = items.filter((i) => !q || i.symbol.includes(q));
    const key = (i: MarketStatusItem): string | number => {
      if (sortKey === 'close') return i.close ?? -1;
      if (sortKey === 'change') return changes[`${i.symbol}|${i.exchange}`] ?? -Infinity;
      if (sortKey === 'freshness') return i.stale ? 1 : 0;
      return i.symbol;
    };
    return [...rows].sort((a, b) => {
      const ka = key(a);
      const kb = key(b);
      const cmp =
        typeof ka === 'number' && typeof kb === 'number' ? ka - kb : String(ka).localeCompare(String(kb));
      return cmp * sortDir;
    });
  }, [items, query, sortKey, sortDir, changes]);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormError(null);
    setNotice(null);
    if (!newSymbol.trim()) {
      setFormError('Enter a symbol.');
      return;
    }
    try {
      await ds.addWatch(newSymbol.trim().toUpperCase(), newExchange);
      setNotice(`${newSymbol.trim().toUpperCase()} added to the watchlist.`);
      setNewSymbol('');
      status.retry();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : String(err));
    }
  };

  const remove = async (symbol: string, exchange: string) => {
    setFormError(null);
    setNotice(null);
    try {
      await ds.removeWatch(symbol, exchange);
      setNotice(`${symbol} removed.`);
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

  const sortLabel = (k: SortKey) =>
    k === 'symbol' ? 'Symbol' : k === 'close' ? 'Close' : k === 'change' ? 'Day change' : 'Freshness';

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        eyebrow="Instruments"
        title="Watchlist"
        lede="Symbols tracked by the research engine. Prices and day changes appear only when at least two real closes are stored — nothing is estimated."
      />

      <div className="grid grid-cols-12 gap-6">
        <div className="col-span-12 lg:col-span-8">
          <Section
            title={`Tracked instruments (${filtered.length})`}
            hint="Click a column heading to sort · changes and signals load from stored data"
          >
            <div className="mb-3">
              <TextInput
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search symbols…"
                aria-label="Search symbols"
                className="max-w-xs"
              />
            </div>
            {status.loading && <SkeletonRows rows={5} />}
            {status.error && <ErrorState message={status.error} onRetry={status.retry} />}

            {status.data && items.length === 0 && (
              <EmptyState
                icon="star"
                title="No instruments yet"
                body="Add a symbol with the form to the right. New instruments start with no history — fetch daily bars before charts or signals can be produced."
              />
            )}

            {items.length > 0 && (
              <TableWrap>
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="text-[11px] uppercase tracking-wider text-mist-600">
                      {(['symbol', 'close', 'change', 'freshness'] as SortKey[]).map((k) => (
                        <th key={k} className="px-3 py-2.5 font-medium">
                          <button
                            onClick={() => toggleSort(k)}
                            aria-label={`Sort by ${sortLabel(k)}`}
                            className="transition-colors hover:text-mist-200"
                          >
                            {sortLabel(k)}
                            {sortKey === k ? (sortDir === 1 ? ' ▲' : ' ▼') : ''}
                          </button>
                        </th>
                      ))}
                      <th className="px-3 py-2.5 font-medium">Signal</th>
                      <th className="px-3 py-2.5 text-right font-medium">
                        <span className="sr-only">Actions</span>
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {filtered.map((i) => {
                      const key = `${i.symbol}|${i.exchange}`;
                      const ch = changes[key];
                      const sig = signals[key];
                      return (
                        <tr key={key} className="border-t border-white/[0.05] transition-colors hover:bg-white/[0.02]">
                          <td className="px-3 py-3">
                            <span className="font-medium text-mist-100">{i.symbol}</span>
                            <span className="ml-1.5 text-xs text-mist-600">{i.exchange}</span>
                          </td>
                          <td className="figure px-3 py-3 text-mist-300">
                            {i.close != null ? `₹${fmtNum(i.close)}` : <span className="text-mist-600">—</span>}
                          </td>
                          <td
                            className={`figure px-3 py-3 ${
                              ch === undefined || ch === null
                                ? 'text-mist-600'
                                : ch >= 0
                                  ? 'text-profit-300'
                                  : 'text-loss-300'
                            }`}
                          >
                            {ch === undefined
                              ? '…'
                              : ch === null
                                ? 'n/a'
                                : `${ch >= 0 ? '+' : ''}${ch.toFixed(2)}%`}
                          </td>
                          <td className="px-3 py-3">
                            <FreshBadge
                              freshness={i.freshness}
                              stale={i.stale}
                              hasData={i.has_data}
                              provisional={i.provisional}
                            />
                          </td>
                          <td className="px-3 py-3">
                            {sig ? (
                              <SignalBadge signal={sig.signal} />
                            ) : (
                              <span className="text-xs text-mist-600">{i.has_data ? '…' : '—'}</span>
                            )}
                          </td>
                          <td className="px-3 py-3 text-right">
                            <Button
                              variant="danger"
                              onClick={() => remove(i.symbol, i.exchange)}
                              aria-label={`Remove ${i.symbol}`}
                              className="!px-2.5 !py-1 text-xs"
                            >
                              Remove
                            </Button>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </TableWrap>
            )}
            {items.length > 0 && (
              <p className="mt-3 text-xs text-mist-600">
                Day change requires ≥2 stored closes; signals evaluate the deterministic rules and are hypotheses, not recommendations.
              </p>
            )}
          </Section>
        </div>

        <div className="col-span-12 lg:col-span-4">
          <Section title="Add instrument" hint="Symbols are matched against NSE/BSE notation by the provider">
            <form onSubmit={add} className="flex flex-col gap-4">
              <Field label="Symbol" htmlFor="wl-sym">
                <TextInput
                  id="wl-sym"
                  value={newSymbol}
                  onChange={(e) => setNewSymbol(e.target.value.toUpperCase())}
                  placeholder="RELIANCE"
                  autoComplete="off"
                />
              </Field>
              <Field label="Exchange" htmlFor="wl-exch">
                <Select id="wl-exch" value={newExchange} onChange={(e) => setNewExchange(e.target.value)}>
                  <option>NSE</option>
                  <option>BSE</option>
                </Select>
              </Field>
              <Button variant="primary" type="submit">
                Add to watchlist
              </Button>
            </form>
            {formError && (
              <p className="mt-3 text-sm text-loss-300" role="alert">
                {formError}
              </p>
            )}
            {notice && (
              <p className="mt-3 text-sm text-profit-300" role="status">
                {notice}
              </p>
            )}
          </Section>

          <div className="mt-8">
            <Section title="Next step" hint="History is fetched by the backend, not this UI">
              <p className="text-sm leading-relaxed text-mist-500">
                After adding a symbol, fetch its daily history with the Streamlit dashboard (
                <span className="font-mono text-xs text-mist-300">streamlit run app.py</span>) or the ingestion
                pipeline, then refresh this page to see charts and signals.
              </p>
              <div className="mt-4">
                <Link to="/markets">
                  <Button>Open Markets</Button>
                </Link>
              </div>
            </Section>
          </div>
        </div>
      </div>
    </div>
  );
}
