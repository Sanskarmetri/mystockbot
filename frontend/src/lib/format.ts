/** Pure display helpers (unit-tested). No network, no demo data. */

import type { Signal } from '../api/types';

export function fmtNum(v: number | null | undefined, digits = 2, fallback = 'n/a'): string {
  if (v === null || v === undefined || Number.isNaN(v)) return fallback;
  return v.toLocaleString('en-IN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

/** Day-over-day % change from the last two closes; null unless computable. */
export function dayChange(closes: (number | null | undefined)[]): number | null {
  const valid = closes.filter((c): c is number => typeof c === 'number' && !Number.isNaN(c));
  if (valid.length < 2 || valid[valid.length - 2] === 0) return null;
  const prev = valid[valid.length - 2];
  const last = valid[valid.length - 1];
  return ((last - prev) / Math.abs(prev)) * 100;
}

export type FreshTone = 'fresh' | 'provisional' | 'stale' | 'none';

export function freshnessTone(
  freshness: string,
  stale: boolean,
  hasData: boolean,
  provisional = false,
): FreshTone {
  if (!hasData || freshness === 'no data') return 'none';
  if (stale) return 'stale';
  return provisional ? 'provisional' : 'fresh';
}

export const SIGNAL_META: Record<Signal, { label: string; classes: string }> = {
  BUY: { label: 'BUY', classes: 'bg-profit-400/15 text-profit-300 border-profit-400/40' },
  SELL: { label: 'SELL', classes: 'bg-loss-400/15 text-loss-300 border-loss-400/40' },
  HOLD: { label: 'HOLD', classes: 'bg-pulse-400/15 text-pulse-300 border-pulse-400/40' },
  'NO-TRADE': { label: 'NO-TRADE', classes: 'bg-mist-500/15 text-mist-500 border-mist-500/40' },
};

export function shortDate(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' });
}
