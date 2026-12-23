import { ds } from '../api/source';
import type { PaperSummary, PaperTrack } from '../api/types';
import { useFetch } from '../lib/hooks';
import { fmtNum, shortDate } from '../lib/format';
import {
  INDEX_AHEAD_MESSAGE,
  PAPER_DISCLAIMER,
  fmtSignedPct,
  frozenForwardLabel,
  paperChartPoints,
  paperCostRatioPct,
  paperLeaderLabel,
  showIndexAheadMessage,
} from '../lib/paper';
import {
  Button,
  DataNote,
  ErrorState,
  Metric,
  PageHeader,
  Section,
  SkeletonMetrics,
  SkeletonRows,
  Spinner,
  TableWrap,
} from '../components/ui';
import { ChartLegend, PaperComparisonChart } from '../components/charts';
import { Icon } from '../components/icons';
import { CHART_COLORS } from '../lib/chartPalette';

function returnTone(v: number): 'up' | 'down' | 'neutral' {
  if (v > 0.00001) return 'up';
  if (v < -0.00001) return 'down';
  return 'neutral';
}

function TrackCard({ track, subtitle, benchmark = false }: {
  track: PaperTrack;
  subtitle: string;
  benchmark?: boolean;
}) {
  return (
    <div className="panel p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <p className="eyebrow">{benchmark ? 'Benchmark' : 'Strategy track'}</p>
          <h3 className="mt-1 text-lg font-semibold tracking-tight text-mist-100">{track.label}</h3>
        </div>
        <span className={`rounded-full border px-2.5 py-1 text-[11px] font-medium ${
          benchmark
            ? 'border-pulse-400/35 bg-pulse-400/10 text-pulse-300'
            : 'border-iris-400/35 bg-iris-400/10 text-iris-300'
        }`}>
          {benchmark ? 'Nifty 50 index benchmark' : 'Virtual picks'}
        </span>
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-mist-500">{subtitle}</p>
      <div className="mt-5 grid grid-cols-2 gap-x-6 gap-y-5 xl:grid-cols-4">
        <Metric label="Current value" value={`₹${fmtNum(track.current_value)}`} />
        <Metric label="Invested" value={`₹${fmtNum(track.invested)}`} sub={`${track.months_contributed} monthly contribution${track.months_contributed === 1 ? '' : 's'}`} />
        <Metric
          label="Return"
          value={fmtSignedPct(track.return_pct)}
          tone={returnTone(track.return_pct)}
        />
        <Metric
          label="Max drawdown"
          value={`${fmtNum(track.max_drawdown_pct)}%`}
          tone={track.max_drawdown_pct > 0 ? 'warn' : 'neutral'}
          sub="peak-to-trough on monthly snapshots"
        />
      </div>
      <div className="mt-4 flex flex-wrap gap-x-5 gap-y-1 border-t border-mist-500/25 pt-3 text-xs text-mist-500">
        <span>Fees: ₹{fmtNum(track.fees_total)}</span>
        <span>Slippage: ₹{fmtNum(track.slippage_total)}</span>
        <span>Total cost drag: ₹{fmtNum(track.costs_total)} ({fmtNum(paperCostRatioPct(track.costs_total, track.invested))}% of invested)</span>
      </div>
    </div>
  );
}

