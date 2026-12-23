import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ds } from '../api/source';
import { useFetch, usePersistentState } from '../lib/hooks';
import { dayChange, fmtNum, shortDate } from '../lib/format';
import {
  Button,
  DataNote,
  EmptyState,
  ErrorState,
  Metric,
  PageHeader,
  SkeletonRows,
} from '../components/ui';
import { FreshBadge } from '../components/badges';
import { ChartLegend, MacdChart, PriceChart, RsiChart, VolumeChart } from '../components/charts';
import { CHART_COLORS } from '../lib/chartPalette';
import { InstrumentSelect } from '../components/InstrumentSelect';

const RANGES = [
  { label: '1M', limit: 30 },
  { label: '3M', limit: 90 },
  { label: '6M', limit: 180 },
  { label: '1Y', limit: 365 },
];

function IndicatorPanel({
  title,
  hint,
  legend,
  children,
  defaultOpen = false,
}: {
  title: string;
  hint: string;
  legend?: { label: string; color: string }[];
  children: React.ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details className="disclosure panel overflow-hidden" open={defaultOpen}>
      <summary className="flex items-center justify-between gap-3 px-5 py-4 transition-colors hover:bg-ink-850/60">
        <span className="flex items-baseline gap-3">
          <span className="text-sm font-semibold text-mist-100">{title}</span>
          <span className="hidden text-xs text-mist-500 sm:inline">{hint}</span>
        </span>
        <span className="flex items-center gap-3">
          {legend && (
            <span className="hidden sm:block">
              <ChartLegend items={legend} />
            </span>
          )}
          <span className="chev text-mist-600" aria-hidden>
            <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
              <path d="M9 5l7 7-7 7" />
            </svg>
          </span>
        </span>
      </summary>
      <div className="border-t border-mist-500/25 px-3 pb-4 pt-3">{children}</div>
    </details>
  );
}

