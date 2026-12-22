import { describe, expect, it } from 'vitest';
import { renderToString } from 'react-dom/server';
import { demo } from '../api/demo';
import type { HowItWorksResponse } from '../api/types';
import { HowItWorksBody } from '../pages/HowItWorks';

describe('How it works educational page', () => {
  it('demo payload is clearly flagged and has every section', async () => {
    const payload = await demo.howItWorks();
    expect(payload.demo).toBe(true);
    expect(payload.available).toBe(true);
    expect(payload.pipeline_profile.demo).toBe(true);
    expect(payload.pipeline_profile.stage_order).toEqual([
      'fetch', 'feature_build', 'walk_forward', 'training', 'evaluation',
    ]);
    for (const stage of payload.pipeline_profile.stage_order ?? []) {
      expect(payload.pipeline_profile.stages?.[stage]?.status).toBe('measured');
    }
    expect(payload.explainability.status).toBe('ok');
    expect(payload.explainability.models?.logistic_regression.feature_importances.length)
      .toBeGreaterThan(0);
    expect(payload.explainability.examples?.length).toBeGreaterThan(0);
    expect(payload.leakage_demo.what_not_to_do).toBe(true);
    expect(payload.leakage_demo.demo).toBe(true);
    expect(payload.scale_benchmark.synthetic).toBe(true);
    expect(payload.learning_guide?.length).toBeGreaterThan(0);
  });

  it('renders profile, explainability, leakage warning, scale timings and guide', async () => {
    const payload = await demo.howItWorks();
    const html = renderToString(<HowItWorksBody payload={payload} />);
    // demo isolation and observability sections
    expect(html).toContain('DEMO MODE');
    expect(html).toContain('Pipeline profile');
    for (const label of [
      'Fetch / load inputs',
      'Feature build &amp; labels',
      'Walk-forward splits',
      'Model training (folds)',
      'OOS evaluation &amp; baselines',
    ]) {
      expect(html).toContain(label);
    }
    expect(html).toContain('measured');
    expect(html).toContain('stored_bars=320');
    expect(html).toContain('RSS');
    // explainability
    expect(html).toContain('Feature explainability');
    expect(html).toContain('Feature list');
    expect(html).toContain('rs_20d');
    expect(html).toContain('ret_20d');
    expect(html).toContain('Feature importances by model');
    for (const model of ['logistic_regression', 'random_forest', 'gradient_boosting']) {
      expect(html).toContain(model);
    }
    expect(html).toContain('Feature importance is not causation');
    expect(html).toContain('Example held-out predictions');
    expect(html).toContain('2026-09-04');
    expect(html).toContain('log-odds');
    // leakage demo prominently says what not to do
    expect(html).toContain('Leakage demonstration — WHAT NOT TO DO');
    expect(html).toContain('DEMONSTRATION ONLY — WHAT NOT TO DO');
    expect(html).toContain('leaky demo — do not use');
    expect(html).toContain('future_10d_excess_return'); // leaked feature shown
    // scale benchmark
    expect(html).toContain('Scale experiment');
    expect(html).toContain('Synthetic scale experiment only');
    expect(html).toContain('python_loop');
    expect(html).toContain('pandas_vectorized');
    expect(html).toContain('numpy_vectorized');
    expect(html).toContain('verified');
    // learning guide
    expect(html).toContain('Learning guide');
    expect(html).toContain('src/ml/features.py');
    expect(html).toContain('not real observed results');
    expect(html).not.toContain('undefined');
  });

  it('renders honest fallbacks when artifacts have not been generated', async () => {
    const base = await demo.howItWorks();
    const missing = {
      ...base,
      demo: false,
      available: false,
      pipeline_profile: {
        available: false, status: 'not_generated', message: 'Profile missing: run pipeline.',
      },
      explainability: {
        available: false, status: 'not_generated', message: 'Explainability missing: run explainability.',
      },
      leakage_demo: {
        available: false, status: 'not_generated', message: 'Leakage demo missing: run leakage_demo.',
      },
      scale_benchmark: {
        available: false, status: 'not_generated', message: 'Scale benchmark missing: run scale_benchmark.',
      },
    } as HowItWorksResponse;
    const html = renderToString(<HowItWorksBody payload={missing} />);
    expect(html).toContain('Profile missing: run pipeline.');
    expect(html).toContain('Explainability missing: run explainability.');
    expect(html).toContain('Leakage demo missing: run leakage_demo.');
    expect(html).toContain('Scale benchmark missing: run scale_benchmark.');
    expect(html).toContain('Learning guide');
    expect(html).not.toContain('DEMO MODE');
  });
});
