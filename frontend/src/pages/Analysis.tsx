import { useState } from 'react';
import { ds } from '../api/source';
import { useFetch, usePersistentState } from '../lib/hooks';
import { Card, EmptyState, EodNotice, ErrorState, Spinner } from '../components/ui';
import { SignalBadge } from '../components/badges';

export function Analysis() {
  const status = useFetch(() => ds.marketStatus(), []);
  const [symbol, setSymbol] = usePersistentState('msb-symbol', '');
  const [nonce, setNonce] = useState(0);

  const items = status.data?.items ?? [];
  const withData = items.filter((i) => i.has_data);
  const selKey = symbol || (withData[0] ? `${withData[0].symbol}|${withData[0].exchange}` : '');
  const [sym, exch] = selKey ? selKey.split('|') : ['', 'NSE'];
  const signal = useFetch(() => (sym ? ds.evaluate(sym, exch) : Promise.resolve(null)), [selKey, nonce]);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">AI Analysis</h1>
      <div className="glass border-sky-400/25 p-4 text-sm text-slate-300">
        <p className="font-semibold text-sky-200">Rules-based engine — no LLM is running.</p>
        <p className="mt-1">
          Output below comes from the deterministic trend-following baseline (SMA/RSI/MACD/ATR/volume rules).
          It shows which rules passed, which failed, and risk-check status. No confidence score and no
          profitability claim exist — by design.
        </p>
      </div>
      <EodNotice />

      {withData.length > 0 && (
        <div className="glass flex flex-wrap items-center gap-2 p-3">
          <label htmlFor="ai-symbol" className="text-sm text-slate-300">Instrument</label>
          <select
            id="ai-symbol"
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
          <button onClick={() => setNonce((n) => n + 1)} className="rounded-lg border border-violet-400/40 bg-violet-500/10 px-3 py-2 text-sm text-violet-200 transition hover:bg-violet-500/20">
            Re-evaluate
          </button>
        </div>
      )}

      {status.loading && <Spinner />}
      {status.error && <ErrorState message={status.error} onRetry={status.retry} />}
      {status.data && withData.length === 0 && (
        <EmptyState title="No analyzable data" hint="Fetch market history for a watchlist symbol first." />
      )}

      {signal.loading && <Spinner />}
      {signal.error && <ErrorState message={signal.error} onRetry={signal.retry} />}
      {signal.data && (
        <>
          <div className="glass flex flex-wrap items-center gap-3 p-4">
            <SignalBadge signal={signal.data.signal} />
            <span className="text-sm text-slate-300">{signal.data.rule_count}</span>
            <span className="text-xs text-slate-500">
              {signal.data.strategy_name} v{signal.data.strategy_version} · evaluated {signal.data.evaluated_at}
            </span>
          </div>
          <p className="text-sm text-slate-200">{signal.data.reason}</p>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card title={`Passed (${signal.data.conditions_passed.length})`}>
              {signal.data.conditions_passed.length === 0 && <p className="text-sm text-slate-400">None.</p>}
              <ul className="flex flex-col gap-2">
                {signal.data.conditions_passed.map((c) => (
                  <li key={c.name} className="rounded-lg border border-emerald-400/25 bg-emerald-500/10 p-2 text-sm">
                    <span className="font-semibold text-emerald-200">✓ {c.name}</span>
                    <span className="block text-xs text-slate-300">{c.detail}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card title={`Failed (${signal.data.conditions_failed.length})`}>
              {signal.data.conditions_failed.length === 0 && <p className="text-sm text-slate-400">None.</p>}
              <ul className="flex flex-col gap-2">
                {signal.data.conditions_failed.map((c) => (
                  <li key={c.name} className="rounded-lg border border-rose-400/25 bg-rose-500/10 p-2 text-sm">
                    <span className="font-semibold text-rose-200">✗ {c.name}</span>
                    <span className="block text-xs text-slate-300">{c.detail}</span>
                  </li>
                ))}
              </ul>
            </Card>
          </div>
          <Card title="Risk checks">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-sm">
                <thead>
                  <tr className="text-xs uppercase tracking-wider text-slate-400">
                    <th className="px-2 py-2">Check</th>
                    <th className="px-2 py-2">Status</th>
                    <th className="px-2 py-2">Detail</th>
                  </tr>
                </thead>
                <tbody>
                  {signal.data.risk_checks.map((r) => (
                    <tr key={r.name} className="border-t border-slate-700/50">
                      <td className="px-2 py-2 font-medium text-slate-200">{r.name}</td>
                      <td className={`px-2 py-2 font-semibold ${!r.evaluated ? 'text-slate-400' : r.passed ? 'text-emerald-300' : 'text-rose-300'}`}>
                        {!r.evaluated ? 'NOT EVALUATED' : r.passed ? 'PASSED' : 'FAILED'}
                      </td>
                      <td className="px-2 py-2 text-slate-300">{r.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>
          {signal.data.warnings.map((w) => (
            <p key={w} className="text-xs text-amber-200/80">⚠ {w}</p>
          ))}
          <p className="text-xs text-slate-500">{signal.data.execution_status} · {signal.data.disclaimer}</p>
        </>
      )}
    </div>
  );
}
