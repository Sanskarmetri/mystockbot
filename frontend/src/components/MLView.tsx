import { ds } from '../api/source';
import type {
  MLMetrics,
  MLMultipleTestingGate,
  MLViewResponse,
  MLWindowRobustness,
} from '../api/types';
import { useFetch } from '../lib/hooks';
import { fmtNum } from '../lib/format';
import { ErrorState, Section, Spinner, TableWrap } from './ui';

export const ML_DISCLAIMER =
  'Educational analysis, not investment advice. Past performance does not predict future results.';
export const NO_ML_EDGE_MESSAGE = 'No reliable ML edge found';
export const SURVIVORSHIP_BIAS_WARNING =
  "Universe is today's index constituents; historical results are optimistic.";

function signedPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'n/a';
  return `${v > 0 ? '+' : ''}${v.toFixed(2)}%`;
}

function ratioPct(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'n/a';
  return `${(v * 100).toFixed(1)}%`;
}

function rowFrom(
  name: string,
  metrics: MLMetrics,
  kind: 'model' | 'baseline',
  isBest: boolean,
) {
  return { key: `${kind}-${name}`, name, metrics, kind, isBest };
}

function formatPValue(v: number | null | undefined): string {
  if (v === null || v === undefined || !Number.isFinite(v)) return 'n/a';
  return v < 0.0001 ? v.toExponential(2) : v.toFixed(4);
}

function gateLabel(pass: boolean | undefined): string {
  return pass ? 'pass' : 'fail';
}

const BASELINE_LABELS: Record<string, string> = {
  rules_engine: '6-rule engine',
  buy_and_hold: 'Buy & hold',
  nifty: 'Nifty 50',
};

function MultipleTestingPanel({ gate }: { gate: MLMultipleTestingGate }) {
  const method = gate.method ?? gate.correction ?? 'benjamini_hochberg';
  const alpha = gate.alpha;
  const familySize = gate.family_size;
  const rawPass = gate.raw_gate_pass ?? gate.raw?.gate_pass ?? false;
  const correctedPass = gate.corrected_gate_pass ?? gate.corrected?.gate_pass ?? false;
  const rawP = gate.raw?.p_value_raw ?? gate.best_model_p_value_raw;
  const adjustedP =
    gate.corrected?.p_value_adjusted ?? gate.best_model_p_value_adjusted;
  return (
    <div className="panel p-4" data-testid="multiple-testing-panel">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="eyebrow">Multiple-testing control</p>
        <p className="text-xs text-mist-500">
          {method}
          {alpha != null ? ` · alpha ${fmtNum(alpha, 3)}` : ''}
          {familySize != null ? ` · ${familySize} symbol × model tests` : ''}
        </p>
      </div>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
          <p className="text-[11px] font-medium uppercase tracking-wider text-mist-500">
            Raw gate
          </p>
          <p className="mt-1 text-sm text-mist-200">
            Best model beats all three OOS baselines after costs
          </p>
          <p className="mt-2 text-xs text-mist-400">
            raw p-value: <span className="tabular-nums text-mist-200">{formatPValue(rawP)}</span>
            {' · '}gate: <span className="font-medium text-mist-200">{gateLabel(rawPass)}</span>
          </p>
        </div>
        <div className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
          <p className="text-[11px] font-medium uppercase tracking-wider text-mist-500">
            Corrected gate
          </p>
          <p className="mt-1 text-sm text-mist-200">
            Raw pass retained only if adjusted p-value ≤ alpha
          </p>
          <p className="mt-2 text-xs text-mist-400">
            adjusted p-value:{' '}
            <span className="tabular-nums text-mist-200">{formatPValue(adjustedP)}</span>
            {' · '}gate: <span className="font-medium text-mist-200">{gateLabel(correctedPass)}</span>
          </p>
        </div>
      </div>
    </div>
  );
}

