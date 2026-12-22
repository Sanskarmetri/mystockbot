/** Paper vs Index display helpers (pure; backend computes authoritative math). */
import type { FrozenForwardTest, PaperSnapshot, PaperSummary } from '../api/types';

export const PAPER_DISCLAIMER =
  'Educational analysis with virtual money, not investment advice.';

export const INDEX_AHEAD_MESSAGE =
  'The index SIP is ahead. Consider keeping your real money in the index fund.';

export function fmtSignedPct(v: number | null | undefined): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const sign = v > 0 ? '+' : '';
  return `${sign}${v.toFixed(2)}%`;
}

export function paperChartPoints(
  snapshots: PaperSnapshot[],
): { time: string; value: number }[] {
  return snapshots.map((s) => ({ time: s.date.slice(0, 10), value: s.value }));
}

export function paperLeaderLabel(summary: PaperSummary): string {
  if (summary.status !== 'ok') return 'Not enough data yet';
  if (summary.leader === 'index') return 'Index SIP is ahead';
  if (summary.leader === 'picks') return 'Bot picks are ahead';
  return 'Both tracks are tied';
}

export function showIndexAheadMessage(summary: PaperSummary): boolean {
  return summary.status === 'ok' && summary.index_ahead;
}

/** Picks return minus index return in percentage points (positive = picks ahead). */
export function returnSpreadPp(indexReturnPct: number, picksReturnPct: number): number {
  return picksReturnPct - indexReturnPct;
}

export function paperCostRatioPct(costs: number, invested: number): number {
  if (!invested || invested <= 0) return 0;
  return (costs / invested) * 100;
}

/** Exact UI phrase: `frozen on <date>, N days of live out-of-sample`. */
export function frozenForwardLabel(
  frozen: FrozenForwardTest | null | undefined,
): string | null {
  if (!frozen || !frozen.frozen_on) return null;
  if (frozen.status_label) return frozen.status_label;
  const days =
    typeof frozen.days_of_live_oos === 'number' &&
    Number.isFinite(frozen.days_of_live_oos)
      ? frozen.days_of_live_oos
      : 0;
  return `frozen on ${frozen.frozen_on}, ${days} days of live out-of-sample`;
}