/** Pure view of the API payload — exported for SSR/vitest coverage. */
export function PaperSummaryView({ summary }: { summary: PaperSummary }) {
  const index = summary.tracks.index;
  const picks = summary.tracks.picks;
  const idxPoints = paperChartPoints(index.snapshots);
  const pickPoints = paperChartPoints(picks.snapshots);
  const picksByMonth = new Map(picks.snapshots.map((s) => [s.month, s]));
  const indexByMonth = new Map(index.snapshots.map((s) => [s.month, s]));
  const months = index.snapshots.map((s) => s.month);
  const frozen = summary.frozen_forward_test;
  const frozenLabel = frozenForwardLabel(frozen);
  const frozenEvals = frozen?.evaluated_symbols ?? [];
  const frozenCount = frozen?.models_frozen ?? 0;
  const frozenCountLabel = `${frozenCount} frozen model${frozenCount === 1 ? '' : 's'}`;
  const awaitingCount = frozen?.awaiting_symbols?.length ?? 0;
  const awaitingDetail =
    awaitingCount > 0
      ? ` (${awaitingCount} symbol${awaitingCount === 1 ? '' : 's'} awaiting data after the freeze date)`
      : '';

  return (
    <div className="flex flex-col gap-7">
      <div className="panel border-caution-300/25 px-5 py-3.5 text-sm text-caution-200" role="note">
        <span className="font-medium">{summary.disclaimer || PAPER_DISCLAIMER}</span>
        {summary.as_of_date && (
          <span className="ml-2 text-mist-500">· Paper marks as of {shortDate(summary.as_of_date)}</span>
        )}
      </div>

      {summary.status !== 'ok' && (
        <div className="panel border-caution-300/25 p-5">
          <p className="text-sm font-semibold text-caution-200">Not enough stored history yet</p>
          <p className="mt-1.5 text-sm leading-relaxed text-mist-500">
            {summary.summary_line} Both tracks need stored daily bars for the index proxy and at least
            one bot-picks candidate. Nothing is fabricated or back-filled here.
          </p>
          {summary.warnings.length > 0 && (
            <ul className="mt-3 list-disc space-y-1 pl-5 text-xs text-mist-500">
              {summary.warnings.map((w) => <li key={w}>{w}</li>)}
            </ul>
          )}
        </div>
      )}

      {summary.status === 'ok' && (
        <div className="panel relative overflow-hidden p-5">
          <p className="eyebrow">Which track is ahead (virtual money)</p>
          <div className="mt-1 flex flex-wrap items-baseline gap-x-4 gap-y-1">
            <h2 className="text-2xl font-semibold tracking-tight text-mist-100">
              {paperLeaderLabel(summary)}
            </h2>
            <p className="text-sm text-mist-500">{summary.summary_line}</p>
          </div>
          {showIndexAheadMessage(summary) && (
            <p
              role="status"
              className="mt-4 rounded-[10px] border border-caution-300/30 bg-caution-300/[0.08] px-4 py-3 text-sm font-medium leading-relaxed text-caution-200"
            >
              {summary.behind_message || INDEX_AHEAD_MESSAGE}
            </p>
          )}
          <p className="mt-3 text-xs leading-relaxed text-mist-500">
            Nifty 50 benchmark track: <span className="text-mist-300">{summary.config.index_symbol}</span>{' '}
            ({summary.config.index_exchange}) Nifty 50 proxy — the Index SIP is the benchmark.
            Monthly virtual contribution: ₹{fmtNum(summary.monthly_contribution)} per track.
          </p>
        </div>
      )}

      <div className="grid gap-5 xl:grid-cols-2">
        <TrackCard
          track={index}
          benchmark
          subtitle={`Index SIP buys ${index.symbol ?? summary.config.index_symbol} (Nifty 50 proxy) with each monthly virtual contribution.`}
        />
        <TrackCard
          track={picks}
          subtitle={`Bot picks split the same contribution across the top ${summary.config.top_n} ranked watchlist symbol${summary.config.top_n === 1 ? '' : 's'} using only bars available on each contribution date.`}
        />
      </div>

      <Section
        title="Frozen ML forward-test"
        hint="Saved trained models evaluated only on stored sessions strictly after the freeze date"
      >
        {!frozen || !frozen.frozen_on || !frozenLabel ? (
          <DataNote>
            {frozen?.message ||
              'No frozen ML models saved yet — run `python -m src.ml.pipeline --report` to freeze models.'}
          </DataNote>
        ) : (
          <div className="panel p-5" data-testid="frozen-forward-test">
            <div className="flex flex-wrap items-baseline justify-between gap-3">
              <div>
                <p className="eyebrow">Out-of-sample forward-test</p>
                <p role="status" className="mt-1 text-lg font-semibold tracking-tight text-mist-100">
                  {frozenLabel}
                </p>
              </div>
              <span className="rounded-full border border-iris-400/35 bg-iris-400/10 px-2.5 py-1 text-[11px] font-medium text-iris-300">
                {frozenCountLabel}
              </span>
            </div>
            {frozen.demo && (
              <p className="mt-2 border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
                DEMO fixture — synthetic frozen forward-test values only; not real market results.
              </p>
            )}
            <p className="mt-3 text-xs leading-relaxed text-mist-500">
              {frozen.evaluation_rule ||
                'Only stored daily rows with session date strictly after frozen_on are evaluated by the frozen models; earlier rows are never passed to them.'}
              {frozen.horizon_days != null
                ? ` Horizon: ${frozen.horizon_days} trading sessions.`
                : ''}
            </p>
            {frozenEvals.length > 0 ? (
              <div className="mt-4">
                <TableWrap>
                  <table className="w-full min-w-[680px] border-collapse text-left text-sm">
                    <thead>
                      <tr className="border-b border-mist-500/30 text-[11px] uppercase tracking-wider text-mist-500">
                        <th className="px-3 py-2 font-medium">Symbol</th>
                        <th className="px-3 py-2 font-medium">Frozen model</th>
                        <th className="px-3 py-2 text-right font-medium">Post-freeze rows</th>
                        <th className="px-3 py-2 text-right font-medium">Effective sample</th>
                        <th className="px-3 py-2 text-right font-medium">Active trades</th>
                        <th className="px-3 py-2 text-right font-medium">OOS accuracy</th>
                        <th className="px-3 py-2 text-right font-medium">Net return</th>
                      </tr>
                    </thead>
                    <tbody>
                      {frozenEvals.map((row) => (
                        <tr key={row.symbol} className="border-b border-mist-500/15 last:border-0">
                          <td className="px-3 py-2.5 font-medium text-mist-100">{row.symbol}</td>
                          <td className="px-3 py-2.5 text-mist-300">{row.model ?? '—'}</td>
                          <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">
                            {row.predictions ?? 0}
                          </td>
                          <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">
                            {row.effective_sample_size ?? 0}
                          </td>
                          <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">
                            {row.active_trades ?? 0}
                          </td>
                          <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">
                            {row.oos_accuracy != null
                              ? `${(row.oos_accuracy * 100).toFixed(1)}%`
                              : 'n/a'}
                          </td>
                          <td className="px-3 py-2.5 text-right tabular-nums text-mist-100">
                            {fmtSignedPct(row.net_return_pct)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </TableWrap>
              </div>
            ) : (
              <p className="mt-3 text-xs leading-relaxed text-mist-500">
                {`No realized post-freeze forward outcomes yet${awaitingDetail}. The models remain frozen; pre-freeze rows are never counted as forward-test results.`}
              </p>
            )}
          </div>
        )}
      </Section>

      <Section
        title="Growth of virtual contributions"
        hint="Month-end mark-to-market values in INR from stored daily bars — never interpolated."
      >
        {idxPoints.length === 0 && pickPoints.length === 0 ? (
          <DataNote>No monthly snapshots yet — once both tracks have stored history, the chart appears here.</DataNote>
        ) : (
          <div className="panel p-4">
            <ChartLegend
              items={[
                { label: 'Index SIP (Nifty 50 proxy benchmark)', color: CHART_COLORS.teal },
                { label: 'Bot picks (virtual)', color: CHART_COLORS.leaf },
              ]}
            />
            <div className="mt-3">
              <PaperComparisonChart indexPoints={idxPoints} picksPoints={pickPoints} />
            </div>
          </div>
        )}
      </Section>

      {months.length > 0 && (
        <Section title="Monthly snapshots" hint="Contribution timing: first stored trading session of each month.">
          <TableWrap>
            <table className="w-full min-w-[640px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-mist-500/30 text-xs uppercase tracking-wide text-mist-500">
                  <th className="px-4 py-2.5 font-medium">Month</th>
                  <th className="px-4 py-2.5 text-right font-medium">Index value</th>
                  <th className="px-4 py-2.5 text-right font-medium">Index return</th>
                  <th className="px-4 py-2.5 text-right font-medium">Picks value</th>
                  <th className="px-4 py-2.5 text-right font-medium">Picks return</th>
                </tr>
              </thead>
              <tbody>
                {months.map((m) => {
                  const i = indexByMonth.get(m);
                  const p = picksByMonth.get(m);
                  return (
                    <tr key={m} className="border-b border-mist-500/15 last:border-0">
                      <td className="px-4 py-3 font-medium text-mist-100">{m}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-mist-100">₹{fmtNum(i?.value)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-mist-300">{fmtSignedPct(i?.return_pct)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-mist-100">₹{fmtNum(p?.value)}</td>
                      <td className="px-4 py-3 text-right tabular-nums text-mist-300">{fmtSignedPct(p?.return_pct)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </TableWrap>
        </Section>
      )}

      {picks.holdings.length > 0 && (
        <Section title="Virtual holdings" hint="Fractional units are paper units only — no real shares or orders.">
          <div className="flex flex-wrap gap-2">
            {picks.holdings.map((h) => (
              <span
                key={`${h.symbol}-${h.exchange}`}
                className="rounded-full border border-mist-500/50 bg-ink-850/80 px-3 py-1.5 text-xs text-mist-300"
              >
                {h.symbol} · {fmtNum(h.units, 3)} units · ₹{fmtNum(h.value)}
              </span>
            ))}
          </div>
        </Section>
      )}

      {summary.warnings.length > 0 && summary.status === 'ok' && (
        <DataNote>
          {summary.warnings.join(' ')}
        </DataNote>
      )}

      <DataNote>
        Assumptions: analysis only with virtual money; contributions buy at the first stored session
        close each month (fractional units); the picks track pays configured brokerage, STT, exchange/SEBI
        charges, stamp duty, GST and slippage while the Index SIP benchmark defaults to zero explicit
        charges; prior picks use only bars available on the contribution date. No broker, no order
        placement, no real money. {PAPER_DISCLAIMER}
      </DataNote>
    </div>
  );
}

export function PaperVsIndex() {
  const { data, error, loading, retry } = useFetch(() => ds.paperSummary(), []);

  return (
    <div className="flex flex-col gap-7">
      <PageHeader
        eyebrow="Virtual portfolio"
        title="Paper vs Index"
        lede="A virtual monthly SIP comparing a Nifty 50 index benchmark against the bot's top-ranked picks. No broker connection, no order placement — all figures are paper simulations from stored daily bars."
        actions={
          <Button variant="ghost" onClick={retry} aria-label="Refresh paper portfolio">
            <Icon.refresh /> Refresh
          </Button>
        }
      />
      {loading && !data && (
        <div className="flex flex-col gap-6">
          <Spinner label="Building paper portfolio from stored bars…" />
          <SkeletonMetrics />
          <SkeletonRows rows={6} />
        </div>
      )}
      {error && <ErrorState message={error} onRetry={retry} />}
      {data && <PaperSummaryView summary={data} />}
    </div>
  );
}
