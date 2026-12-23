import { ds } from '../api/source';
import type {
  LearningDailyML,
  LearningFrozenForward,
  LearningFrozenPaperTrack,
  LearningIntraday,
  LearningLeakageDemo,
  LearningLimits,
  LearningProfile,
  LearningScaleBenchmark,
  LearningSectionBase,
  LearningSummaryResponse,
  MLExplainability,
} from '../api/types';
import { useFetch } from '../lib/hooks';
import { fmtNum } from '../lib/format';
import {
  Button,
  DataNote,
  ErrorState,
  Metric,
  PageHeader,
  Section,
  SkeletonRows,
  Spinner,
  TableWrap,
} from '../components/ui';
import { Icon } from '../components/icons';
import { ChartLegend } from '../components/charts';
import { LearningChat, LearningVibeCheck } from '../components/LearningAssistant';
import { CHART_COLORS } from '../lib/chartPalette';

export const LEARNING_DISCLAIMER =
  'Educational analysis, not investment advice. Past performance does not predict future results.';

export const DEFAULT_CHANGE_MIND = [
  'A model beats all baselines after costs.',
  'It survives multiple-testing correction.',
  'It holds up in frozen forward data over 3–6 months.',
];

const MODEL_LABELS: Record<string, string> = {
  logistic_regression: 'Logistic regression',
  random_forest: 'Random forest',
  gradient_boosting: 'Gradient boosting',
};

const SCALE_METHOD_LABELS: Record<string, string> = {
  python_loop: 'Python loop',
  pandas_vectorized: 'pandas',
  numpy_vectorized: 'NumPy',
};

function isReady(section?: LearningSectionBase | null): boolean {
  return (
    !!section &&
    section.available !== false &&
    section.status !== 'not generated yet' &&
    section.status !== 'not_generated'
  );
}

function SectionEmpty({ testId }: { testId: string }) {
  return (
    <div
      className="panel border-dashed border-mist-500/25 p-5 text-sm text-mist-500"
      role="status"
      data-testid={`empty-${testId}`}
    >
      <span className="font-medium text-mist-300">not generated yet</span>
      <span> — run the corresponding research script and refresh.</span>
    </div>
  );
}

function Takeaway({ children }: { children?: string }) {
  if (!children) return null;
  return (
    <p className="text-sm leading-relaxed text-mist-300" data-testid="section-takeaway">
      {children}
    </p>
  );
}

function fmtPct(value: number | null | undefined, digits = 1): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function fmtSignedPct(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)}%`;
}

function fmtSignedPp(value: number | null | undefined, digits = 2): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${value > 0 ? '+' : ''}${value.toFixed(digits)} pp`;
}

function fmtSeconds(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (value >= 1) return `${value.toFixed(2)} s`;
  return `${(value * 1000).toFixed(1)} ms`;
}

function fmtRows(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (value >= 1_000_000 && value % 1_000_000 === 0) return `${value / 1_000_000}M`;
  if (value >= 1_000 && value % 1_000 === 0) return `${value / 1_000}k`;
  return value.toLocaleString('en-IN');
}

function fmtSessions(value: number | Record<string, number> | null | undefined): string {
  if (value == null) return 'n/a';
  if (typeof value === 'number') return String(value);
  return Object.entries(value).map(([sym, n]) => `${sym} ${n}`).join(', ');
}

function BarRow({
  label,
  display,
  value,
  maxValue,
  tone = 'iris',
}: {
  label: string;
  display: string;
  value: number | null | undefined;
  maxValue: number;
  tone?: 'iris' | 'pulse' | 'profit' | 'loss' | 'caution';
}) {
  const n = typeof value === 'number' && Number.isFinite(value) ? Math.abs(value) : 0;
  const width = maxValue > 0 ? Math.min(100, (n / maxValue) * 100) : 0;
  const colors = {
    iris: 'bg-iris-400',
    pulse: 'bg-pulse-400',
    profit: 'bg-profit-400',
    loss: 'bg-loss-400',
    caution: 'bg-caution-300',
  } as const;
  return (
    <div>
      <div className="flex items-baseline justify-between gap-3 text-xs">
        <span className="text-mist-300">{label}</span>
        <span className="tabular-nums font-medium text-mist-100">{display}</span>
      </div>
      <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-ink-800/70 neu-track">
        <div className={`h-full rounded-full ${colors[tone]}`} style={{ width: `${width}%` }} />
      </div>
    </div>
  );
}

