import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import { shortDate } from '../lib/format';
import { Card, EmptyState, ErrorState, Spinner } from '../components/ui';
import { SignalBadge } from '../components/badges';

export function History() {
  const hist = useFetch(() => ds.history(100), []);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Signal History</h1>
      <p className="text-sm text-slate-400">
        Past evaluations stored in the database. Recording the same evaluation twice stores it once
        (deduplicated on instrument, strategy, data timestamp, and rules).
      </p>

      {hist.loading && <Spinner />}
      {hist.error && <ErrorState message={hist.error} onRetry={hist.retry} />}
      {hist.data && hist.data.signals.length === 0 && (
        <EmptyState title="No signals recorded yet" hint="Evaluate a symbol, then record its signal from the Dashboard." />
      )}
      {hist.data && hist.data.signals.length > 0 && (
        <Card title={`${hist.data.signals.length} evaluation(s)`}>
          <div className="flex flex-col gap-2">
            {hist.data.signals.map((s) => (
              <details key={s.id} className="glass rounded-xl p-3">
                <summary className="flex cursor-pointer flex-wrap items-center gap-3 text-sm">
                  <SignalBadge signal={s.signal} />
                  <span className="font-semibold text-slate-100">{s.instrument} ({s.exchange})</span>
                  <span className="text-xs text-slate-400">
                    {s.strategy} v{s.strategy_version} · {shortDate(s.analysis_timestamp)}
                  </span>
                </summary>
                <div className="mt-2 text-xs text-slate-300">
                  <p>Evaluated: {s.analysis_timestamp} · data: {(s.payload?.market_data_timestamp as string) ?? '—'}</p>
                  <p>Rules: {(s.payload?.rule_count as string) ?? '—'}</p>
                  <p>Reason: {(s.payload?.reason as string) ?? '—'}</p>
                  {Array.isArray(s.payload?.warnings) && (s.payload?.warnings as string[]).length > 0 && (
                    <p className="mt-1 text-amber-200/80">Warnings: {(s.payload?.warnings as string[]).join(' | ')}</p>
                  )}
                </div>
              </details>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}