export function Markets() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');
  const [limit, setLimit] = useState(180);

  const items = status.data?.items ?? [];
  const withData = items.filter((i) => i.has_data);
  const selKey =
    symbol ||
    (withData[0] ? `${withData[0].symbol}|${withData[0].exchange}` : items[0] ? `${items[0].symbol}|${items[0].exchange}` : '');
  const [sym, exch] = selKey ? selKey.split('|') : ['', 'NSE'];
  const sel = items.find((i) => `${i.symbol}|${i.exchange}` === selKey);

  const bars = useFetch(() => (sym ? ds.bars(sym, exch, limit) : Promise.resolve(null)), [selKey, limit]);
  const series = useFetch(() => (sym ? ds.series(sym, exch) : Promise.resolve(null)), [selKey]);

  const candles = bars.data?.bars ?? [];
  const closes = candles.map((b) => b.close);
  const change = dayChange(closes);
  const data = series.data;

  // Align SMA overlays to candle dates by calendar day; missing stays null.
  const overlay = (values: (number | null)[], stamps: string[]) => {
    const m = new Map(stamps.map((t, i) => [t.slice(0, 10), values[i] ?? null]));
    return candles.map((b) => m.get(b.timestamp.slice(0, 10)) ?? null);
  };

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        eyebrow="Research workspace"
        title="Markets"
        lede="Stored daily bars with SMA overlays and momentum panels. Hover the chart for exact OHLC values — crosshair reads only real stored observations."
        actions={
          <div className="flex items-end gap-3">
            <div className="w-48">
              <InstrumentSelect
                items={items}
                value={selKey}
                onChange={setSymbol}
                id="mkt-symbol"
                includeNoData={withData.length === 0}
                compact
              />
            </div>
          </div>
        }
      />

      {status.loading && <SkeletonRows rows={5} />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}

      {status.data && withData.length === 0 && (
        <EmptyState
          icon="candle"
          title="No market history stored yet"
          body="Charts render only from real stored bars — never from decorative placeholders. Fetch daily history for a watchlist symbol (streamlit run app.py, or the ingestion pipeline), then return here."
          action={
            <Link to="/watchlist">
              <Button variant="primary">Open watchlist</Button>
            </Link>
          }
        />
      )}

      {withData.length > 0 && (
        <>
          {/* ---- instrument header strip ---- */}
          <div className="hairline-t flex flex-wrap items-end justify-between gap-6 pt-5">
            <div className="flex items-baseline gap-3">
              <h2 className="text-2xl font-semibold tracking-tight text-mist-100">{sym}</h2>
              <span className="text-sm text-mist-500">{exch}</span>
              {sel && (
                <FreshBadge
                  freshness={sel.freshness}
                  stale={sel.stale}
                  hasData={sel.has_data}
                  provisional={sel.provisional}
                />
              )}
            </div>
            <div className="flex flex-wrap items-end gap-8">
              <Metric
                label="Latest close"
                value={sel?.close != null ? `₹${fmtNum(sel.close)}` : 'n/a'}
                sub={`observed ${shortDate(sel?.timestamp)}`}
              />
              <Metric
                label="Change"
                tone={change === null ? 'neutral' : change >= 0 ? 'up' : 'down'}
                value={change === null ? 'n/a' : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`}
                sub={change === null ? 'needs 2 stored closes' : 'vs previous close'}
              />
              <Metric label="Source" value={sel?.source ?? '—'} sub={`${bars.data?.count ?? '…'} bars · ${sel?.frequency ?? ''}`} />
            </div>
          </div>
          {sel?.has_data && sel.provisional && (
            <p className="text-xs leading-relaxed text-pulse-300">
              Provisional bar — fetched before the 15:30 IST NSE close on its own session date; values
              may be revised by the next post-close refresh.
            </p>
          )}

          {/* ---- range controls ---- */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex gap-1" role="group" aria-label="Date range">
              {RANGES.map((r) => (
                <button
                  key={r.label}
                  onClick={() => setLimit(r.limit)}
                  aria-pressed={limit === r.limit}
                  className={`rounded-lg px-3.5 py-1.5 text-sm transition-all duration-150 ${
                    limit === r.limit
                      ? 'bg-iris-500 font-medium text-ink-900 hover:bg-iris-300'
                      : 'text-mist-500 hover:bg-ink-800/60 hover:text-mist-100'
                  }`}
                >
                  {r.label}
                </button>
              ))}
            </div>
            <DataNote>End-of-day bars — the chart is never live.</DataNote>
          </div>

          {bars.loading && <SkeletonRows rows={6} />}
          {bars.error && <ErrorState message={bars.error} onRetry={bars.retry} />}

          {bars.data && bars.data.count === 0 && (
            <EmptyState
              icon="candle"
              title="No bars in this range"
              body={bars.data.notice || 'Try a wider range, or fetch more history for this symbol.'}
            />
          )}

          {data && data.count > 0 && candles.length > 0 && (
            <>
              <section>
                <div className="mb-3 flex items-baseline justify-between gap-3">
                  <div>
                    <h3 className="text-[15px] font-semibold tracking-tight text-mist-100">
                      Price · SMA20 / SMA50
                    </h3>
                    <p className="mt-0.5 text-[13px] text-mist-500">
                      {candles.length} daily bars · warm-up gaps at the left edge are expected
                    </p>
                  </div>
                  <ChartLegend
                    items={[
                      { label: 'SMA20', color: CHART_COLORS.leaf },
                      { label: 'SMA50', color: CHART_COLORS.teal },
                    ]}
                  />
                </div>
                <div className="panel px-2 py-4">
                  <PriceChart
                    bars={candles}
                    smaShort={overlay(data.sma_short, data.timestamps)}
                    smaLong={overlay(data.sma_long, data.timestamps)}
                    labelShort="SMA20"
                    labelLong="SMA50"
                    height={430}
                  />
                </div>
              </section>

              {candles.length < 50 && (
                <p className="border-l-2 border-caution-300/40 pl-3 text-[13px] text-mist-500">
                  Only {candles.length} bars stored — SMA50 and some indicators may be unavailable until more history is fetched.
                </p>
              )}

              <div className="flex flex-col gap-4">
                <IndicatorPanel
                  title="RSI 14"
                  hint="Wilder smoothing · 70/30 reference bands"
                  legend={[{ label: 'RSI', color: CHART_COLORS.lavender }]}
                  defaultOpen
                >
                  <RsiChart timestamps={data.timestamps} values={data.rsi} />
                  {data.rsi.every((v) => v === null) && (
                    <p className="mt-2 text-xs text-mist-500">RSI unavailable — needs at least 15 bars of history.</p>
                  )}
                </IndicatorPanel>

                <IndicatorPanel
                  title="MACD 12 · 26 · 9"
                  hint="Momentum line, signal, histogram"
                  legend={[
                    { label: 'MACD', color: CHART_COLORS.teal },
                    { label: 'Signal', color: CHART_COLORS.terracotta },
                  ]}
                  defaultOpen
                >
                  <MacdChart
                    timestamps={data.timestamps}
                    macd={data.macd}
                    signal={data.macd_signal}
                    hist={data.macd_hist}
                  />
                  {data.macd.every((v) => v === null) && (
                    <p className="mt-2 text-xs text-mist-500">MACD unavailable — needs at least 34 bars of history.</p>
                  )}
                </IndicatorPanel>

                <IndicatorPanel
                  title="Volume"
                  hint="Daily volume vs prior 20-bar average"
                  legend={[{ label: 'Prior 20-bar avg', color: CHART_COLORS.sunflower }]}
                >
                  <VolumeChart
                    timestamps={data.timestamps}
                    volume={data.volume}
                    avg={data.vol_avg}
                    avgLabel="Prior 20-bar avg"
                  />
                </IndicatorPanel>
              </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
