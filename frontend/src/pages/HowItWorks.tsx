import { ds } from '../api/source';
import type {
  ExplainabilityExample,
  FeatureImportance,
  HowItWorksResponse,
  LeakageDemoResult,
  PipelineStageProfile,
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

const STAGE_LABELS: Record<string, string> = {
  fetch: 'Fetch / load inputs',
  feature_build: 'Feature build & labels',
  walk_forward: 'Walk-forward splits',
  training: 'Model training (folds)',
  evaluation: 'OOS evaluation & baselines',
};
const STAGE_ORDER = ['fetch', 'feature_build', 'walk_forward', 'training', 'evaluation'];
const LEAKAGE_ORDER = ['honest_walk_forward', 'leak_random_shuffle', 'leak_future_feature'];

function fmtSeconds(value: number | null | undefined): string {
  if (value == null || !Number.isFinite(value)) return '—';
  if (value >= 1) return `${value.toFixed(2)} s`;
  return `${(value * 1000).toFixed(1)} ms`;
}

function fmtMaybePct(value: number | null | undefined, digits = 1): string {
  if (value == null || !Number.isFinite(value)) return '—';
  return `${(value * 100).toFixed(digits)}%`;
}

function fmtMemory(stage: PipelineStageProfile): string {
  const mem = stage.memory;
  if (!mem) return '—';
  const parts: string[] = [];
  if (mem.process_max_rss_mb != null) parts.push(`RSS ${fmtNum(mem.process_max_rss_mb, 1)} MB`);
  if (mem.tracemalloc_peak_mb != null && mem.tracemalloc_peak_mb > 0) {
    parts.push(`Python peak ${fmtNum(mem.tracemalloc_peak_mb, 1)} MB`);
  }
  if (mem.tracemalloc_increment_mb != null && mem.tracemalloc_increment_mb > 0) {
    parts.push(`alloc +${fmtNum(mem.tracemalloc_increment_mb, 1)} MB`);
  }
  return parts.length ? parts.join(' · ') : '—';
}

function fmtRowCounts(stage: PipelineStageProfile): string {
  const counts = stage.row_counts || {};
  const entries = Object.entries(counts);
  const prefix = `in ${fmtNum(stage.rows_in ?? 0, 0)} → out ${fmtNum(stage.rows_out ?? 0, 0)}`;
  if (!entries.length) return prefix;
  return `${prefix} (${entries.map(([k, v]) => `${k}=${fmtNum(v, 0)}`).join(', ')})`;
}

function ProfileView({ profile }: { profile: HowItWorksResponse['pipeline_profile'] }) {
  if (!profile || profile.available === false) {
    return (
      <DataNote>
        {profile?.message ||
          'Pipeline profile not generated yet — run `python -m src.ml.pipeline --report`.'}
      </DataNote>
    );
  }
  const order = profile.stage_order?.length ? profile.stage_order : STAGE_ORDER;
  const stages = profile.stages || {};
  return (
    <div className="flex flex-col gap-4" data-testid="pipeline-profile">
      {profile.demo && (
        <p className="border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
          DEMO fixture — synthetic illustrative timings and memory values only; not measured results.
        </p>
      )}
      <div className="panel grid grid-cols-2 gap-6 p-5 xl:grid-cols-4">
        <Metric label="Total wall time" value={fmtSeconds(profile.total_wall_time_seconds)} sub="entire instrumented run" />
        <Metric
          label="Instrumented stages"
          value={fmtSeconds(profile.instrumented_stages_wall_time_seconds)}
          sub="sum of the five non-overlapping phases"
        />
        <Metric
          label="Python"
          value={profile.environment?.python ? String(profile.environment.python) : '—'}
          sub={profile.environment?.platform ? String(profile.environment.platform) : undefined}
        />
        <Metric
          label="Profile written"
          value={profile.generated_at ? profile.generated_at.slice(0, 10) : '—'}
          sub={profile.generated_at ? profile.generated_at.slice(11, 19) + ' UTC' : undefined}
        />
      </div>
      <TableWrap>
        <table className="w-full min-w-[860px] border-collapse text-left text-sm" data-testid="pipeline-profile-table">
          <thead>
            <tr className="border-b border-white/[0.07] text-[11px] uppercase tracking-wider text-mist-500">
              <th className="px-4 py-2.5 font-medium">Stage</th>
              <th className="px-4 py-2.5 font-medium">Status / calls</th>
              <th className="px-4 py-2.5 text-right font-medium">Wall time</th>
              <th className="px-4 py-2.5 font-medium">Row counts</th>
              <th className="px-4 py-2.5 font-medium">Memory use</th>
            </tr>
          </thead>
          <tbody>
            {order.map((key) => {
              const stage = stages[key] || { status: 'not_run' };
              const measured = stage.status === 'measured';
              const ops = Object.keys(stage.operations || {});
              return (
                <tr key={key} className="border-b border-white/[0.04] align-top last:border-0">
                  <td className="px-4 py-3 font-medium text-mist-100">{STAGE_LABELS[key] || key}</td>
                  <td className="px-4 py-3 text-xs text-mist-400">
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
                        measured
                          ? 'border-profit-300/35 bg-profit-300/10 text-profit-300'
                          : 'border-caution-300/35 bg-caution-300/10 text-caution-200'
                      }`}
                    >
                      {measured ? 'measured' : 'not run'}
                    </span>
                    <span className="ml-2 tabular-nums">{stage.calls ?? 0} calls</span>
                    {ops.length > 0 && (
                      <span className="mt-1 block text-[11px] text-mist-500">ops: {ops.join(', ')}</span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-mist-100">
                    {fmtSeconds(stage.wall_time_seconds)}
                  </td>
                  <td className="px-4 py-3 text-xs leading-relaxed text-mist-400">{fmtRowCounts(stage)}</td>
                  <td className="px-4 py-3 text-xs leading-relaxed text-mist-400">{fmtMemory(stage)}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableWrap>
      {(profile.disclaimer || profile.measurement) && (
        <DataNote>
          {profile.disclaimer}
          {profile.measurement?.wall_clock ? ` Wall clock: ${profile.measurement.wall_clock}` : ''}
          {profile.measurement?.memory ? ` Memory: ${profile.measurement.memory}` : ''}
        </DataNote>
      )}
    </div>
  );
}

function ExampleCard({ example, symbol }: { example: ExplainabilityExample; symbol: string }) {
  return (
    <div className="panel p-4" data-testid="explainability-example">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-sm font-semibold text-mist-100">{example.date}</p>
        <span
          className={`rounded-full border px-2 py-0.5 text-[10px] font-medium ${
            example.correct
              ? 'border-profit-300/35 bg-profit-300/10 text-profit-300'
              : 'border-loss-400/35 bg-loss-400/10 text-loss-300'
          }`}
        >
          {example.correct ? 'correct' : 'missed'}
        </span>
      </div>
      <p className="mt-1.5 text-xs leading-relaxed text-mist-400">
        {symbol} prediction: <span className="text-mist-100">{example.predicted_label === 1 ? 'outperform (1)' : 'not outperform (0)'}</span>
        {' · '}actual: <span className="text-mist-100">{example.actual_label === 1 ? 'outperform (1)' : 'not outperform (0)'}</span>
        {example.predicted_probability != null && (
          <> · probability {fmtMaybePct(example.predicted_probability)}</>
        )}
      </p>
      {example.selection_reason && (
        <p className="mt-1 text-[11px] text-mist-500">Selected as: {example.selection_reason}</p>
      )}
      <p className="mt-3 text-xs text-mist-500">{example.driving_features_basis}</p>
      <ul className="mt-2 space-y-1.5">
        {example.driving_features.map((f) => (
          <li key={f.feature} className="rounded-lg border border-white/[0.05] bg-white/[0.015] px-2.5 py-1.5 text-xs">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className="font-medium text-mist-100">{f.feature}</span>
              <span className="tabular-nums text-mist-300">
                value {f.value != null ? fmtNum(f.value, 4) : '—'}
                {f.z_score != null ? ` · z=${fmtNum(f.z_score, 2)}` : ''}
                {f.log_odds_contribution != null ? ` · log-odds ${fmtNum(f.log_odds_contribution, 2)}` : ''}
              </span>
            </div>
            {f.description && <p className="mt-0.5 text-[11px] text-mist-500">{f.description}</p>}
          </li>
        ))}
      </ul>
    </div>
  );
}

function ExplainabilityView({ explain }: { explain: HowItWorksResponse['explainability'] }) {
  if (!explain || explain.available === false || explain.status !== 'ok') {
    return (
      <DataNote>
        {explain?.message ||
          'Feature explainability not generated yet — run `python -m src.ml.explainability`.'}
      </DataNote>
    );
  }
  const models = Object.entries(explain.models || {});
  const features = explain.feature_list || [];
  return (
    <div className="flex flex-col gap-5" data-testid="explainability">
      {explain.demo && (
        <p className="border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
          DEMO fixture — synthetic illustrative feature values and predictions only.
        </p>
      )}
      <div className="panel p-5">
        <div className="flex flex-wrap items-baseline justify-between gap-3">
          <div>
            <p className="eyebrow">Chosen symbol</p>
            <h3 className="mt-1 text-lg font-semibold text-mist-100">
              {explain.symbol} <span className="text-sm font-normal text-mist-500">({explain.exchange})</span>
            </h3>
          </div>
          <p className="text-xs text-mist-500">
            chosen model: <span className="font-medium text-mist-200">{explain.chosen_model || explain.best_model || '—'}</span>
            {' · '}held-out accuracy {fmtMaybePct(explain.chosen_model_metrics?.test_accuracy)}
            {' · '}test rows {explain.chosen_model_metrics?.test_rows ?? '—'}
          </p>
        </div>
        {explain.fold && (
          <p className="mt-2 text-xs leading-relaxed text-mist-500">
            Last chronological purged fold: train {explain.fold.train_start_date} → {explain.fold.train_end_date}
            {' '}({explain.fold.train_rows ?? '—'} rows), gap {explain.fold.gap_rows ?? '—'} rows, held-out test{' '}
            {explain.fold.test_start_date} → {explain.fold.test_end_date} ({explain.fold.test_rows ?? '—'} rows),
            horizon {explain.fold.horizon_days ?? '—'} sessions.
          </p>
        )}
        {explain.methodology && <p className="mt-2 text-xs leading-relaxed text-mist-500">{explain.methodology}</p>}
      </div>

      <div className="panel border-caution-300/25 p-4" data-testid="importance-causation-note" role="note">
        <p className="text-sm leading-relaxed text-caution-200">
          {explain.importance_is_not_causation ||
            'Feature importance is not causation: it only describes how this fitted model used a feature on held-out data.'}
        </p>
      </div>

      <Section title="Feature list" hint="Trailing-only inputs; each value uses bars at or before its row date">
        <div className="panel p-4">
          <ul className="grid gap-x-6 gap-y-2 md:grid-cols-2" data-testid="feature-list">
            {features.map((f) => (
              <li key={f.name} className="text-xs leading-relaxed">
                <span className="font-mono text-[11px] text-iris-300">{f.name}</span>
                <span className="text-mist-500"> — {f.description}</span>
              </li>
            ))}
          </ul>
        </div>
      </Section>

      <Section
        title="Feature importances by model"
        hint="Permutation importance: mean drop in held-out accuracy when one feature is shuffled (5 repeats), in percentage points (pp)"
      >
        <div className="grid gap-4 xl:grid-cols-3" data-testid="feature-importances">
          {models.map(([name, model]) => (
            <div key={name} className="panel p-4">
              <div className="flex items-baseline justify-between gap-2">
                <h3 className="text-sm font-semibold text-mist-100">{name}</h3>
                <span className="text-xs tabular-nums text-mist-400">
                  acc {fmtMaybePct(model.test_accuracy)}
                </span>
              </div>
              <p className="mt-1 text-[11px] text-mist-500">
                {model.method || 'permutation_importance'} · {model.test_rows ?? '—'} held-out rows
              </p>
              <ul className="mt-3 space-y-1.5">
                {(model.feature_importances || []).map((f: FeatureImportance) => (
                  <li key={f.feature} className="flex items-baseline justify-between gap-2 text-xs">
                    <span className="truncate font-mono text-[11px] text-mist-300" title={f.description}>
                      {f.rank ? `${f.rank}. ` : ''}{f.feature}
                    </span>
                    <span className="shrink-0 tabular-nums text-mist-400">
                      {(f.importance_mean * 100).toFixed(2)} pp
                      {f.importance_std != null ? ` ± ${(f.importance_std * 100).toFixed(2)}` : ''}
                    </span>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </Section>

      <Section
        title="Example held-out predictions"
        hint="A few test-fold rows with the feature values that drove the chosen model's prediction"
      >
        {(explain.examples || []).length === 0 ? (
          <DataNote>No held-out examples are available for this symbol.</DataNote>
        ) : (
          <div className="grid gap-4 xl:grid-cols-3">
            {explain.examples!.map((ex) => (
              <ExampleCard key={`${ex.date}-${ex.row_index ?? ''}-${ex.predicted_label}`} example={ex} symbol={explain.symbol || ''} />
            ))}
          </div>
        )}
      </Section>
      {explain.disclaimer && <DataNote>{explain.disclaimer}</DataNote>}
    </div>
  );
}

function LeakageView({ leakage }: { leakage: HowItWorksResponse['leakage_demo'] }) {
  if (!leakage || leakage.available === false || leakage.status !== 'ok') {
    return (
      <DataNote>
        {leakage?.message ||
          'Leakage demonstration not generated yet — run `python -m src.ml.leakage_demo`.'}
      </DataNote>
    );
  }
  const results = leakage.results || {};
  const keys = [...LEAKAGE_ORDER.filter((k) => results[k]), ...Object.keys(results).filter((k) => !LEAKAGE_ORDER.includes(k))];
  return (
    <div className="flex flex-col gap-4" data-testid="leakage-demo">
      <div
        className="rounded-xl border border-loss-400/35 bg-loss-400/[0.08] px-4 py-3 text-sm leading-relaxed text-loss-200"
        role="note"
        data-testid="leakage-warning"
      >
        <span className="font-semibold">{leakage.warning || 'DEMONSTRATION ONLY — WHAT NOT TO DO: deliberately leaky methods inflate accuracy.'}</span>
      </div>
      {leakage.demo && (
        <p className="border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
          DEMO fixture — synthetic illustrative accuracy numbers only.
        </p>
      )}
      <TableWrap>
        <table className="w-full min-w-[760px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-white/[0.07] text-[11px] uppercase tracking-wider text-mist-500">
              <th className="px-4 py-2.5 font-medium">Method</th>
              <th className="px-4 py-2.5 font-medium">Rule followed / broken</th>
              <th className="px-4 py-2.5 text-right font-medium">Accuracy</th>
              <th className="px-4 py-2.5 text-right font-medium">vs honest</th>
            </tr>
          </thead>
          <tbody>
            {keys.map((key) => {
              const row: LeakageDemoResult = results[key];
              const isHonest = key === 'honest_walk_forward';
              return (
                <tr key={key} className="border-b border-white/[0.04] align-top last:border-0">
                  <td className="px-4 py-3 font-medium text-mist-100">
                    {row.label || key}
                    {!isHonest && (
                      <span className="mt-1 block text-[10px] font-bold uppercase tracking-wide text-loss-300">
                        leaky demo — do not use
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs leading-relaxed text-mist-400">
                    {isHonest ? row.rule_followed : row.rule_broken}
                    {row.leaked_feature && (
                      <span className="mt-1 block font-mono text-[11px] text-loss-300">feature: {row.leaked_feature}</span>
                    )}
                  </td>
                  <td className={`px-4 py-3 text-right font-semibold tabular-nums ${isHonest ? 'text-profit-300' : 'text-loss-200'}`}>
                    {fmtMaybePct(row.accuracy)}
                  </td>
                  <td className="px-4 py-3 text-right tabular-nums text-mist-300">
                    {isHonest
                      ? 'baseline'
                      : row.accuracy_inflation_vs_honest != null
                        ? `${row.accuracy_inflation_vs_honest >= 0 ? '+' : ''}${(row.accuracy_inflation_vs_honest * 100).toFixed(1)} pp`
                        : '—'}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </TableWrap>
      {leakage.takeaway && <p className="text-xs leading-relaxed text-mist-400">{leakage.takeaway}</p>}
    </div>
  );
}

function BenchmarkView({ benchmark }: { benchmark: HowItWorksResponse['scale_benchmark'] }) {
  if (!benchmark || benchmark.available === false || benchmark.status !== 'ok') {
    return (
      <DataNote>
        {benchmark?.message ||
          'Scale benchmark not generated yet — run `python -m src.ml.scale_benchmark`.'}
      </DataNote>
    );
  }
  const rows = benchmark.results || [];
  const methods = benchmark.methods || {};
  const methodKeys = ['python_loop', 'pandas_vectorized', 'numpy_vectorized'].filter(
    (m) => rows.some((r) => r.timings_seconds && m in r.timings_seconds),
  );
  return (
    <div className="flex flex-col gap-4" data-testid="scale-benchmark">
      <div
        className="rounded-xl border border-iris-400/30 bg-iris-400/[0.08] px-4 py-3 text-xs leading-relaxed text-iris-200"
        role="note"
      >
        <span className="font-semibold">Synthetic scale experiment only.</span>{' '}
        {benchmark.warning || 'Rows are synthetic; timings measure implementation cost, not market results.'}
      </div>
      {benchmark.demo && (
        <p className="border-l-2 border-pulse-400/50 pl-3 text-xs text-pulse-300">
          DEMO fixture — synthetic illustrative timings only; not measured results.
        </p>
      )}
      <TableWrap>
        <table className="w-full min-w-[680px] border-collapse text-left text-sm">
          <thead>
            <tr className="border-b border-white/[0.07] text-[11px] uppercase tracking-wider text-mist-500">
              <th className="px-4 py-2.5 font-medium">Rows</th>
              {methodKeys.map((m) => (
                <th key={m} className="px-4 py-2.5 text-right font-medium">{m}</th>
              ))}
              <th className="px-4 py-2.5 text-right font-medium">Outputs equal</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => (
              <tr key={row.rows} className="border-b border-white/[0.04] last:border-0">
                <td className="px-4 py-3 tabular-nums font-medium text-mist-100">{fmtNum(row.rows, 0)}</td>
                {methodKeys.map((m) => (
                  <td key={m} className="px-4 py-3 text-right tabular-nums text-mist-300">
                    {fmtSeconds(row.timings_seconds?.[m])}
                  </td>
                ))}
                <td className="px-4 py-3 text-right text-xs text-mist-300">
                  {row.verified_equal === false ? 'mismatch' : 'verified'}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </TableWrap>
      <div className="grid gap-2 text-xs leading-relaxed text-mist-500 md:grid-cols-3">
        {Object.entries(methods).map(([m, desc]) => (
          <p key={m}><span className="font-mono text-[11px] text-mist-300">{m}</span>: {desc}</p>
        ))}
      </div>
      {benchmark.feature && (
        <p className="text-xs leading-relaxed text-mist-500">
          Feature: <span className="font-mono text-mist-300">{String(benchmark.feature.name || 'sma20_dist')}</span>
          {benchmark.feature.formula ? ` — ${String(benchmark.feature.formula)}` : ''}
        </p>
      )}
    </div>
  );
}

/** Pure view of the educational payload — exported for SSR/vitest coverage. */
export function HowItWorksBody({ payload }: { payload: HowItWorksResponse }) {
  return (
    <div className="flex flex-col gap-7">
      {payload.demo && (
        <div className="rounded-xl border border-fuchsia-400/35 bg-fuchsia-500/[0.08] px-4 py-3 text-sm text-fuchsia-100" role="note">
          <span className="font-bold tracking-wide">DEMO MODE</span> — every timing, feature value and accuracy below is a synthetic fixture, not real observed results.
        </div>
      )}
      <DataNote>{payload.disclaimer}</DataNote>

      <Section
        title="Pipeline profile"
        hint="Wall-clock time, row counts and memory use per research pipeline stage (written to reports/pipeline_profile.json)"
      >
        <ProfileView profile={payload.pipeline_profile} />
      </Section>

      <Section
        title="Feature explainability — one chosen symbol"
        hint="Trailing features, per-model permutation importances on a held-out fold, and example predictions with their feature values"
      >
        <ExplainabilityView explain={payload.explainability} />
      </Section>

      <Section
        title="Leakage demonstration — WHAT NOT TO DO"
        hint="A deliberately broken random shuffle and a future-data feature next to the honest walk-forward result"
      >
        <LeakageView leakage={payload.leakage_demo} />
      </Section>

      <Section
        title="Scale experiment"
        hint="The same trailing feature calculation in Python, pandas and NumPy over increasing synthetic row counts"
      >
        <BenchmarkView benchmark={payload.scale_benchmark} />
      </Section>

      <Section
        title="Learning guide"
        hint="Plain-language walkthrough of every stage, with the code file to read next (details in README)"
      >
        {(payload.learning_guide || []).length === 0 ? (
          <DataNote>Learning guide entries are not available in this payload.</DataNote>
        ) : (
          <div className="grid gap-3 md:grid-cols-2" data-testid="learning-guide">
            {payload.learning_guide!.map((stage) => (
              <div key={stage.key} className="panel p-4">
                <h3 className="text-sm font-semibold text-mist-100">{stage.title}</h3>
                <p className="mt-2 text-xs leading-relaxed text-mist-400">{stage.what_happens}</p>
                <p className="mt-2 font-mono text-[11px] text-iris-300">{stage.code_file}</p>
              </div>
            ))}
          </div>
        )}
      </Section>

      <DataNote>
        An additive 5-minute intraday research track now stores completed session bars in local,
        gitignored Parquet (not SQLite) and reports its own timings/results in the README;
        it is research/analysis only — no broker, no orders, no live-trading code.
      </DataNote>
    </div>
  );
}

export function HowItWorks() {
  const { data, error, loading, retry } = useFetch(() => ds.howItWorks(), []);

  return (
    <div className="flex flex-col gap-7">
      <PageHeader
        eyebrow="Learning guide"
        title="How it works"
        lede="How the research pipeline gathers data, builds trailing features, trains models inside purged walk-forward folds, tests for false positives, freezes models, and measures its own engineering cost."
        actions={
          <Button variant="ghost" onClick={retry} aria-label="Refresh how it works">
            <Icon.refresh /> Refresh
          </Button>
        }
      />
      {loading && !data && (
        <div className="flex flex-col gap-6">
          <Spinner label="Loading pipeline profile and learning artifacts…" />
          <SkeletonRows rows={6} />
        </div>
      )}
      {error && <ErrorState message={error} onRetry={retry} />}
      {data && <HowItWorksBody payload={data} />}
    </div>
  );
}
