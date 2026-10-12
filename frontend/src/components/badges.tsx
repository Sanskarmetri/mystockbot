import { SIGNAL_META, freshnessTone, type FreshTone } from '../lib/format';
import type { Signal } from '../api/types';

const TONE_CLASSES: Record<FreshTone, string> = {
  fresh: 'bg-emerald-500/15 text-emerald-300 border-emerald-400/30',
  stale: 'bg-amber-500/15 text-amber-300 border-amber-400/30',
  none: 'bg-slate-500/15 text-slate-400 border-slate-400/30',
};

export function FreshBadge({ freshness, stale, hasData }: { freshness: string; stale: boolean; hasData: boolean }) {
  const tone = freshnessTone(freshness, stale, hasData);
  return (
    <span title={freshness} className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}>
      <span className="mr-1.5 inline-block h-1.5 w-1.5 rounded-full bg-current" aria-hidden />
      {tone === 'none' ? 'no data' : tone === 'fresh' ? 'fresh' : 'stale'}
    </span>
  );
}

export function SignalBadge({ signal }: { signal: Signal | string }) {
  const meta = (SIGNAL_META as Record<string, { label: string; classes: string }>)[signal] ?? {
    label: signal,
    classes: 'bg-slate-500/15 text-slate-300 border-slate-400/30',
  };
  return (
    <span className={`inline-flex items-center rounded-lg border px-3 py-1 text-sm font-bold tracking-wide ${meta.classes}`}>
      {meta.label}
    </span>
  );
}