function WindowRobustnessPanel({ robustness }: { robustness: MLWindowRobustness }) {
  const baselines = Object.entries(robustness.baselines ?? {});
  return (
    <div className="panel p-4" data-testid="window-robustness-panel">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="eyebrow">Walk-forward window robustness</p>
        <p className="text-xs text-mist-500">
          {robustness.walk_forward_windows} chronological windows · effective sample size{' '}
          {robustness.effective_sample_size}
          {robustness.horizon_days != null
            ? ` after overlapping ${robustness.horizon_days}-day targets`
            : ''}
        </p>
      </div>
      <div className="mt-3 grid gap-2 sm:grid-cols-3">
        {baselines.map(([key, stat]) => (
          <div key={key} className="rounded-lg border border-white/[0.07] bg-white/[0.02] p-3">
            <p className="text-[11px] uppercase tracking-wider text-mist-500">
              {BASELINE_LABELS[key] ?? key}
            </p>
            <p className="mt-1 text-sm tabular-nums text-mist-100">
              {stat.windows_beaten}/{stat.windows_total} windows beaten
            </p>
            <p className="mt-1 text-xs tabular-nums text-mist-400">
              {fmtNum(stat.share_pct, 1)}% share of windows
            </p>
          </div>
        ))}
      </div>
      <p className="mt-3 text-xs leading-relaxed text-mist-500">
        Effective sample size counts non-overlapping horizon-spaced OOS periods, not every
        overlapping daily target. A window is counted as beaten only when the best model&apos;s
        net return after costs strictly exceeds that baseline in that fold.
      </p>
    </div>
  );
}

