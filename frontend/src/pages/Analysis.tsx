import { useState } from 'react';
import { Link } from 'react-router-dom';
import { ds } from '../api/source';
import { useFetch, usePersistentState } from '../lib/hooks';
import { fmtNum, shortDate } from '../lib/format';
import {
  Button,
  DataNote,
  EmptyState,
  ErrorState,
  Metric,
  PageHeader,
  Section,
  SkeletonRows,
  Spinner,
} from '../components/ui';
import { SignalBadge } from '../components/badges';
import { InstrumentSelect } from '../components/InstrumentSelect';
import { MLResearchSection } from '../components/MLView';

function ConditionList({
  items,
  kind,
}: {
  items: { name: string; passed: boolean; mandatory: boolean; detail: string }[];
  kind: 'passed' | 'failed';
}) {
  const empty = kind === 'passed' ? 'No rules passed.' : 'No rules failed.';
  return (
    <div>
      <p className="mb-2.5 text-sm text-mist-500">
        {items.length === 0 ? empty : `${items.length} condition${items.length === 1 ? '' : 's'}`}
      </p>
      <ul className="flex flex-col gap-2">
        {items.map((c) => (
          <li
            key={c.name}
            className={`border-l-2 py-1.5 pl-3 text-sm ${
              kind === 'passed'
                ? 'border-profit-400/60 bg-profit-400/[0.05]'
                : 'border-loss-400/60 bg-loss-400/[0.05]'
            }`}
          >
            <span
              className={`font-medium ${kind === 'passed' ? 'text-profit-300' : 'text-loss-300'}`}
            >
              {c.name}
            </span>
            {c.mandatory && <span className="ml-2 text-[10px] uppercase tracking-wider text-mist-600">required</span>}
            <span className="mt-0.5 block text-[13px] leading-relaxed text-mist-400">{c.detail}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function Analysis() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');
  const [nonce, setNonce] = useState(0);
  const [recordMsg, setRecordMsg] = useState<string | null>(null);

  const items = status.data?.items ?? [];
  const withData = items.filter((i) => i.has_data);
  const selKey = symbol || (withData[0] ? `${withData[0].symbol}|${withData[0].exchange}` : '');
  const [sym, exch] = selKey ? selKey.split('|') : ['', 'NSE'];

  const signal = useFetch(() => (sym ? ds.evaluate(sym, exch) : Promise.resolve(null)), [selKey, nonce]);
  const report = useFetch(() => (sym ? ds.analysis(sym, exch) : Promise.resolve(null)), [selKey, nonce]);

  const record = async () => {
    if (!signal.data) return;
    setRecordMsg(null);
    try {
      const res = await ds.record(signal.data);
      setRecordMsg(res.inserted ? 'Recorded to signal history.' : 'Already recorded (deduplicated).');
    } catch (err) {
      setRecordMsg(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        eyebrow="Rules readout"
        title="AI Analysis"
        lede="The full evaluation behind the current signal: market facts, calculated indicators, rule outcomes, and risk checks — separated so you can see exactly what is measured versus interpreted."
        actions={
          <div className="flex items-end gap-3">
            <div className="w-44">
              <InstrumentSelect
                items={items}
                value={selKey}
                onChange={setSymbol}
                id="ai-symbol"
                includeNoData={false}
                compact
              />
            </div>
            <Button variant="primary" onClick={() => setNonce((n) => n + 1)}>
              Re-evaluate
            </Button>
          </div>
        }
      />

      <div className="border-l-2 border-pulse-400/50 bg-pulse-400/[0.05] py-3 pl-4 text-sm text-mist-300">
        <span className="font-semibold text-pulse-300">Rules-based engine — no LLM is running.</span>{' '}
        Output comes from the deterministic trend-following baseline. There is no confidence score and no
        profitability estimate, by design.
      </div>

      <DataNote />

      {status.loading && <SkeletonRows rows={5} />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}
      {status.data && withData.length === 0 && (
        <EmptyState
          icon="candle"
          title="No analyzable data"
          body="Signals require stored daily history. Fetch bars for a watchlist symbol first, then return here."
          action={
            <Link to="/watchlist">
              <Button variant="primary">Open watchlist</Button>
            </Link>
          }
        />
      )}

      {signal.loading && <Spinner label="Evaluating rules…" />}
      {signal.error && <ErrorState message={signal.error} onRetry={signal.retry} />}

      {signal.data && (
        <div className="flex flex-col gap-8">
          {/* ---- signal hero ---- */}
          <div className="hairline-t flex flex-wrap items-end justify-between gap-6 pt-5">
            <div>
              <p className="eyebrow">{signal.data.strategy_name} v{signal.data.strategy_version}</p>
              <div className="mt-2">
                <SignalBadge signal={signal.data.signal} size="lg" />
              </div>
              <p className="mt-2 text-sm text-mist-500">{signal.data.rule_count} · evaluated {shortDate(signal.data.evaluated_at)}</p>
            </div>
            <div className="flex flex-wrap items-end gap-8">
              <Metric label="Market data" value={shortDate(signal.data.market_data_timestamp)} sub={signal.data.data_freshness} />
              <Metric label="Source" value={signal.data.data_source} sub="daily EOD" />
              {report.data && (
                <>
                  <Metric label="Trend" value={report.data.trend} sub="interpretation" />
                  <Metric label="Momentum" value={report.data.momentum} sub="interpretation" />
                </>
              )}
            </div>
          </div>

          <p className="text-[15px] leading-relaxed text-mist-200">{signal.data.reason}</p>

          {/* ---- indicators (calculated facts) ---- */}
          <Section title="Calculated indicators" hint="Derived from stored bars — not market facts, not opinions">
            {report.loading && <SkeletonRows rows={2} />}
            {report.error && <ErrorState message={report.error} onRetry={report.retry} />}
            {report.data && (
              <div className="grid grid-cols-2 gap-6 sm:grid-cols-3 xl:grid-cols-6">
                <Metric label="Close" value={report.data.latest_close != null ? `₹${fmtNum(report.data.latest_close)}` : 'n/a'} sub={shortDate(report.data.latest_timestamp)} />
                <Metric label="SMA 20" value={fmtNum(report.data.sma_short)} sub="short trend" />
                <Metric label="SMA 50" value={fmtNum(report.data.sma_long)} sub="long trend" />
                <Metric label="RSI 14" value={fmtNum(report.data.rsi, 1)} sub="0–100 scale" />
                <Metric label="MACD" value={fmtNum(report.data.macd)} sub={`signal ${fmtNum(report.data.macd_signal)}`} />
                <Metric label="ATR 14" value={fmtNum(report.data.atr)} sub="volatility" />
                <Metric label="Volume ratio" value={fmtNum(report.data.volume_ratio)} sub="vs prior average" />
                <Metric label="Histogram" value={fmtNum(report.data.macd_histogram)} sub="macd − signal" />
                <Metric label="Bars" value={String(report.data.bar_count)} sub={`params: ${Object.entries(report.data.parameters).map(([k, v]) => `${k}=${v}`).join(' · ')}`} />
              </div>
            )}
          </Section>

          {/* ---- per-symbol ML research view (only when best OOS model beat all baselines) ---- */}
          <MLResearchSection symbol={sym} exchange={exch} />

          {/* ---- rule outcomes ---- */}
          <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
            <Section title="Conditions passed" hint="Rules that evaluated true">
              <ConditionList items={signal.data.conditions_passed} kind="passed" />
            </Section>
            <Section title="Conditions failed" hint="Rules blocking this signal">
              <ConditionList items={signal.data.conditions_failed} kind="failed" />
            </Section>
          </div>

          {/* ---- risk checks ---- */}
          <Section title="Risk checks" hint="Portfolio-level checks need position context — otherwise NOT EVALUATED">
            <div className="panel overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="text-[11px] uppercase tracking-wider text-mist-600">
                    <th className="px-4 py-2.5 font-medium">Check</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {signal.data.risk_checks.map((r) => (
                    <tr key={r.name} className="border-t border-white/[0.05]">
                      <td className="px-4 py-3 font-medium text-mist-200">{r.name}</td>
                      <td
                        className={`px-4 py-3 text-[13px] font-semibold ${
                          !r.evaluated ? 'text-mist-500' : r.passed ? 'text-profit-300' : 'text-loss-300'
                        }`}
                      >
                        {!r.evaluated ? 'NOT EVALUATED' : r.passed ? 'PASSED' : 'FAILED'}
                      </td>
                      <td className="px-4 py-3 text-[13px] text-mist-400">{r.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Section>

          {/* ---- warnings + explanation ---- */}
          {(signal.data.warnings.length > 0 || report.data?.warnings.length) && (
            <Section title="Data-quality warnings" hint="Freshness and history caveats attached to this evaluation">
              <ul className="flex flex-col gap-1.5">
                {[...signal.data.warnings, ...(report.data?.warnings ?? [])].map((w) => (
                  <li key={w} className="border-l-2 border-caution-300/50 py-1 pl-3 text-[13px] text-caution-200/90">
                    {w}
                  </li>
                ))}
              </ul>
            </Section>
          )}

          <Section title="Explanation" hint="Verbatim rule trace from the strategy engine">
            <pre className="panel max-h-80 overflow-auto whitespace-pre-wrap p-4 font-mono text-[11.5px] leading-relaxed text-mist-300">
              {signal.data.explanation}
            </pre>
            <div className="mt-4 flex flex-wrap items-center gap-4">
              <Button variant="primary" onClick={record}>
                Record to history
              </Button>
              {recordMsg && (
                <span className="text-sm text-mist-400" role="status">
                  {recordMsg}
                </span>
              )}
            </div>
            <div className="mt-4 space-y-1 text-xs text-mist-500">
              <p>{signal.data.disclaimer}</p>
              <p className="font-semibold text-mist-400">{signal.data.execution_status}</p>
            </div>
          </Section>
        </div>
      )}
    </div>
  );
}
