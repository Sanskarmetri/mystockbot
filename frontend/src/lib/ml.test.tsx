import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { demo } from '../api/demo';
import type { MLMetrics, MLViewResponse } from '../api/types';
import {
  ML_DISCLAIMER,
  MLReportBody,
  NO_ML_EDGE_MESSAGE,
  SURVIVORSHIP_BIAS_WARNING,
} from '../components/MLView';

const metric = (over: Partial<MLMetrics> = {}): MLMetrics => ({
  return_pct: 4.2,
  gross_return_pct: 5.0,
  cost_pct_per_trade: 0.2,
  max_drawdown_pct: 7.5,
  win_rate_pct: 52.0,
  trades: 12,
  periods: 40,
  oos_accuracy: 0.55,
  oos_precision: 0.53,
  ...over,
});

describe('ML research view', () => {
  it('uses the exact research disclaimer and fallback message', () => {
    expect(ML_DISCLAIMER).toBe(
      'Educational analysis, not investment advice. Past performance does not predict future results.',
    );
    expect(NO_ML_EDGE_MESSAGE).toBe('No reliable ML edge found');
    expect(SURVIVORSHIP_BIAS_WARNING).toBe(
      "Universe is today's index constituents; historical results are optimistic.",
    );
  });

  it('shows the exact fallback and hides metrics when best model did not beat all baselines', () => {
    const hidden: MLViewResponse = {
      symbol: 'NOEDGE',
      exchange: 'NSE',
      show_ml_view: false,
      message: NO_ML_EDGE_MESSAGE,
      detail: 'Best model did not strictly beat every OOS baseline after costs.',
      disclaimer: ML_DISCLAIMER,
      // Even if payload contained metrics, the view must not render them.
      models: { random_forest: metric({ model: 'random_forest', return_pct: 99.9 }) },
      baselines: { nifty: metric({ label: 'Nifty 50', return_pct: 100.0 }) },
    };
    const html = renderToStaticMarkup(<MLReportBody view={hidden} />);
    expect(html).toContain('No reliable ML edge found');
    expect(html).toContain('Best model did not strictly beat every OOS baseline after costs.');
    expect(html).toContain(ML_DISCLAIMER);
    expect(html).not.toContain('random_forest');
    expect(html).not.toContain('99.90%');
    expect(html).not.toContain('Nifty 50');
    expect(html).not.toContain('Net return (after costs)');
  });

  it('renders best-model OOS comparison vs 6-rule engine, buy-and-hold and Nifty only when edge is proven', async () => {
    const view = await demo.mlReport('DEMO');
    expect(view.show_ml_view).toBe(true);
    expect(view.demo).toBe(true);
    const html = renderToStaticMarkup(<MLReportBody view={view} />);
    expect(html).toContain(ML_DISCLAIMER);
    expect(html).toContain('DEMO fixture');
    expect(html).toContain('Best model:');
    expect(html).toContain('random_forest');
    expect(html).toContain('best OOS');
    expect(html).toContain('logistic_regression');
    expect(html).toContain('gradient_boosting');
    expect(html).toContain('6-rule deterministic engine');
    expect(html).toContain('Buy &amp; hold');
    expect(html).toContain('Nifty 50 (^NSEI benchmark)');
    expect(html).toContain('Net return (after costs)');
    expect(html).toContain('OOS accuracy');
    expect(html).toContain('OOS precision');
    expect(html).toContain('Max drawdown');
    expect(html).toContain('Win rate');
    expect(html).toContain('+6.40%');
    expect(html).toContain('56.0%');
    expect(html).toContain('54.0%');
    expect(html).toContain('8.20%');
    expect(html).toContain('55.0%');
    expect(html).toContain('10-day forward return beats ^NSEI');
    expect(html).not.toContain('No reliable ML edge found');
    // Survival bias warning and hardening evidence are rendered additively.
    expect(html).toContain(SURVIVORSHIP_BIAS_WARNING);
    expect(html).toContain('Multiple-testing control');
    expect(html).toContain('Raw gate');
    expect(html).toContain('Corrected gate');
    expect(html).toContain('benjamini_hochberg');
    expect(html).toContain('150 symbol × model tests');
    expect(html).toContain('Walk-forward window robustness');
    expect(html).toContain('4 chronological windows');
    expect(html).toContain('effective sample size');
    expect(html).toContain('90');
    expect(html).toContain('3/4 windows beaten');
    expect(html).toContain('75.0% share of windows');
  });

  it('shows raw vs corrected gates for a withheld symbol without leaking metrics', () => {
    const withheld: MLViewResponse = {
      symbol: 'WITHHELD',
      exchange: 'NSE',
      status: 'evaluated',
      show_ml_view: false,
      raw_show_ml_view: true,
      message: NO_ML_EDGE_MESSAGE,
      detail: 'Did not survive multiple-testing correction.',
      disclaimer: ML_DISCLAIMER,
      multiple_testing: {
        method: 'benjamini_hochberg',
        correction: 'benjamini_hochberg',
        alpha: 0.05,
        family_size: 150,
        raw_gate_pass: true,
        corrected_gate_pass: false,
        best_model_p_value_raw: 0.04,
        best_model_p_value_adjusted: 0.2,
        raw: { gate_pass: true, p_value_raw: 0.04 },
        corrected: { gate_pass: false, p_value_adjusted: 0.2 },
      },
      // Even if accidentally present, metrics must not render when show_ml_view is false.
      models: { random_forest: metric({ return_pct: 99.9 }) },
      window_robustness: {
        walk_forward_windows: 4,
        baselines: {
          rules_engine: { windows_beaten: 4, windows_total: 4, share: 1, share_pct: 100 },
        },
        effective_sample_size: 90,
      },
    };
    const html = renderToStaticMarkup(<MLReportBody view={withheld} />);
    expect(html).toContain(NO_ML_EDGE_MESSAGE);
    expect(html).toContain('Did not survive multiple-testing correction.');
    expect(html).toContain(SURVIVORSHIP_BIAS_WARNING);
    expect(html).toContain('Raw gate');
    expect(html).toContain('Corrected gate');
    expect(html).toContain('0.0400');
    expect(html).toContain('0.2000');
    expect(html).toContain('150 symbol × model tests');
    expect(html).not.toContain('random_forest');
    expect(html).not.toContain('99.90%');
    expect(html).not.toContain('Walk-forward window robustness');
  });

  it('shows the survivorship warning in the fallback view too', () => {
    const hidden: MLViewResponse = {
      symbol: 'NOEDGE',
      exchange: 'NSE',
      show_ml_view: false,
      message: NO_ML_EDGE_MESSAGE,
      detail: 'Best model did not strictly beat every OOS baseline after costs.',
      disclaimer: ML_DISCLAIMER,
    };
    const html = renderToStaticMarkup(<MLReportBody view={hidden} />);
    expect(html).toContain(SURVIVORSHIP_BIAS_WARNING);
  });

  it('demo source returns exact fallback for symbols without proven edge', async () => {
    const noEdge = await demo.mlReport('OTHER');
    expect(noEdge.show_ml_view).toBe(false);
    expect(noEdge.message).toBe('No reliable ML edge found');
    expect(noEdge.disclaimer).toBe(ML_DISCLAIMER);
    const html = renderToStaticMarkup(<MLReportBody view={noEdge} />);
    expect(html).toContain('No reliable ML edge found');
    expect(html).toContain(ML_DISCLAIMER);
    expect(html).toContain(SURVIVORSHIP_BIAS_WARNING);
    expect(html).not.toContain('OOS accuracy');
  });
});
