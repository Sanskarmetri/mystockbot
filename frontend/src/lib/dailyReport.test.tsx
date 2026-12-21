import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { demo } from '../api/demo';
import type { DailyReportResponse } from '../api/types';
import { DailyReportBody, DailyReportView } from '../components/DailyReport';
import {
  DAILY_REPORT_DISCLAIMER,
  fmtTrendStrength,
  missingExcluded,
  provisionalExcluded,
  rankedSymbols,
  ruleCompletionPct,
} from './dailyReport';

describe('daily report display helpers', () => {
  it('uses the exact disclaimer and formats helpers', () => {
    expect(DAILY_REPORT_DISCLAIMER).toBe(
      'Educational analysis, not investment advice. Signals are not guaranteed.',
    );
    expect(ruleCompletionPct({ rule_completion: 4 / 6 })).toBeCloseTo(66.666, 2);
    expect(ruleCompletionPct({ rule_completion: Number.NaN })).toBe(0);
    expect(ruleCompletionPct({ rule_completion: -1 })).toBe(0);
    expect(ruleCompletionPct({ rule_completion: 2 })).toBe(100);
    expect(fmtTrendStrength(2.4)).toBe('+2.40%');
    expect(fmtTrendStrength(-0.5)).toBe('-0.50%');
    expect(fmtTrendStrength(null)).toBe('n/a');
  });

  it('separates provisional/ missing exclusions and preserves API ranking order', async () => {
    const report = await demo.dailyReport();
    expect(rankedSymbols(report)).toEqual(['DEMO', 'DEMO2']);
    expect(provisionalExcluded(report).map((e) => e.symbol)).toEqual(['DEMO3']);
    expect(missingExcluded(report).map((e) => e.symbol)).toEqual(['DEMO4']);
    expect(report.demo).toBe(true);
    expect(report.warnings.join(' ')).toMatch(/DEMO/);
    expect(report.disclaimer).toBe(DAILY_REPORT_DISCLAIMER);
  });
});

describe('DailyReportView', () => {
  it('renders ranked table, disclaimer, risk levels, expandable rule breakdown, and provisional flags', async () => {
    const report = await demo.dailyReport();
    const html = renderToStaticMarkup(<DailyReportView report={report} />);
    expect(html).toContain(DAILY_REPORT_DISCLAIMER);
    // Rank order comes from the backend ranked array.
    expect(html.indexOf('DEMO2')).toBeGreaterThan(html.indexOf('>DEMO<'));
    expect(html.indexOf('#1')).toBeLessThan(html.indexOf('#2'));
    // Rules passed / trend / risk values.
    expect(html).toContain('4/6');
    expect(html).toContain('3/6');
    expect(html).toContain('+2.40%');
    expect(html).toContain('1,250.00');
    expect(html).toContain('1,200.00');
    expect(html).toContain('1,350.00');
    expect(html).toContain('100 sh');
    expect(html).toContain('2.0R');
    // Expandable rule breakdown exists and includes reasons.
    expect(html).toContain('<details');
    expect(html).toContain('Rule breakdown');
    expect(html).toContain('Plain-language reasons');
    // Provisional symbol excluded and flagged.
    expect(html).toContain('DEMO3');
    expect(html).toContain('Provisional — skipped');
    expect(html).toContain('Excluded from ranking (2)');
    expect(html).toContain('No stored data');
    expect(html).toContain('DEMO fixture');
    expect(html).not.toContain('undefined');
  });

  it('shows an honest no-ranked state when all symbols are provisional/absent', async () => {
    const base = await demo.dailyReport();
    const allExcluded: DailyReportResponse = { ...base, ranked: [] };
    const html = renderToStaticMarkup(<DailyReportBody report={allExcluded} />);
    expect(html).toContain('No symbols ranked');
    expect(html).toContain('DEMO3');
    expect(html).toContain('Provisional — skipped');
    expect(html).toContain('DEMO4');
    expect(html).toContain(DAILY_REPORT_DISCLAIMER);
    expect(html).not.toContain('Rule breakdown');
  });

  it('reflects configurable reward-to-risk and ATR stop multiple in labels', async () => {
    const base = await demo.dailyReport();
    const custom: DailyReportResponse = {
      ...base,
      settings: {
        ...base.settings,
        account_size: 200000,
        risk_per_trade_pct: 0.5,
        risk_budget: 1000,
        reward_to_risk: 3,
        atr_stop_mult: 1.5,
      },
      ranked: base.ranked.map((e) => ({
        ...e,
        risk: { ...e.risk, reward_to_risk: 3, atr_stop_mult: 1.5 },
      })),
    };
    const html = renderToStaticMarkup(<DailyReportBody report={custom} />);
    expect(html).toContain('3.0R');
    expect(html).toContain('1.5× ATR(14)');
    expect(html).toContain('0.50%');
    expect(html).toContain('1,000');
  });
});
