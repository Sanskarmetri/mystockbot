import { useState } from 'react';
import { ds } from '../api/source';
import { useFetch, usePersistentState } from '../lib/hooks';
import { Card, EmptyState, EodNotice, ErrorState, Spinner } from '../components/ui';
import { FreshBadge } from '../components/badges';
import { MacdChart, PriceChart, RsiChart, VolumeChart } from '../components/charts';

const RANGES = [
  { label: '1M', limit: 30 },
  { label: '3M', limit: 90 },
  { label: '6M', limit: 180 },
  { label: '1Y', limit: 365 },
];

export function Markets() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');
  const [limit, setLimit] = useState(180);

  const items = status.data?.items ?? [];
  const selKey = symbol || (items.find((i) => i.has_data) ? `${items.find((i) => i.has_data)!.symbol}|${items.find((i) => i.has_data)!.exchange}` : items[0] ? `${items[0].symbol}|${items[0].exchange}` : '');
  const [sym, exch] = selKey ? selKey.split('|') : ['', 'NSE'];

  const bars = useFetch(() => (sym ? ds.bars(sym, exch, limit) : Promise.resolve(null)), [selKey, limit]);
  const series = useFetch(() => (sym ? ds.series(sym, exch) : Promise.resolve(null)), [selKey]);
  const data = series.data;
  const candles = bars.data?.bars ?? [];
  // Align SMA overlays to candle dates by calendar day; missing stays null.
  const overlay = (values: (number | null)[], stamps: string[]) => {
    const m = new Map(stamps.map((t, i) => [t.slice(0, 10), values[i] ?? null]));
    return candles.map((b) => m.get(b.timestamp.slice(0, 10)) ?? null);
  };
  const withData = items.filter((i) => i.has_data);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Markets</h1>
      <EodNotice />

      {status.loading && <Spinner />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}
      {status.data && withData.length === 0 && (
        <EmptyState title="No market data available" hint="Fetch history for a watchlist symbol first. Charts appear only for real stored bars." />
      )}

      {withData.length > 0 && (
        <>
          <div className="glass flex flex-wrap items-center gap-3 p-3">
            <label htmlFor="mkt-symbol" className="text-sm text-slate-300">Instrument</label>
            <select
              id="mkt-symbol"
              value={selKey}
              onChange={(e) => setSymbol(e.target.value)}
              className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100"
            >
              {withData.map((i) => (
                <option key={`${i.symbol}|${i.exchange}`} value={`${i.symbol}|${i.exchange}`}>
                  {i.symbol} ({i.exchange})
                </option>
              ))}
            </select>
            <div className="flex gap-1" role="group" aria-label="Date range">
              {RANGES.map((r) => (
                <button
                  key={r.label}
                  onClick={() => setLimit(r.limit)}
                  aria-pressed={limit === r.limit}
                  className={`rounded-lg border px-3 py-1.5 text-sm transition ${
                    limit === r.limit
                      ? 'border-violet-400/50 bg-violet-500/20 text-violet-100'
                      : 'border-slate-600 text-slate-300 hover:bg-slate-500/10'
                  }`}
                >
                  {r.label}
                </button>
              ))}
            </div>
            {withData.find((i) => `${i.symbol}|${i.exchange}` === selKey) && (
              <FreshBadge
                freshness={withData.find((i) => `${i.symbol}|${i.exchange}` === selKey)!.freshness}
                stale={withData.find((i) => `${i.symbol}|${i.exchange}` === selKey)!.stale}
                hasData
              />
            )}
          </div>

          {series.loading && <Spinner />}
          {series.error && <ErrorState message={series.error} onRetry={series.retry} />}
          {data && data.count > 0 && candles.length > 0 && (
            <>
              <Card title={`${sym} — price + SMA20/50`}>
                <PriceChart
                  bars={candles}
                  smaShort={overlay(data.sma_short, data.timestamps)}
                  smaLong={overlay(data.sma_long, data.timestamps)}
                  labelShort="SMA20"
                  labelLong="SMA50"
                />
              </Card>
              <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
                <Card title="RSI14">
                  <RsiChart timestamps={data.timestamps} values={data.rsi} />
                </Card>
                <Card title="MACD 12,26,9">
                  <MacdChart timestamps={data.timestamps} macd={data.macd} signal={data.macd_signal} hist={data.macd_hist} />
                </Card>
              </div>
              <Card title="Volume vs average">
                <VolumeChart timestamps={data.timestamps} volume={data.volume} avg={data.vol_avg} avgLabel="Prior 20-bar avg" />
              </Card>
              <p className="text-xs text-slate-500">
                Showing {data.count} stored bars. Indicator warm-up gaps at the left edge are expected — values appear only with enough history.
              </p>
            </>
          )}
          {data && data.count === 0 && <EmptyState title="No bars in range" hint="Try a wider range or fetch more history." />}
        </>
      )}
    </div>
  );
}
