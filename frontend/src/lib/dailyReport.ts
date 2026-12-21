/** Daily report display helpers (pure; backend computes rankings and risk levels). */
import type { DailyReportEntry, DailyReportResponse } from '../api/types';

export const DAILY_REPORT_DISCLAIMER =
  'Educational analysis, not investment advice. Signals are not guaranteed.';

export function ruleCompletionPct(entry: Pick<DailyReportEntry, 'rule_completion'>): number {
  const pct = entry.rule_completion * 100;
  if (!Number.isFinite(pct)) return 0;
  return Math.max(0, Math.min(100, pct));
}

export function fmtTrendStrength(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return 'n/a';
  return `${v > 0 ? '+' : ''}${v.toFixed(2)}%`;
}

export function provisionalExcluded(report: DailyReportResponse): DailyReportEntry[] {
  return report.excluded.filter((e) => e.provisional || e.status === 'excluded_provisional');
}

export function missingExcluded(report: DailyReportResponse): DailyReportEntry[] {
  return report.excluded.filter(
    (e) => !e.provisional && (e.status === 'excluded_no_data' || e.signal === null),
  );
}

/** Top-level API ranking order (never re-sorted in the browser). */
export function rankedSymbols(report: DailyReportResponse): string[] {
  return report.ranked.map((e) => e.symbol);
}

export function entryKey(entry: Pick<DailyReportEntry, 'symbol' | 'exchange'>): string {
  return `${entry.symbol}|${entry.exchange}`;
}
