import { ds } from '../api/source';
import { useFetch } from '../lib/hooks';
import { Card, ErrorState, Spinner } from '../components/ui';

function KvTable({ rows }: { rows: [string, unknown][] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-left text-sm">
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k} className="border-t border-slate-700/50">
              <td className="px-2 py-2 font-medium text-slate-300">{k}</td>
              <td className="px-2 py-2 text-slate-100">{String(v)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Strategy() {
  const info = useFetch(() => ds.strategy(), []);

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Strategy</h1>
      <div className="rounded-xl border border-rose-400/30 bg-rose-500/10 p-4 text-sm">
        <p className="font-bold text-rose-200">EXPERIMENTAL — NOT BACKTESTED</p>
        <p className="mt-1 text-slate-300">
          This strategy has not been validated through historical backtesting. Its rules are research
          hypotheses, not a profitable system. Inclusion here implies nothing about future returns.
        </p>
      </div>

      {info.loading && <Spinner />}
      {info.error && <ErrorState message={info.error} onRetry={info.retry} />}
      {info.data && (
        <>
          <Card title="Identity">
            <KvTable
              rows={[
                ['Name', info.data.name],
                ['Version', info.data.version],
                ['Experimental', String(info.data.experimental)],
                ['Backtested', String(info.data.backtested)],
              ]}
            />
          </Card>
          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <Card title="Entry rules (all mandatory for BUY)">
              <KvTable rows={Object.entries(info.data.entry)} />
            </Card>
            <Card title="Exit rules (need a supplied position)">
              <KvTable rows={Object.entries(info.data.exit)} />
            </Card>
          </div>
          <Card title="Risk limits">
            <KvTable rows={Object.entries(info.data.risk)} />
          </Card>
          <p className="text-xs text-slate-500">{info.data.notice}</p>
        </>
      )}
    </div>
  );
}
