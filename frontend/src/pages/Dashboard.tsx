import { useMemo } from 'react';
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
  Section,
  SkeletonMetrics,
  SkeletonRows,
  Spinner,
  TableWrap,
} from '../components/ui';
import { FreshBadge, SignalBadge } from '../components/badges';
import { ChartLegend, PriceChart } from '../components/charts';
import { CHART_COLORS } from '../lib/chartPalette';
import { DailyReportSection } from '../components/DailyReport';
import { InstrumentSelect } from '../components/InstrumentSelect';

function StatusChip({ label, value, tone = 'neutral' }: { label: string; value: string; tone?: 'neutral' | 'good' | 'warn' }) {
  const dot = tone === 'good' ? 'bg-profit-400' : tone === 'warn' ? 'bg-caution-300' : 'bg-iris-400';
  return (
    <span className="inline-flex items-center gap-2 rounded-full border border-mist-500/50 bg-ink-850/80 px-3 py-1.5 text-xs text-mist-300">
      <span className={`inline-block h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden />
      <span className="text-mist-500">{label}</span>
      <span className="font-medium text-mist-100">{value}</span>
    </span>
  );
}

export function Dashboard() {
  const health = useFetch(() => ds.health(), []);
  const status = useFetch(() => ds.marketStatus(), []);
  const history = useFetch(() => ds.history(5), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');

  const items = status.data?.items ?? [];
  const sel = useMemo(() => {
    if (items.length === 0) return null;
    const found = items.find((i) => `${i.symbol}|${i.exchange}` === symbol);
    if (found) return found;
    return items.find((i) => i.has_data) ?? items[0];
  }, [items, symbol]);

  const selKey = sel ? `${sel.symbol}|${sel.exchange}` : '';
  const bars = useFetch(
    () => (sel && sel.has_data ? ds.bars(sel.symbol, sel.exchange, 180) : Promise.resolve(null)),
    [selKey],
  );
  const series = useFetch(
    () => (sel && sel.has_data ? ds.series(sel.symbol, sel.exchange) : Promise.resolve(null)),
    [selKey],
  );
  const signal = useFetch(
    () => (sel && sel.has_data ? ds.evaluate(sel.symbol, sel.exchange) : Promise.resolve(null)),
    [selKey],
  );
  const analysis = useFetch(
    () => (sel && sel.has_data ? ds.analysis(sel.symbol, sel.exchange) : Promise.resolve(null)),
    [selKey],
  );

  const closes = bars.data?.bars.map((b) => b.close) ?? [];
  const change = dayChange(closes);
  const withData = items.filter((i) => i.has_data);

  return (
    <div className="flex flex-col gap-10">
      {/* ---- hero ---- */}
      <div>
        <PageHeader
          eyebrow="Research terminal"
          title="MyStockBot"
          lede="Deterministic research for NSE/BSE equities — stored daily bars, explainable technical signals, and risk checks. Analysis only: every trade stays yours to execute manually."
          actions={
            <Button variant="primary" onClick={() => window.dispatchEvent(new CustomEvent('msb-refresh'))}>
              Refresh data
            </Button>
          }
        />
        <div className="mt-5 flex flex-wrap gap-2">
          <StatusChip
            label="Provider"
            value={health.data?.provider ?? (status.loading ? '…' : 'unavailable')}
            tone={health.data ? 'good' : 'warn'}
          />
          <StatusChip
            label="Strategy"
            value={`${health.data?.strategy || '—'} ${health.data?.strategy_version || ''} · experimental`}
            tone="warn"
          />
          <StatusChip
            label="Coverage"
            value={
              status.loading
                ? '…'
                : withData.length === 0
                  ? 'no stored history'
                  : `${withData.length}/${items.length} instruments with data`
            }
            tone={withData.length > 0 ? 'good' : 'warn'}
          />
          <StatusChip label="Mode" value="Daily EOD — not live" tone="warn" />
        </div>
        {status.data?.stale_symbols && status.data.stale_symbols.length > 0 && (
          <p className="mt-3 rounded-lg border border-caution-300/25 bg-caution-300/[0.06] px-3 py-2 text-xs leading-relaxed text-caution-200">
            Staleness warning: {status.data.stale_symbols.join(', ')}{' '}
            {status.data.stale_symbols.length === 1 ? 'is' : 'are'} at least one completed NSE trading
            day behind
            {status.data.last_completed_session
              ? ` the last completed session (${status.data.last_completed_session})`
              : ''}
            . Run the daily EOD refresh.
          </p>
        )}
      </div>

      {status.loading && <SkeletonMetrics />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}

      <DailyReportSection />

      {status.data && items.length === 0 && (
        <EmptyState
          icon="star"
          title="Your watchlist is empty"
          body="Add instruments to begin. MyStockBot stores daily end-of-day history for each symbol, then runs indicators and signal rules over it."
          action={
            <Link to="/watchlist">
              <Button variant="primary">Add your first instrument</Button>
            </Link>
          }
        />
      )}

      {items.length > 0 && (
        <>
          {/* ---- instrument + signal ---- */}
          <div className="grid grid-cols-12 gap-6">
            <div className="col-span-12 xl:col-span-8">
              <Section
                title={sel ? `${sel.symbol} · ${sel.exchange}` : 'Selected instrument'}
                hint={
                  sel?.has_data
                    ? `Last observation ${shortDate(sel.timestamp)} · source ${sel.source} · ${sel.frequency}`
                    : 'No stored history for this instrument yet'
                }
                action={
                  items.length > 1 ? (
                    <div className="w-44">
                      <InstrumentSelect
                        items={items}
                        value={selKey}
                        onChange={setSymbol}
                        id="dash-symbol"
                        includeNoData
                        compact
                      />
                    </div>
                  ) : undefined
                }
              >
                {sel && !sel.has_data ? (
                  <EmptyState
                    icon="candle"
                    title={`No market data for ${sel.symbol}`}
                    body="Fetch history from the Streamlit dashboard (streamlit run app.py) or the ingestion pipeline, then refresh. Nothing is fabricated in the meantime."
                    action={
                      <Link to="/markets">
                        <Button>Open Markets</Button>
                      </Link>
                    }
                  />
                ) : (
                  <>
                    <div className="mb-5 grid grid-cols-2 gap-6 sm:grid-cols-4">
                      <Metric
                        label="Latest close"
                        value={sel?.close != null ? `₹${fmtNum(sel.close)}` : 'n/a'}
                        sub={shortDate(sel?.timestamp)}
                      />
                      <Metric
                        label="Day change"
                        tone={change === null ? 'neutral' : change >= 0 ? 'up' : 'down'}
                        value={
                          change === null ? 'n/a' : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`
                        }
                        sub={change === null ? 'needs 2 stored closes' : 'vs previous close'}
                      />
                      <Metric label="Bars stored" value={String(bars.data?.count ?? '…')} sub="daily observations" />
                      <Metric
                        label="Freshness"
                        value={sel ? (sel.stale ? 'Stale' : sel.provisional ? 'Provisional' : 'Fresh') : '—'}
                        sub={
                          sel?.provisional && !sel.stale
                            ? 'fetched before the 15:30 IST close'
                            : (sel?.freshness ?? '')
                        }
                        tone={sel?.stale || sel?.provisional ? 'warn' : 'neutral'}
                      />
                    </div>

                    {bars.loading && <SkeletonRows rows={4} />}
                    {bars.error && <ErrorState message={bars.error} onRetry={bars.retry} />}
                    {bars.data && series.data && bars.data.count > 0 && (
                      <>
                        <PriceChart
                          bars={bars.data.bars}
                          smaShort={series.data.sma_short}
                          smaLong={series.data.sma_long}
                          labelShort="SMA20"
                          labelLong="SMA50"
                          height={320}
                        />
                        <div className="mt-3">
                          <ChartLegend
                            items={[
                              { label: 'SMA20', color: CHART_COLORS.leaf },
                              { label: 'SMA50', color: CHART_COLORS.teal },
                            ]}
                          />
                        </div>
                      </>
                    )}
                    {bars.data && bars.data.count === 0 && (
                      <EmptyState
                        icon="candle"
                        title="No bars in storage"
                        body={bars.data.notice || 'Fetch history to populate this chart.'}
                      />
                    )}
                    {sel?.provisional && (
                      <p className="mt-4 rounded-lg border border-pulse-400/25 bg-pulse-400/[0.05] px-3 py-2 text-xs leading-relaxed text-pulse-300">
                        Provisional bar — fetched before the 15:30 IST NSE close on its own session
                        date; values may be revised. The next post-close EOD refresh overwrites it.
                      </p>
                    )}
                    <div className="mt-4">
                      <DataNote />
                    </div>
                  </>
                )}
              </Section>
            </div>

            <div className="col-span-12 flex flex-col gap-8 xl:col-span-4">
              <Section title="Latest signal" hint="Deterministic rules — no LLM involved">
                {signal.loading && <Spinner label="Evaluating rules…" />}
                {signal.error && <ErrorState message={signal.error} onRetry={signal.retry} />}
                {signal.data && (
                  <div className="panel p-4">
                    <div className="flex items-baseline justify-between gap-2">
                      <SignalBadge signal={signal.data.signal} size="lg" />
                      <span className="figure text-xs text-mist-500">{signal.data.rule_count}</span>
                    </div>
                    <p className="mt-3 text-sm leading-relaxed text-mist-300">{signal.data.reason}</p>
                    <details className="disclosure mt-3 border-t border-mist-500/30 pt-3">
                      <summary className="flex items-center gap-1.5 text-xs font-medium text-iris-300">
                        <span className="chev inline-block">
                          <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden>
                            <path d="M9 5l7 7-7 7" />
                          </svg>
                        </span>
                        Full rule-by-rule explanation
                      </summary>
                      <pre className="mt-2 max-h-56 overflow-auto whitespace-pre-wrap rounded-lg bg-ink-850/90 p-3 text-[11px] leading-relaxed text-mist-300">
                        {signal.data.explanation}
                      </pre>
                    </details>
                    <p className="mt-3 text-[11px] uppercase tracking-wider text-mist-600">
                      {signal.data.execution_status}
                    </p>
                  </div>
                )}
                {!signal.loading && !signal.error && !signal.data && (
                  <p className="text-sm text-mist-500">No stored history to evaluate yet.</p>
                )}
              </Section>

              <Section title="Risk warnings" hint="Portfolio checks need position data">
                {signal.data ? (
                  (() => {
                    const flagged = signal.data.risk_checks.filter(
                      (r) => (r.evaluated && !r.passed) || !r.evaluated,
                    );
                    return flagged.length === 0 ? (
                      <p className="text-sm text-profit-300">All evaluated risk checks passed.</p>
                    ) : (
                      <ul className="flex flex-col gap-2">
                        {flagged.map((r) => (
                          <li key={r.name} className="border-l-2 border-caution-300/50 bg-caution-300/[0.06] py-1.5 pl-3 text-sm">
                            <span className="font-medium text-caution-200">{r.name}</span>
                            <span className="text-mist-300">
                              {' '}
                              — {r.evaluated ? 'FAILED' : 'NOT EVALUATED'}: {r.detail}
                            </span>
                          </li>
                        ))}
                      </ul>
                    );
                  })()
                ) : (
                  <p className="text-sm text-mist-500">—</p>
                )}
                {signal.data?.warnings.map((w) => (
                  <p key={w} className="mt-2 text-xs leading-relaxed text-caution-200/80">
                    {w}
                  </p>
                ))}
              </Section>
            </div>
          </div>

          {/* ---- lower research overview ---- */}
          <div className="grid grid-cols-12 gap-6">
            <div className="col-span-12 lg:col-span-5">
              <Section
                title="Watchlist summary"
                hint={`${items.length} instrument${items.length === 1 ? '' : 's'} tracked`}
                action={
                  <Link to="/watchlist" className="text-xs font-medium text-iris-300 hover:text-iris-200">
                    Manage →
                  </Link>
                }
              >
                <TableWrap>
                  <table className="w-full text-left text-sm">
                    <thead>
                      <tr className="text-[11px] uppercase tracking-wider text-mist-600">
                        <th className="px-3 py-2 font-medium">Symbol</th>
                        <th className="px-3 py-2 font-medium">Close</th>
                        <th className="px-3 py-2 font-medium">Freshness</th>
                      </tr>
                    </thead>
                    <tbody>
                      {items.slice(0, 8).map((i) => (
                        <tr
                          key={`${i.symbol}|${i.exchange}`}
                          className="border-t border-mist-500/20 transition-colors hover:bg-ink-850/60"
                        >
                          <td className="px-3 py-2.5">
                            <span className="font-medium text-mist-100">{i.symbol}</span>
                            <span className="ml-1.5 text-xs text-mist-600">{i.exchange}</span>
                          </td>
                          <td className="figure px-3 py-2.5 text-mist-300">
                            {i.close != null ? `₹${fmtNum(i.close)}` : '—'}
                          </td>
                          <td className="px-3 py-2.5">
                            <FreshBadge
                              freshness={i.freshness}
                              stale={i.stale}
                              hasData={i.has_data}
                              provisional={i.provisional}
                            />
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableWrap>
              </Section>
            </div>

            <div className="col-span-12 lg:col-span-4">
              <Section
                title="Technical summary"
                hint={sel ? `Latest indicators for ${sel.symbol}` : 'Select an instrument'}
                action={
                  <Link to="/analysis" className="text-xs font-medium text-iris-300 hover:text-iris-200">
                    Full readout →
                  </Link>
                }
              >
                {analysis.loading && <SkeletonRows rows={3} />}
                {analysis.error && <ErrorState message={analysis.error} onRetry={analysis.retry} />}
                {analysis.data && (
                  <>
                    <div className="grid grid-cols-2 gap-x-6 gap-y-4">
                      <Metric label="SMA 20" value={fmtNum(analysis.data.sma_short)} sub="short trend" />
                      <Metric label="SMA 50" value={fmtNum(analysis.data.sma_long)} sub="long trend" />
                      <Metric label="RSI 14" value={fmtNum(analysis.data.rsi, 1)} sub="momentum" />
                      <Metric label="MACD" value={fmtNum(analysis.data.macd)} sub={`signal ${fmtNum(analysis.data.macd_signal)}`} />
                      <Metric label="ATR 14" value={fmtNum(analysis.data.atr)} sub="volatility" />
                      <Metric label="Volume ratio" value={fmtNum(analysis.data.volume_ratio)} sub="vs prior average" />
                    </div>
                    <div className="mt-4 flex flex-wrap gap-3 text-xs text-mist-500">
                      <span className="rounded-md bg-ink-850 px-2 py-1">Trend: {analysis.data.trend}</span>
                      <span className="rounded-md bg-ink-850 px-2 py-1">Momentum: {analysis.data.momentum}</span>
                    </div>
                    {analysis.data.stale && (
                      <p className="mt-3 text-xs text-caution-200">Data is stale — indicators reflect the last stored bar only.</p>
                    )}
                  </>
                )}
              </Section>
            </div>

            <div className="col-span-12 lg:col-span-3">
              <Section
                title="Recent activity"
                hint="Recorded evaluations"
                action={
                  <Link to="/history" className="text-xs font-medium text-iris-300 hover:text-iris-200">
                    All →
                  </Link>
                }
              >
                {history.loading && <SkeletonRows rows={3} />}
                {history.error && <ErrorState message={history.error} onRetry={history.retry} />}
                {history.data && history.data.signals.length === 0 && (
                  <p className="text-sm leading-relaxed text-mist-500">
                    No signals recorded yet. Evaluate an instrument on AI Analysis, then record it to build a research trail.
                  </p>
                )}
                {history.data && history.data.signals.length > 0 && (
                  <ul className="flex flex-col gap-3">
                    {history.data.signals.map((s) => (
                      <li key={s.id} className="flex items-center justify-between gap-3 border-b border-mist-500/20 pb-3 last:border-0">
                        <div className="min-w-0">
                          <p className="truncate text-sm font-medium text-mist-100">{s.instrument}</p>
                          <p className="text-xs text-mist-600">{shortDate(s.analysis_timestamp)}</p>
                        </div>
                        <SignalBadge signal={s.signal} />
                      </li>
                    ))}
                  </ul>
                )}
              </Section>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
