import { SIGNAL_META, freshnessTone } from '../lib/format';
import type { Signal } from '../api/types';

export function FreshBadge({ freshness, stale, hasData }: { freshness: string; stale: boolean; hasData: boolean }) {
  const tone = freshnessTone(freshness, stale, hasData);
  const dot =
    tone === 'fresh' ? 'bg-profit-400' : tone === 'stale' ? 'bg-caution-300' : 'bg-mist-600';
  const text =
    tone === 'fresh' ? 'text-profit-300' : tone === 'stale' ? 'text-caution-200' : 'text-mist-500';
  return (
    <span title={freshness} className={`inline-flex items-center gap-1.5 text-xs font-medium ${text}`}>
      <span className={`inline-block h-1.5 w-1.5 rounded-full ${dot}`} aria-hidden />
      {tone === 'none' ? 'No data' : tone === 'fresh' ? 'Fresh' : 'Stale'}
    </span>
  );
}

const SIGNAL_DOT: Record<string, string> = {
  BUY: 'bg-profit-400',
  SELL: 'bg-loss-400',
  HOLD: 'bg-pulse-400',
  'NO-TRADE': 'bg-mist-600',
};

export function SignalBadge({ signal, size = 'md' }: { signal: Signal | string; size?: 'md' | 'lg' }) {
  const meta = (SIGNAL_META as Record<string, { label: string }>)[signal];
  return (
    <span
      className={`inline-flex items-center gap-2 font-semibold tracking-tight text-mist-100 ${
        size === 'lg' ? 'text-3xl' : 'text-base'
      }`}
    >
      <span className={`inline-block rounded-full ${SIGNAL_DOT[signal] ?? 'bg-mist-600'} ${size === 'lg' ? 'h-2.5 w-2.5' : 'h-2 w-2'}`} aria-hidden />
      {meta?.label ?? signal}
    </span>
  );
}
