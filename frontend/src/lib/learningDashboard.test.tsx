import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { demo } from '../api/demo';
import type { LearningSummaryResponse } from '../api/types';
import {
  DEFAULT_CHANGE_MIND,
  LEARNING_DISCLAIMER,
  LearningDashboardBody,
  LearningDashboardView,
} from '../pages/LearningDashboard';

const MISSING = {
  available: false,
  status: 'not generated yet',
  message: 'not generated yet',
};

function allMissing(base: LearningSummaryResponse): LearningSummaryResponse {
  return {
    ...base,
    available: false,
    demo: false,
    daily_ml: { ...MISSING },
    leakage_demo: { ...MISSING },
    intraday: { ...MISSING },
    pipeline_profile: { ...MISSING },
    where_time_goes: { ...MISSING },
    scale_benchmark: { ...MISSING },
    frozen_forward_test: { ...MISSING },
    limits: { ...MISSING },
    explainability: undefined,
  };
}

describe('Learning dashboard view', () => {
  it('demo fixture is flagged and contains every section payload', async () => {
    const data = await demo.learningSummary();
    expect(data.demo).toBe(true);
    expect(data.available).toBe(true);
    expect(data.disclaimer).toBe(LEARNING_DISCLAIMER);
    expect(data.data_policy).toMatch(/DEMO/);
    expect(data.daily_ml.available).toBe(true);
    expect(data.leakage_demo.available).toBe(true);
    expect(data.intraday.available).toBe(true);
    expect(data.pipeline_profile.available).toBe(true);
    expect(data.scale_benchmark.available).toBe(true);
    expect(data.frozen_forward_test.available).toBe(true);
    expect(data.limits.available).toBe(true);
    expect(data.explainability?.available).toBe(true);
    expect(data.daily_ml.chance_note).toBe('6 raw passes is about what chance produces');
    expect(data.frozen_forward_test.status_label).toBe(
      'frozen on 2026-12-18, 3 days of live out-of-sample',
    );
  });

  it('renders all sections in exact order with required callouts and exact disclaimer', async () => {
    const data = await demo.learningSummary();
    const html = renderToString(<LearningDashboardBody payload={data} />);

    expect(html).toContain('data-testid="learning-dashboard-body"');
    expect(html).toContain('DEMO MODE');
    expect(html).toContain(LEARNING_DISCLAIMER);

    const titles = [
      'Daily ML',
      'Leakage demo',
      'Intraday',
      'Where the time goes',
      'Scale benchmark',
      'Frozen forward test',
      'Limits',
    ];
    let last = -1;
    for (const title of titles) {
      const idx = html.indexOf(title);
      expect(idx, `missing section ${title}`).toBeGreaterThan(-1);
      expect(idx, `section out of order: ${title}`).toBeGreaterThan(last);
      last = idx;
    }

    // Daily ML: 150 tests, 6 raw passes, 0 corrected, simple bar + chance note.
    expect(html).toContain('data-testid="daily-ml-bars"');
    expect(html).toContain('150');
    expect(html).toContain('Raw passes');
    expect(html).toContain('Corrected passes');
    expect(html).toContain('6 raw passes is about what chance produces');

    // Leakage: honest vs inflated side by side labeled what NOT to do.
    expect(html).toContain('data-testid="leakage-bars"');
    expect(html).toContain('what NOT to do');
    expect(html).toContain('Honest: purged chronological walk-forward');
    expect(html).toContain('Leaky: random row shuffle');
    expect(html).toContain('Leaky: future-data feature');
    expect(html).toContain('52.0%');
    expect(html).toContain('71.0%');

    // Intraday: gross vs net per model, cost drag in pp, costs decide outcomes.
    expect(html).toContain('data-testid="intraday-bars"');
    expect(html).toContain('logistic_regression');
    expect(html).toContain('random_forest');
    expect(html).toContain('gradient_boosting');
    expect(html).toContain('Gross return');
    expect(html).toContain('Net return after costs');
    expect(html).toContain('Cost drag');
    expect(html).toContain('+0.95%');
    expect(html).toContain('-15.46%');
    expect(html).toContain('+16.41 pp');
    expect(html).toContain('costs decide intraday outcomes');

    // Where the time goes: stage timings from pipeline profile.
    expect(html).toContain('data-testid="stage-timings"');
    expect(html).toContain('Fetch');
    expect(html).toContain('Features');
    expect(html).toContain('Training');
    expect(html).toContain('Walk-forward');
    expect(html).toContain('Evaluation');
    expect(html).toContain('Total wall time');

    // Scale benchmark: 10k, 100k, 1M, 5M on log scale.
    expect(html).toContain('data-testid="scale-log-chart"');
    expect(html).toMatch(/10k(?:<!-- -->)? rows/);
    expect(html).toMatch(/100k(?:<!-- -->)? rows/);
    expect(html).toMatch(/1M(?:<!-- -->)? rows/);
    expect(html).toMatch(/5M(?:<!-- -->)? rows/);
    expect(html).toContain('log scale');
    expect(html).toContain('Python loop');
    expect(html).toContain('pandas');
    expect(html).toContain('NumPy');

    // Frozen forward test: exact label plus paper vs Nifty when data exists.
    expect(html).toContain('frozen on 2026-12-18, 3 days of live out-of-sample');
    expect(html).toContain('data-testid="frozen-paper-result"');
    expect(html).toContain('Current paper result vs Nifty benchmark');
    expect(html).toContain('Nifty benchmark');
    expect(html).toContain('Paper portfolio');
    expect(html).toContain('Index SIP');

    // Limits: survivorship bias, small intraday sample, Yahoo unofficial, explainability caveat.
    expect(html).toContain('Survivorship bias');
    expect(html).toContain('Universe is today');
    expect(html).toContain('Small intraday sample');
    expect(html).toContain('41');
    expect(html).toContain('Unofficial data source');
    expect(html).toContain('Yahoo is an unofficial data source');
    expect(html).toContain('Explainability caveat');
    expect(html).toContain('importance is not causation');

    // Decision-rule box.
    expect(html).toContain('data-testid="change-my-mind"');
    expect(html).toContain('What would change my mind');
    for (const item of DEFAULT_CHANGE_MIND) {
      expect(html).toContain(item);
    }
    expect(html).toContain('holds up in frozen forward data over 3–6 months');

    expect(html).not.toContain('undefined');
    expect(html).not.toContain('NaN');
  });

  it('renders one per-section "not generated yet" empty state for every missing artifact', async () => {
    const data = allMissing(await demo.learningSummary());
    const html = renderToString(<LearningDashboardBody payload={data} />);

    expect(html.match(/not generated yet/g)?.length ?? 0).toBeGreaterThanOrEqual(7);
    expect(html).toContain('data-testid="empty-daily-ml"');
    expect(html).toContain('data-testid="empty-leakage-demo"');
    expect(html).toContain('data-testid="empty-intraday"');
    expect(html).toContain('data-testid="empty-where-time-goes"');
    expect(html).toContain('data-testid="empty-scale-benchmark"');
    expect(html).toContain('data-testid="empty-frozen-forward-test"');
    expect(html).toContain('data-testid="empty-limits"');
    expect(html).toContain(LEARNING_DISCLAIMER);
    expect(html).toContain('What would change my mind');
    expect(html).not.toContain('NaN');
  });

  it('renders partial missing subsections honestly without fake numbers', async () => {
    const base = await demo.learningSummary();
    const data: LearningSummaryResponse = {
      ...base,
      demo: false,
      frozen_forward_test: {
        ...base.frozen_forward_test!,
        paper: {
          available: false,
          status: 'not generated yet',
          message: 'not generated yet',
          detail: 'Not enough stored paper data yet.',
        },
      },
      limits: {
        ...base.limits!,
        small_intraday_sample: { ...MISSING },
        yahoo_source: { ...MISSING },
        explainability: { ...MISSING },
      },
      explainability: undefined,
    };
    const html = renderToString(<LearningDashboardBody payload={data} />);
    expect(html).toContain('data-testid="empty-frozen-paper"');
    expect(html).toContain('Not enough stored paper data yet.');
    expect(html).toContain('not generated yet');
    expect(html).not.toContain('undefined');
  });

  it('shows a loading skeleton while fetching', () => {
    const html = renderToString(
      <LearningDashboardView data={null} error={null} loading retry={() => {}} />,
    );
    expect(html).toContain('<h1');
    expect(html).toContain('Learning dashboard');
    expect(html).toContain('data-testid="learning-skeleton"');
    expect(html).toContain('Loading learning summary');
    expect(html).toContain('skeleton');
    expect(html).not.toContain('data-testid="learning-dashboard-body"');
  });

  it('shows a retryable error state without rendering stale data', () => {
    const html = renderToString(
      <LearningDashboardView
        data={null}
        error="Backend unreachable — test detail"
        loading={false}
        retry={() => {}}
      />,
    );
    expect(html).toContain('Couldn&#x27;t load this section');
    expect(html).toContain('Backend unreachable — test detail');
    expect(html).toContain('Retry');
    expect(html).not.toContain('data-testid="learning-skeleton"');
    expect(html).not.toContain('data-testid="learning-dashboard-body"');
  });
});
