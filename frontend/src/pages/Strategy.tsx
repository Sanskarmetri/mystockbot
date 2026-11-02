import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import {
  ErrorState,
  Metric,
  PageHeader,
  Section,
  SkeletonRows,
} from '../components/ui';

function RuleTable({ rows, empty }: { rows: [string, unknown][]; empty?: string }) {
  if (rows.length === 0) {
    return <p className="text-sm text-mist-500">{empty ?? 'None configured.'}</p>;
  }
  return (
    <table className="w-full text-left text-sm">
      <tbody>
        {rows.map(([k, v], idx) => (
          <tr key={k} className={idx === 0 ? '' : 'border-t border-white/[0.05]'}>
            <td className="w-1/2 py-2.5 pr-4 font-medium capitalize text-mist-400">
              {k.replace(/_/g, ' ')}
            </td>
            <td className="figure py-2.5 text-mist-100">{String(v)}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function Strategy() {
  const info = useFetch(() => ds.strategy(), []);

  return (
    <div className="flex flex-col gap-8">
      <PageHeader
        eyebrow="Rules & limits"
        title="Strategy"
        lede="The exact configuration behind every signal this terminal produces. Values shown here are read live from the backend configuration file."
      />

      <div className="border-l-2 border-loss-400/60 bg-loss-400/[0.06] py-3 pl-4 text-sm text-mist-300">
        <span className="font-semibold text-loss-300">EXPERIMENTAL — NOT BACKTESTED.</span>{' '}
        This strategy has not been validated against historical data. Its rules are research hypotheses,
        not a profitable system; nothing here implies future returns.
      </div>

      {info.loading && <SkeletonRows rows={4} />}
      {info.error && <ErrorState message={info.error} onRetry={info.retry} />}

      {info.data && (
        <>
          <div className="grid grid-cols-2 gap-6 sm:grid-cols-4">
            <Metric label="Name" value={info.data.name} sub="strategy identifier" />
            <Metric label="Version" value={info.data.version} sub="config revision" />
            <Metric label="Experimental" value={info.data.experimental ? 'Yes' : 'No'} sub="research status" tone="warn" />
            <Metric label="Backtested" value={info.data.backtested ? 'Yes' : 'No'} sub="historical validation" tone={info.data.backtested ? 'neutral' : 'warn'} />
          </div>

          <div className="grid grid-cols-1 gap-8 xl:grid-cols-2">
            <Section title="Entry rules" hint="All mandatory conditions must pass for a BUY signal">
              <div className="panel px-4 py-1">
                <RuleTable rows={Object.entries(info.data.entry)} />
              </div>
            </Section>
            <Section title="Exit rules" hint="Only evaluated when you supply your own position">
              <div className="panel px-4 py-1">
                <RuleTable rows={Object.entries(info.data.exit)} />
              </div>
            </Section>
          </div>

          <Section title="Risk limits" hint="Checked against your portfolio context when provided">
            <div className="panel px-4 py-1">
              <RuleTable rows={Object.entries(info.data.risk)} />
            </div>
          </Section>

          <p className="text-[13px] leading-relaxed text-mist-500">{info.data.notice}</p>
        </>
      )}
    </div>
  );
}
