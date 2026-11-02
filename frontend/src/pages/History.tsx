import { Link } from 'react-router-dom';
import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import { shortDate } from '../lib/format';
import { Button, EmptyState, ErrorState, PageHeader, Section, SkeletonRows } from '../components/ui';
import { SignalBadge } from '../components/badges';

export function History() {
  const hist = useFetch(() => ds.history(100), []);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        eyebrow="Research trail"
        title="Signal History"
        lede="Evaluations you have recorded to the database — a durable record of what the rules concluded, when, and on which market data."
      />

      <Section
        title={hist.data ? `${hist.data.signals.length} recorded evaluation${hist.data.signals.length === 1 ? '' : 's'}` : 'Recorded evaluations'}
        hint="Duplicate recordings of the same evaluation are stored once"
      >
        {hist.loading && <SkeletonRows rows={5} />}
        {hist.error && <ErrorState message={hist.error} onRetry={hist.retry} />}

        {hist.data && hist.data.signals.length === 0 && (
          <EmptyState
            icon="clock"
            title="No signals recorded yet"
            body="Generate an evaluation on the AI Analysis page, then use “Record to history” to store it. Recording the same evaluation twice stores it once (deduplicated on instrument, strategy, data timestamp, and rules)."
            action={
              <Link to="/analysis">
                <Button variant="primary">Open AI Analysis</Button>
              </Link>
            }
          />
        )}

        {hist.data && hist.data.signals.length > 0 && (
          <div className="panel overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead>
                <tr className="text-[11px] uppercase tracking-wider text-mist-600">
                  <th className="px-4 py-2.5 font-medium">Recorded</th>
                  <th className="px-4 py-2.5 font-medium">Instrument</th>
                  <th className="px-4 py-2.5 font-medium">Strategy</th>
                  <th className="px-4 py-2.5 font-medium">Signal</th>
                  <th className="px-4 py-2.5 font-medium">Reason</th>
                </tr>
              </thead>
              <tbody>
                {hist.data.signals.map((s) => (
                  <tr key={s.id} className="border-t border-white/[0.05] transition-colors hover:bg-white/[0.02]">
                    <td className="whitespace-nowrap px-4 py-3 text-[13px] text-mist-400">
                      {shortDate(s.analysis_timestamp)}
                      <span className="block text-[11px] text-mist-600">{s.analysis_timestamp.slice(11, 19)}</span>
                    </td>
                    <td className="px-4 py-3">
                      <span className="font-medium text-mist-100">{s.instrument}</span>
                      <span className="ml-1.5 text-xs text-mist-600">{s.exchange}</span>
                    </td>
                    <td className="px-4 py-3 text-[13px] text-mist-400">
                      {s.strategy}
                      <span className="text-mist-600"> v{s.strategy_version}</span>
                    </td>
                    <td className="px-4 py-3">
                      <SignalBadge signal={s.signal} />
                    </td>
                    <td className="max-w-md px-4 py-3 text-[13px] leading-relaxed text-mist-400">
                      {(s.payload?.reason as string) ?? '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>
    </div>
  );
}