function DailyMLSection({ section }: { section: LearningDailyML }) {
  const ready = isReady(section) && section.combinations_tested != null;
  const raw = section.raw_passing_count ?? 0;
  const corrected = section.corrected_passing_count ?? 0;
  const maxPasses = Math.max(raw, corrected, 1);
  return (
    <div data-testid="section-daily-ml">
      <Section
        title="Daily ML — raw vs corrected"
        hint="Stored model-comparison results: how many symbol × model tests pass before and after family-wide correction"
      >
        {!ready ? (
          <SectionEmpty testId="daily-ml" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1.35fr)_minmax(260px,0.65fr)]">
              <div className="panel grid grid-cols-3 gap-4 p-5">
                <Metric
                  label="Models / tests"
                  value={fmtNum(section.combinations_tested ?? section.tests, 0)}
                  sub="symbol × model combinations"
                />
                <Metric label="Raw passes" value={fmtNum(raw, 0)} tone={raw > 0 ? 'warn' : 'neutral'} sub="before correction" />
                <Metric label="Corrected passes" value={fmtNum(corrected, 0)} tone={corrected > 0 ? 'up' : 'neutral'} sub="after correction" />
              </div>
              <div
                className="panel p-5"
                role="img"
                aria-label={`Raw passes ${raw} versus corrected passes ${corrected}`}
                data-testid="daily-ml-bars"
              >
                <p className="eyebrow">Raw vs corrected</p>
                <div className="mt-4 flex flex-col gap-4">
                  <BarRow label="Raw passes" display={fmtNum(raw, 0)} value={raw} maxValue={maxPasses} tone="caution" />
                  <BarRow label="Corrected passes" display={fmtNum(corrected, 0)} value={corrected} maxValue={maxPasses} tone="profit" />
                </div>
              </div>
            </div>
            <div className="mt-4 rounded-xl border border-caution-300/30 bg-caution-300/[0.07] px-4 py-3" role="note">
              <p className="text-sm font-medium text-caution-200">
                {section.chance_note || `${raw} raw passes is about what chance produces`}
              </p>
              {section.survivorship_bias_warning && (
                <p className="mt-1 text-xs leading-relaxed text-mist-500">{section.survivorship_bias_warning}</p>
              )}
            </div>
          </>
        )}
      </Section>
    </div>
  );
}