/** Pure rendered body for the ML research view (exported for SSR/vitest). */
export function MLReportBody({ view }: { view: MLViewResponse }) {
  const disclaimer = view.disclaimer || ML_DISCLAIMER;
  const ref = view.settings ?? {};
  const horizon =
    typeof ref.target_horizon_days === 'number'
      ? ref.target_horizon_days
      : view.walk_forward?.horizon_days;
  const cost =
    typeof ref.transaction_cost_pct === 'number'
      ? ref.transaction_cost_pct
      : view.models?.[view.best_model ?? '']?.cost_pct_per_trade;
  const benchmark =
    typeof ref.benchmark_symbol === 'string' ? ref.benchmark_symbol : '^NSEI';

  return (
    <div className="flex flex-col gap-4">
      <div className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200" role="note">
        {disclaimer}
      </div>

      <div
        className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200"
        role="note"
        data-testid="survivorship-bias-warning"
      >
        <span
          dangerouslySetInnerHTML={{
            __html: `Survivorship-bias warning: ${SURVIVORSHIP_BIAS_WARNING}`,
          }}
        />
      </div>

      {view.multiple_testing && <MultipleTestingPanel gate={view.multiple_testing} />}

      {!view.show_ml_view ? (
        <>
          <div className="panel border-caution-300/25 p-4" role="status">
            <p className="text-sm font-semibold text-mist-100">{NO_ML_EDGE_MESSAGE}</p>
            <p className="mt-1 text-sm leading-relaxed text-mist-500">
              {view.detail ||
                'No ML model strictly beat the 6-rule engine, buy-and-hold and Nifty baselines out-of-sample after costs for this symbol, so no ML view is shown.'}
            </p>
          </div>
          <p className="text-xs leading-relaxed text-mist-500">
            Model comparison details are withheld unless the best OOS model beats all three
            baselines after costs and survives the family-wide multiple-testing correction;
            stored results still retain the full research comparison report with raw and
            corrected results side by side.
          </p>
        </>
      ) : (
        <>
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="eyebrow">Out-of-sample walk-forward</p>
              <p className="mt-1 text-lg font-semibold tracking-tight text-mist-100">
                Best model: <span className="text-iris-300">{view.best_model ?? 'n/a'}</span>
              </p>
              <p className="mt-1 text-xs leading-relaxed text-mist-500">
                Beat all three baselines after costs · target: {horizon ?? '—'}-day forward return
                beats {benchmark} · round-trip cost {cost != null ? `${fmtNum(cost, 2)}%/trade` : 'n/a'}
                {view.walk_forward?.folds ? ` · ${view.walk_forward.folds} chronological folds` : ''}
              </p>
            </div>
            {view.data?.aligned_feature_rows != null && (
              <p className="text-xs text-mist-500">
                {fmtNum(view.data.aligned_feature_rows, 0)} labeled rows ·{' '}
                {view.first_test_date ?? '—'} → {view.last_test_date ?? '—'}
              </p>
            )}
          </div>

          {view.demo && (
            <p className="border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
              DEMO fixture — synthetic ML comparison values only; not real market results.
            </p>
          )}

          {view.window_robustness && (
            <WindowRobustnessPanel robustness={view.window_robustness} />
          )}

          <TableWrap>
            <table className="w-full min-w-[860px] border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-white/[0.07] text-[11px] uppercase tracking-wider text-mist-500">
                  <th className="px-3 py-2.5 font-medium">Strategy / model</th>
                  <th className="px-3 py-2.5 text-right font-medium">Net return (after costs)</th>
                  <th className="px-3 py-2.5 text-right font-medium">OOS accuracy</th>
                  <th className="px-3 py-2.5 text-right font-medium">OOS precision</th>
                  <th className="px-3 py-2.5 text-right font-medium">Max drawdown</th>
                  <th className="px-3 py-2.5 text-right font-medium">Win rate</th>
                  <th className="px-3 py-2.5 text-right font-medium">Trades</th>
                </tr>
              </thead>
              <tbody>
                {[
                  ...Object.entries(view.models ?? {}).map(([name, m]) =>
                    rowFrom(name, m, 'model', name === view.best_model),
                  ),
                  ...Object.entries(view.baselines ?? {}).map(([key, m]) =>
                    rowFrom(m.label ?? key, m, 'baseline', false),
                  ),
                ].map((row) => (
                  <tr
                    key={row.key}
                    className={`border-b border-white/[0.04] align-top last:border-0 ${
                      row.isBest ? 'bg-iris-500/[0.06]' : ''
                    }`}
                  >
                    <td className="px-3 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={`font-medium ${
                            row.kind === 'model' ? 'text-mist-100' : 'text-mist-300'
                          }`}
                        >
                          {row.name}
                        </span>
                        {row.isBest && (
                          <span className="rounded-full border border-iris-400/40 bg-iris-500/10 px-1.5 py-0.5 text-[10px] font-medium text-iris-300">
                            best OOS
                          </span>
                        )}
                        <span className="text-[10px] uppercase tracking-wider text-mist-600">
                          {row.kind === 'model' ? 'ML model' : 'baseline'}
                        </span>
                      </div>
                    </td>
                    <td
                      className={`px-3 py-3 text-right tabular-nums ${
                        row.metrics.return_pct > 0
                          ? 'text-profit-300'
                          : row.metrics.return_pct < 0
                            ? 'text-loss-300'
                            : 'text-mist-200'
                      }`}
                    >
                      {signedPct(row.metrics.return_pct)}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                      {row.kind === 'model' ? ratioPct(row.metrics.oos_accuracy) : 'n/a'}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                      {row.kind === 'model' ? ratioPct(row.metrics.oos_precision) : 'n/a'}
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                      {fmtNum(row.metrics.max_drawdown_pct, 2)}%
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                      {fmtNum(row.metrics.win_rate_pct, 1)}%
                    </td>
                    <td className="px-3 py-3 text-right tabular-nums text-mist-300">
                      {row.metrics.trades}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableWrap>

          <p className="text-xs leading-relaxed text-mist-500">
            Research comparison only: every ML model, the deterministic 6-rule engine, buy-and-hold
            and Nifty are evaluated on the same chronological OOS windows with no random shuffle
            and a train/test purge gap. Returns are long-or-cash after the configured round-trip cost;
            past performance does not predict future results.
          </p>
        </>
      )}
    </div>
  );
}

/** Per-symbol ML research view shown inside the Analysis page. */
export function MLResearchSection({
  symbol,
  exchange = 'NSE',
}: {
  symbol: string;
  exchange?: string;
}) {
  const { data, error, loading, retry } = useFetch(
    () => (symbol ? ds.mlReport(symbol) : Promise.resolve(null)),
    [symbol, exchange],
  );
  if (!symbol) return null;
  return (
    <Section
      title="ML research view"
      hint="Shown per symbol only when the best walk-forward model beat all OOS baselines after costs"
    >
      {loading && !data ? (
        <div className="flex flex-col gap-3">
          <div className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200" role="note">
            {ML_DISCLAIMER}
          </div>
          <div
            className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200"
            role="note"
            dangerouslySetInnerHTML={{ __html: SURVIVORSHIP_BIAS_WARNING }}
          />
          <Spinner label="Checking stored ML comparison for this symbol…" />
        </div>
      ) : (
        <>
          {error && (
            <div className="flex flex-col gap-3">
              <div
                className="panel border-caution-300/25 px-4 py-3 text-sm text-caution-200"
                role="note"
              >
                {ML_DISCLAIMER}
              </div>
              <ErrorState message={error} onRetry={retry} />
            </div>
          )}
          {data && <MLReportBody view={data} />}
          {!error && !data && (
            <div className="panel border-caution-300/25 p-4" role="status">
              <p className="text-sm font-semibold text-mist-100">{NO_ML_EDGE_MESSAGE}</p>
              <p className="mt-1 text-sm text-mist-500">No ML comparison is available for this symbol.</p>
              <p className="mt-2 text-xs text-caution-200">{ML_DISCLAIMER}</p>
            </div>
          )}
        </>
      )}
    </Section>
  );
}
