import { useMemo, useState } from 'react';
import { ds, isDemo } from '../api/source';
import { useFetch, usePersistentState } from '../lib/hooks';
import { dayChange, fmtNum, shortDate } from '../lib/format';
import { Card, EmptyState, EodNotice, ErrorState, MetricCard, Spinner } from '../components/ui';
import { FreshBadge, SignalBadge } from '../components/badges';
import { PriceChart } from '../components/charts';

export function Dashboard() {
  const health = useFetch(() => ds.health(), []);
  const status = useFetch(() => ds.marketStatus(), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');
  const [nonce, setNonce] = useState(0);
  const refresh = () => {
    status.retry();
    setNonce((n) => n + 1);
  };

  const items = status.data?.items ?? [];
  const sel = useMemo(() => {
    if (items.length === 0) return null;
    const found = items.find((i) => `${i.symbol}|${i.exchange}` === symbol);
    if (found) return found;
    return items.find((i) => i.has_data) ?? items[0];
  }, [items, symbol]);

  const selKey = sel ? `${sel.symbol}|${sel.exchange}` : '';
  const bars = useFetch(
    () => (sel ? ds.bars(sel.symbol, sel.exchange, 180) : Promise.resolve(null)),
    [selKey, nonce],
  );
  const series = useFetch(
    () => (sel ? ds.series(sel.symbol, sel.exchange) : Promise.resolve(null)),
    [selKey, nonce],
  );
  const signal = useFetch(
    () => (sel ? ds.evaluate(sel.symbol, sel.exchange) : Promise.resolve(null)),
    [selKey, nonce],
  );

  const closes = bars.data?.bars.map((b) => b.close) ?? [];
  const change = dayChange(closes);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-2xl font-bold">Dashboard</h1>
          <p className="text-sm text-slate-400">
            {isDemo() ? 'DEMO mode — sample fixtures, not real data.' : `Provider: ${status.data?.provider ?? '…'} · daily EOD, not live`}
          </p>
        </div>
        <button
          onClick={refresh}
          className="rounded-lg border border-violet-400/40 bg-violet-500/10 px-4 py-2 text-sm text-violet-200 transition hover:bg-violet-500/20"
        >
          Refresh
        </button>
      </div>

      <EodNotice />

      {status.loading && <Spinner />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}

      {status.data && items.length === 0 && (
        <EmptyState
          title="Watchlist is empty"
          hint="Add symbols on the Watchlist page, then fetch history from the Streamlit dashboard or API."
        />
      )}

      {items.length > 0 && (
        <div className="glass flex flex-wrap items-center gap-2 p-3">
          <label htmlFor="dash-symbol" className="text-sm text-slate-300">Instrument</label>
          <select
            id="dash-symbol"
            value={selKey}
            onChange={(e) => setSymbol(e.target.value)}
            className="rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100"
          >
            {items.map((i) => (
              <option key={`${i.symbol}|${i.exchange}`} value={`${i.symbol}|${i.exchange}`}>
                {i.symbol} ({i.exchange}){i.has_data ? '' : ' — no data'}
              </option>
            ))}
          </select>
          {sel && <FreshBadge freshness={sel.freshness} stale={sel.stale} hasData={sel.has_data} />}
        </div>
      )}

      {sel && !sel.has_data && (
        <EmptyState
          title={`No market data for ${sel.symbol}`}
          hint="Fetch history first (provider may be blocked — see Settings), then refresh. Nothing is fabricated in the meantime."
        />
      )}

      {sel?.has_data && (
        <>
          <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
            <MetricCard
              label="Latest close"
              value={sel.close !== null ? `₹${fmtNum(sel.close)}` : 'n/a'}
              sub={`${shortDate(sel.timestamp)} · ${sel.source}`}
            />
            <MetricCard
              label="Day change"
              value={change === null ? 'n/a (need 2 closes)' : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`}
              sub="vs previous close"
            />
            <div className="glass glass-hover p-4">
              <p className="text-xs font-medium uppercase tracking-wider text-slate-400">Signal</p>
              <div className="mt-2">
                {signal.loading ? <Spinner /> : signal.data ? <SignalBadge signal={signal.data.signal} /> : <span className="text-slate-400">—</span>}
              </div>
              {signal.data && <p className="mt-1 text-xs text-slate-400">{signal.data.rule_count}</p>}
            </div>
            <MetricCard label="Bars stored" value={String(bars.data?.count ?? '…')} sub={signal.data?.data_freshness ?? sel.freshness} />
          </div>

          <Card title={`${sel.symbol} — price`}>
            {bars.loading && <Spinner />}
            {bars.error && <ErrorState message={bars.error} onRetry={bars.retry} />}
            {bars.data && series.data && (
              <PriceChart
                bars={bars.data.bars}
                smaShort={series.data.sma_short}
                smaLong={series.data.sma_long}
                labelShort="SMA20"
                labelLong="SMA50"
              />
            )}
          </Card>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card title="Signal explanation">
              {signal.loading && <Spinner />}
              {signal.error && <ErrorState message={signal.error} onRetry={signal.retry} />}
              {signal.data && (
                <>
                  <p className="text-sm text-slate-200">{signal.data.reason}</p>
                  <pre className="mt-3 max-h-64 overflow-auto whitespace-pre-wrap rounded-lg bg-black/30 p-3 text-xs text-slate-300">
                    {signal.data.explanation}
                  </pre>
                  <p className="mt-2 text-xs text-slate-400">{signal.data.execution_status}</p>
                </>
              )}
            </Card>
            <Card title="Risk warnings">
              {signal.data ? (
                signal.data.risk_checks.filter((r) => (r.evaluated && !r.passed) || !r.evaluated).length === 0 ? (
                  <p className="text-sm text-emerald-300">All evaluated risk checks passed.</p>
                ) : (
                  <ul className="flex flex-col gap-2">
                    {signal.data.risk_checks
                      .filter((r) => (r.evaluated && !r.passed) || !r.evaluated)
                      .map((r) => (
                        <li key={r.name} className="rounded-lg border border-amber-400/25 bg-amber-500/10 p-2 text-sm">
                          <span className="font-semibold text-amber-200">{r.name}</span>
                          <span className="text-slate-300"> — {r.evaluated ? 'FAILED' : 'NOT EVALUATED'}: {r.detail}</span>
                        </li>
                      ))}
                  </ul>
                )
              ) : (
                <p className="text-sm text-slate-400">—</p>
              )}
              {signal.data?.warnings.map((w) => (
                <p key={w} className="mt-2 text-xs text-amber-200/80">⚠ {w}</p>
              ))}
            </Card>
          </div>
        </>
      )}

      {health.data && (
        <p className="text-xs text-slate-500">
          API: {health.data.status} · strategy {health.data.strategy} {health.data.strategy_version} · experimental, not backtested.
        </p>
      )}
    </div>
  );
}