function LeakageSection({ section }: { section: LearningLeakageDemo }) {
  const results = section.results || {};
  const preferred = ['honest_walk_forward', 'leak_random_shuffle', 'leak_future_feature'];
  const keys = [
    ...preferred.filter((k) => results[k]),
    ...Object.keys(results).filter((k) => !preferred.includes(k)),
  ];
  const ready = isReady(section) && keys.length > 0;
  return (
    <div data-testid="section-leakage-demo">
      <Section
        title="Leakage demo — what NOT to do"
        hint="Honest walk-forward accuracy next to deliberately leaky methods that inflate accuracy"
      >
        {!ready ? (
          <SectionEmpty testId="leakage-demo" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div
              className="mt-4 rounded-xl border border-loss-400/35 bg-loss-400/[0.08] px-4 py-3 text-sm leading-relaxed text-loss-200"
              role="note"
              data-testid="leakage-warning"
            >
              <span className="font-semibold">what NOT to do</span>
              {section.warning ? ` — ${section.warning}` : ': deliberately leaky methods inflate accuracy.'}
            </div>
            <div className="mt-4 grid gap-4 md:grid-cols-3" data-testid="leakage-bars">
              {keys.map((key) => {
                const row = results[key];
                const honest = key === 'honest_walk_forward';
                const acc = row.accuracy;
                const width = acc != null && Number.isFinite(acc) ? Math.max(0, Math.min(100, acc * 100)) : 0;
                return (
                  <div
                    key={key}
                    className={`panel p-4 ${honest ? 'border-profit-400/25' : 'border-loss-400/25'}`}
                    data-testid={`leakage-${key}`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <p className="text-sm font-semibold leading-snug text-mist-100">
                        {row.label || key}
                      </p>
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide ${
                          honest
                            ? 'border-profit-300/35 bg-profit-300/10 text-profit-300'
                            : 'border-loss-400/40 bg-loss-400/10 text-loss-300'
                        }`}
                      >
                        {honest ? 'honest baseline' : 'what NOT to do'}
                      </span>
                    </div>
                    <p className={`figure mt-4 text-3xl font-semibold ${honest ? 'text-profit-300' : 'text-loss-300'}`}>
                      {fmtPct(acc)}
                    </p>
                    <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-ink-800/70 neu-track">
                      <div
                        className={`h-full rounded-full ${honest ? 'bg-profit-400' : 'bg-loss-400'}`}
                        style={{ width: `${width}%` }}
                      />
                    </div>
                    {!honest && row.accuracy_inflation_vs_honest != null && (
                      <p className="mt-2 text-xs tabular-nums text-loss-200">
                        +{(row.accuracy_inflation_vs_honest * 100).toFixed(1)} pp vs honest
                      </p>
                    )}
                    <p className="mt-3 text-xs leading-relaxed text-mist-500">
                      {honest ? row.rule_followed : row.rule_broken}
                    </p>
                    {row.leaked_feature && (
                      <p className="mt-1.5 font-mono text-[11px] text-loss-300">
                        feature: {row.leaked_feature}
                      </p>
                    )}
                  </div>
                );
              })}
            </div>
            {section.artifact_takeaway && (
              <p className="mt-3 text-xs leading-relaxed text-mist-500">{section.artifact_takeaway}</p>
            )}
          </>
        )}
      </Section>
    </div>
  );
}

function IntradaySection({ section }: { section: LearningIntraday }) {
  const entries = Object.entries(section.by_model || {});
  const ready = isReady(section) && entries.length > 0;
  const maxAbs = Math.max(
    1,
    ...entries.flatMap(([, row]) => {
      const gross = row.gross_return_pct ?? row.mean_gross_return_pct;
      const net = row.net_return_pct ?? row.mean_return_pct;
      return [Math.abs(gross ?? 0), Math.abs(net ?? 0)];
    }),
  );
  const sample = section.sample;
  return (
    <div data-testid="section-intraday">
      <Section
        title="Intraday — gross vs net"
        hint="Per-model mean return before and after explicit brokerage, STT and slippage assumptions"
      >
        {!ready ? (
          <SectionEmpty testId="intraday" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-mist-500">
              <span>{section.evaluated_symbols ?? sample?.symbols ?? '—'} symbols evaluated</span>
              <span>{section.combinations_tested ?? '—'} combinations tested</span>
              {sample?.sessions != null && <span>{fmtSessions(sample.sessions)} sessions per symbol</span>}
              {sample?.bars_fetched != null && <span>{fmtNum(sample.bars_fetched, 0)} real 5m bars</span>}
            </div>
            <div className="mt-4 grid gap-4 xl:grid-cols-3" data-testid="intraday-bars">
              {entries.map(([name, row]) => {
                const gross = row.gross_return_pct ?? row.mean_gross_return_pct;
                const net = row.net_return_pct ?? row.mean_return_pct;
                const drag = row.cost_drag_pct ?? row.mean_cost_drag_pct;
                const netTone = (net ?? 0) < 0 ? 'loss' : 'profit';
                return (
                  <div key={name} className="panel p-4" data-testid={`intraday-model-${name}`}>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <div>
                        <p className="text-sm font-semibold text-mist-100">
                          {MODEL_LABELS[name] || name}
                        </p>
                        <p className="font-mono text-[11px] text-mist-500">{name}</p>
                      </div>
                      <p className="text-[11px] text-mist-500">
                        {row.symbols ?? '—'} symbols · {row.total_trades != null ? `${fmtNum(row.total_trades, 0)} trades` : '—'}
                      </p>
                    </div>
                    <div className="mt-4 flex flex-col gap-4">
                      <BarRow
                        label="Gross return"
                        display={fmtSignedPct(gross)}
                        value={gross}
                        maxValue={maxAbs}
                        tone="pulse"
                      />
                      <BarRow
                        label="Net return after costs"
                        display={fmtSignedPct(net)}
                        value={net}
                        maxValue={maxAbs}
                        tone={netTone}
                      />
                    </div>
                    <div className="mt-4 flex flex-wrap items-baseline justify-between gap-2 border-t border-mist-500/25 pt-3 text-xs">
                      <span className="text-mist-500">Cost drag</span>
                      <span className="tabular-nums font-semibold text-caution-200">
                        {fmtSignedPp(drag)}
                      </span>
                    </div>
                  </div>
                );
              })}
            </div>
            <p className="mt-3 text-xs leading-relaxed text-mist-500">
              Cost drag is shown in percentage points (pp). {section.message || 'Costs decide intraday outcomes.'}
            </p>
          </>
        )}
      </Section>
    </div>
  );
}

function TimeSection({ section }: { section: LearningProfile }) {
  const artifactOrder = section.stage_order?.length
    ? section.stage_order
    : Object.keys(section.stages || {});
  const stages = section.stages || {};
  const displayOrder = ['fetch', 'feature_build', 'training', 'walk_forward', 'evaluation'];
  const order = [
    ...displayOrder.filter((key) => stages[key]),
    ...artifactOrder.filter((key) => stages[key] && !displayOrder.includes(key)),
  ];
  const rows = order
    .map((key) => stages[key])
    .filter((s): s is NonNullable<typeof s> => !!s);
  const ready = isReady(section) && rows.length > 0;
  const maxTime = Math.max(
    1e-9,
    ...rows.map((s) => (typeof s.wall_time_seconds === 'number' && Number.isFinite(s.wall_time_seconds) ? Math.abs(s.wall_time_seconds) : 0)),
  );
  return (
    <div data-testid="section-where-time-goes">
      <Section
        title="Where the time goes"
        hint="Wall-clock stage timings from the saved pipeline profile"
      >
        {!ready ? (
          <SectionEmpty testId="where-time-goes" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-4 grid gap-4 xl:grid-cols-[minmax(0,1fr)_300px]">
              <div className="panel p-5" data-testid="stage-timings">
                <div className="flex flex-col gap-4">
                  {rows.map((stage) => {
                    const value = stage.wall_time_seconds;
                    const width =
                      typeof value === 'number' && Number.isFinite(value)
                        ? Math.max(0, Math.min(100, (Math.abs(value) / maxTime) * 100))
                        : 0;
                    return (
                      <div key={stage.key}>
                        <div className="flex flex-wrap items-baseline justify-between gap-2 text-xs">
                          <span className="font-medium text-mist-100">
                            {stage.label || stage.key}
                            <span className="ml-2 font-mono text-[10px] text-mist-600">{stage.key}</span>
                          </span>
                          <span className="tabular-nums font-semibold text-mist-200">
                            {fmtSeconds(value)}
                          </span>
                        </div>
                        <div className="mt-1.5 h-2.5 w-full overflow-hidden rounded-full bg-ink-800/70 neu-track">
                          <div
                            className={`h-full rounded-full ${stage.key === 'training' ? 'bg-iris-400' : 'bg-pulse-400/75'}`}
                            style={{ width: `${width}%` }}
                          />
                        </div>
                        <p className="mt-1 text-[11px] text-mist-500">
                          {stage.status || 'not_run'}
                          {stage.calls != null ? ` · ${fmtNum(stage.calls, 0)} calls` : ''}
                        </p>
                      </div>
                    );
                  })}
                </div>
              </div>
              <div className="panel p-5">
                <p className="eyebrow">Total wall time</p>
                <p className="figure mt-1.5 text-[26px] font-semibold text-mist-100">
                  {fmtSeconds(section.total_wall_time_seconds)}
                </p>
                <p className="mt-2 text-xs leading-relaxed text-mist-500">
                  {section.instrumented_stages_wall_time_seconds != null &&
                    `Instrumented stages: ${fmtSeconds(section.instrumented_stages_wall_time_seconds)}. `}
                  Timings vary by machine and load.
                </p>
                {section.generated_at && (
                  <p className="mt-3 text-[11px] text-mist-600">Profile written {section.generated_at.slice(0, 10)}</p>
                )}
              </div>
            </div>
          </>
        )}
      </Section>
    </div>
  );
}

function ScaleSection({ section }: { section: LearningScaleBenchmark }) {
  const rows = section.results || [];
  const methods = section.methods || {};
  const methodOrder = ['python_loop', 'pandas_vectorized', 'numpy_vectorized'];
  const methodKeys = [
    ...methodOrder.filter((m) => rows.some((r) => r.timings_seconds && m in (r.timings_seconds || {}))),
    ...Object.keys(methods).filter((m) => !methodOrder.includes(m)),
  ];
  const ready = isReady(section) && rows.length > 0 && methodKeys.length > 0;
  const positive = rows.flatMap((r) =>
    methodKeys
      .map((m) => r.timings_seconds?.[m])
      .filter((v): v is number => typeof v === 'number' && Number.isFinite(v) && v > 0),
  );
  const lo = Math.log10(Math.max(Math.min(...positive, 1), 1e-7));
  const hi = Math.log10(Math.max(...positive, 1e-6));
  const logSpan = Math.max(hi - lo, 1e-6);
  const logWidth = (value: number | null | undefined): number => {
    if (value == null || !Number.isFinite(value)) return 0;
    const safe = Math.max(value, 1e-7);
    return Math.max(1.5, Math.min(100, ((Math.log10(safe) - lo) / logSpan) * 100));
  };
  const colors: Record<string, string> = {
    python_loop: 'bg-caution-300',
    pandas_vectorized: 'bg-pulse-400',
    numpy_vectorized: 'bg-profit-400',
  };
  const legendColors: Record<string, string> = {
    python_loop: CHART_COLORS.sunflower,
    pandas_vectorized: CHART_COLORS.teal,
    numpy_vectorized: CHART_COLORS.positive,
  };
  return (
    <div data-testid="section-scale-benchmark">
      <Section
        title="Scale benchmark — Python, pandas, NumPy"
        hint="Synthetic row-count timing experiment on a log scale"
      >
        {!ready ? (
          <SectionEmpty testId="scale-benchmark" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-4 rounded-xl border border-iris-400/30 bg-iris-400/[0.07] px-4 py-3 text-xs leading-relaxed text-iris-200" role="note">
              <span className="font-semibold">Synthetic scale experiment only.</span>{' '}
              {section.warning || 'Rows are synthetic; timings measure implementation cost, not market results.'}
            </div>
            <div className="mt-4 panel p-5" data-testid="scale-log-chart" role="img" aria-label="Log-scale benchmark timings by row count">
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <p className="eyebrow">Timing by row count</p>
                <span className="text-[11px] text-mist-500">log scale — longer bar = slower</span>
              </div>
              <div className="mt-2">
                <ChartLegend
                  items={methodKeys.map((method) => ({
                    label: SCALE_METHOD_LABELS[method] || method,
                    color: legendColors[method] || CHART_COLORS.leaf,
                  }))}
                />
              </div>
              <div className="mt-4 flex flex-col gap-6">
                {rows.map((row) => (
                  <div key={row.rows}>
                    <p className="text-sm font-semibold tabular-nums text-mist-100">
                      {fmtRows(row.rows)} rows
                    </p>
                    <div className="mt-2 flex flex-col gap-2.5">
                      {methodKeys.map((method) => {
                        const timing = row.timings_seconds?.[method];
                        return (
                          <div key={method}>
                            <div className="flex items-baseline justify-between gap-3 text-xs">
                              <span className="text-mist-300">
                                {SCALE_METHOD_LABELS[method] || method}
                                <span className="ml-2 font-mono text-[10px] text-mist-600">{method}</span>
                              </span>
                              <span className="tabular-nums text-mist-200">{fmtSeconds(timing)}</span>
                            </div>
                            <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-ink-800/70 neu-track">
                              <div
                                className={`h-full rounded-full ${colors[method] || 'bg-iris-400'}`}
                                style={{ width: `${logWidth(timing)}%` }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ))}
              </div>
              <p className="mt-4 text-[11px] text-mist-500">
                Same feature calculation verified equal across methods:{' '}
                {rows.every((r) => r.verified_equal !== false) ? 'verified' : 'mismatch'}.
              </p>
            </div>
            {section.feature?.name && (
              <p className="mt-3 text-xs leading-relaxed text-mist-500">
                Feature: <span className="font-mono text-mist-300">{String(section.feature.name)}</span>
                {section.feature.formula ? ` — ${String(section.feature.formula)}` : ''}
              </p>
            )}
          </>
        )}
      </Section>
    </div>
  );
}

function PaperTrackSummary({ title, track }: { title: string; track?: LearningFrozenPaperTrack | null }) {
  if (!track) return null;
  return (
    <div className="rounded-xl border border-mist-500/30 bg-ink-850/60 p-4">
      <p className="eyebrow">{title}</p>
      <p className="mt-1 text-sm font-semibold text-mist-100">{track.label || title}</p>
      <p className={`figure mt-2 text-2xl font-semibold ${(track.return_pct ?? 0) >= 0 ? 'text-profit-300' : 'text-loss-300'}`}>
        {fmtSignedPct(track.return_pct)}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-mist-500">
        Value ₹{fmtNum(track.current_value)} on ₹{fmtNum(track.invested)} invested
        {track.symbol ? ` · ${track.symbol}` : ''}
      </p>
    </div>
  );
}

function FrozenSection({ section }: { section: LearningFrozenForward }) {
  const ready = isReady(section) && !!section.frozen_on && !!section.status_label;
  const paper = section.paper;
  const awaiting = section.awaiting_symbols || [];
  const evaluated = section.evaluated_symbols || [];
  return (
    <div data-testid="section-frozen-forward-test">
      <Section
        title="Frozen forward test"
        hint="Saved models evaluated only on stored sessions after the freeze date; paper portfolio compared with Nifty when data exists"
      >
        {!ready ? (
          <SectionEmpty testId="frozen-forward-test" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-4 panel p-5" data-testid="frozen-label-panel">
              <div className="flex flex-wrap items-baseline justify-between gap-3">
                <div>
                  <p className="eyebrow">Out-of-sample status</p>
                  <p role="status" className="mt-1 text-lg font-semibold tracking-tight text-mist-100">
                    {section.status_label}
                  </p>
                </div>
                <span className="rounded-full border border-iris-400/35 bg-iris-400/10 px-2.5 py-1 text-[11px] font-medium text-iris-300">
                  {section.models_frozen ?? '—'} frozen models
                </span>
              </div>
              <p className="mt-3 text-xs leading-relaxed text-mist-500">
                {section.evaluation_rule}
                {section.horizon_days != null ? ` Horizon: ${section.horizon_days} trading sessions.` : ''}
                {section.transaction_cost_pct != null ? ` Cost assumption: ${section.transaction_cost_pct}% per active trade.` : ''}
              </p>
              {evaluated.length > 0 ? (
                <div className="mt-4">
                  <TableWrap>
                    <table className="w-full min-w-[640px] border-collapse text-left text-sm">
                      <thead>
                        <tr className="border-b border-mist-500/30 text-[11px] uppercase tracking-wider text-mist-500">
                          <th className="px-3 py-2 font-medium">Symbol</th>
                          <th className="px-3 py-2 font-medium">Model</th>
                          <th className="px-3 py-2 text-right font-medium">Predictions</th>
                          <th className="px-3 py-2 text-right font-medium">OOS accuracy</th>
                          <th className="px-3 py-2 text-right font-medium">Net return</th>
                        </tr>
                      </thead>
                      <tbody>
                        {evaluated.map((row) => (
                          <tr key={row.symbol} className="border-b border-mist-500/15 last:border-0">
                            <td className="px-3 py-2.5 font-medium text-mist-100">{row.symbol}</td>
                            <td className="px-3 py-2.5 text-mist-300">{row.model ?? '—'}</td>
                            <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">{row.predictions ?? 0}</td>
                            <td className="px-3 py-2.5 text-right tabular-nums text-mist-300">{fmtPct(row.oos_accuracy)}</td>
                            <td className="px-3 py-2.5 text-right tabular-nums text-mist-100">{fmtSignedPct(row.net_return_pct)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </TableWrap>
                </div>
              ) : (
                <p className="mt-3 text-xs leading-relaxed text-mist-500">
                  No realized post-freeze forward outcomes yet
                  {awaiting.length > 0 ? ` — ${awaiting.length} symbols awaiting data after the freeze date` : ''}.
                  Pre-freeze rows are never counted as forward-test results.
                </p>
              )}
            </div>

            <div className="mt-4" data-testid="frozen-paper-result">
              <h3 className="text-sm font-semibold text-mist-100">Current paper result vs Nifty benchmark</h3>
              {!paper || paper.available === false ? (
                <div className="mt-3">
                  <SectionEmpty testId="frozen-paper" />
                  {paper?.detail && <p className="mt-2 text-xs text-mist-500">{paper.detail}</p>}
                </div>
              ) : (
                <>
                  <div className="mt-3 grid gap-4 md:grid-cols-2">
                    <PaperTrackSummary title="Nifty benchmark" track={paper.benchmark} />
                    <PaperTrackSummary title="Paper portfolio" track={paper.picks} />
                  </div>
                  {paper.summary_line && (
                    <p className="mt-3 text-xs leading-relaxed text-mist-400">{paper.summary_line}</p>
                  )}
                  <p className="mt-1 text-[11px] text-mist-600">
                    As of {paper.as_of_date || '—'}
                    {paper.benchmark_symbol ? ` · Benchmark proxy ${paper.benchmark_symbol}` : ''}
                  </p>
                </>
              )}
            </div>
          </>
        )}
      </Section>
    </div>
  );
}

function LimitsSection({
  section,
  explainability,
}: {
  section: LearningLimits;
  explainability?: MLExplainability;
}) {
  const ready = isReady(section);
  const sample = section.small_intraday_sample;
  const yahoo = section.yahoo_source;
  const explainNote = section.explainability;
  const chosen = explainability?.chosen_model || explainability?.best_model || explainNote?.chosen_model;
  const topFeature =
    chosen && explainability?.models?.[chosen]?.feature_importances?.[0]
      ? explainability.models[chosen].feature_importances[0]
      : null;
  return (
    <div data-testid="section-limits">
      <Section title="Limits" hint="What could make these results look better or more certain than they are">
        {!ready ? (
          <SectionEmpty testId="limits" />
        ) : (
          <>
            <Takeaway>{section.takeaway}</Takeaway>
            <div className="mt-4 grid gap-4 lg:grid-cols-3" data-testid="limits-grid">
              <div className="panel border-caution-300/25 p-4">
                <p className="eyebrow">Survivorship bias</p>
                {section.survivorship_bias_warning || section.survivorship_warning ? (
                  <p className="mt-2 text-sm leading-relaxed text-caution-200">
                    {section.survivorship_bias_warning || section.survivorship_warning}
                  </p>
                ) : (
                  <p className="mt-2 text-sm text-mist-500">not generated yet</p>
                )}
              </div>
              <div className="panel border-caution-300/25 p-4">
                <p className="eyebrow">Small intraday sample</p>
                {isReady(sample) ? (
                  <>
                    <p className="mt-2 text-sm leading-relaxed text-mist-200">
                      {sample?.symbols ?? '—'} symbols · {fmtSessions(sample?.sessions)} sessions per symbol
                    </p>
                    {sample?.bars_fetched != null && (
                      <p className="mt-1 text-xs text-mist-500">{fmtNum(sample.bars_fetched, 0)} bars stored for this sample.</p>
                    )}
                  </>
                ) : (
                  <p className="mt-2 text-sm text-mist-500">not generated yet</p>
                )}
              </div>
              <div className="panel border-caution-300/25 p-4">
                <p className="eyebrow">Unofficial data source</p>
                {isReady(yahoo) ? (
                  <>
                    <p className="mt-2 text-sm leading-relaxed text-mist-200">
                      {String(yahoo?.name || 'Yahoo').replace(/^./, (c) => c.toUpperCase())} is an
                      unofficial data source.
                    </p>
                    <p className="mt-1 text-xs leading-relaxed text-mist-500">
                      {yahoo?.note || 'Bars can be delayed, limited, incomplete or revised.'}
                      {yahoo?.limit_note ? ` ${yahoo.limit_note}` : ''}
                    </p>
                  </>
                ) : (
                  <p className="mt-2 text-sm text-mist-500">not generated yet</p>
                )}
              </div>
            </div>
            <div className="panel mt-4 p-4" data-testid="explainability-limit">
              <p className="eyebrow">Explainability caveat — importance is not causation</p>
              {isReady(explainNote) ? (
                <>
                  <p className="mt-2 text-sm leading-relaxed text-mist-300">
                    {explainNote?.importance_is_not_causation ||
                      'Feature importance describes this fitted model on one held-out fold; it is not a causal claim.'}
                  </p>
                  <p className="mt-2 text-xs text-mist-500">
                    {explainNote?.symbol ? `Symbol ${explainNote.symbol}` : 'Chosen symbol'}
                    {chosen ? ` · model ${chosen}` : ''}
                    {topFeature ? ` · top feature ${topFeature.feature} (${fmtNum(topFeature.importance_mean * 100, 2)} pp accuracy drop)` : ''}
                  </p>
                </>
              ) : (
                <p className="mt-2 text-sm text-mist-500">not generated yet</p>
              )}
            </div>
          </>
        )}
      </Section>
    </div>
  );
}

function ChangeMindBox({ items }: { items?: string[] }) {
  const list = items && items.length ? items : DEFAULT_CHANGE_MIND;
  return (
    <div
      className="panel change-mind-box border-iris-400/30 bg-iris-400/[0.05] p-5"
      data-testid="change-my-mind"
    >
      <p className="eyebrow">Decision rule</p>
      <h2 className="mt-1 text-lg font-semibold tracking-tight text-mist-100">What would change my mind</h2>
      <p className="mt-1.5 text-sm leading-relaxed text-mist-500">
        Treat an ML edge as real only when all three are true:
      </p>
      <ul className="mt-3 flex flex-col gap-2">
        {list.map((item) => (
          <li key={item} className="flex gap-2.5 text-sm leading-relaxed text-mist-200">
            <span className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full bg-iris-300" aria-hidden />
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Pure view of the learning summary payload — exported for SSR/vitest coverage. */
export function LearningDashboardBody({ payload }: { payload: LearningSummaryResponse }) {
  const profile = payload.pipeline_profile || payload.where_time_goes;
  return (
    <div className="flex flex-col gap-7" data-testid="learning-dashboard-body">
      {payload.demo && (
        <div className="genz-demo-banner rounded-xl border border-lavender-400/50 bg-lavender-200/55 px-4 py-3 text-sm text-lavender-700" role="note">
          <span className="font-bold tracking-wide">DEMO MODE</span> — every value below is a flagged synthetic fixture, not real analysis or market results.
        </div>
      )}
      <div className="genz-note">
        <DataNote>{LEARNING_DISCLAIMER}</DataNote>
      </div>

      <div className="grid gap-5 xl:grid-cols-[minmax(0,0.88fr)_minmax(0,1.12fr)]" data-testid="learning-hero">
        <LearningVibeCheck payload={payload} />
        <LearningChat payload={payload} />
      </div>

      <DailyMLSection section={payload.daily_ml} />
      <LeakageSection section={payload.leakage_demo} />
      <IntradaySection section={payload.intraday} />
      <TimeSection section={profile} />
      <ScaleSection section={payload.scale_benchmark} />
      <FrozenSection section={payload.frozen_forward_test} />
      <LimitsSection section={payload.limits} explainability={payload.explainability} />

      <ChangeMindBox items={payload.what_would_change_my_mind} />
      {payload.data_policy && (
        <div className="genz-note">
          <DataNote>{payload.data_policy}</DataNote>
        </div>
      )}
    </div>
  );
}

/** Pure state view: skeleton while loading, retryable error, and loaded body. */
export function LearningDashboardView({
  data,
  error,
  loading,
  retry,
}: {
  data: LearningSummaryResponse | null;
  error: string | null;
  loading: boolean;
  retry: () => void;
}) {
  return (
    <div className="learning-vibe flex flex-col gap-7">
      <PageHeader
        eyebrow="Learning dashboard ✦ receipts only"
        title="Learning dashboard"
        lede="The plain-language, artifact-only recap of the saved ML research: what passed, what leaked, what costs did, where the time went, and what is still frozen. Zero cap, zero live refetch, zero orders."
        actions={
          <Button variant="ghost" className="neu-btn" onClick={retry} aria-label="Refresh learning dashboard">
            <Icon.refresh /> Refresh
          </Button>
        }
      />
      {loading && !data && (
        <div className="flex flex-col gap-6" data-testid="learning-skeleton">
          <Spinner label="Loading learning summary…" />
          <SkeletonRows rows={8} />
        </div>
      )}
      {error && <ErrorState message={error} onRetry={retry} />}
      {data && <LearningDashboardBody payload={data} />}
    </div>
  );
}

export function LearningDashboard() {
  const { data, error, loading, retry } = useFetch(() => ds.learningSummary(), []);
  return <LearningDashboardView data={data} error={error} loading={loading} retry={retry} />;
}
