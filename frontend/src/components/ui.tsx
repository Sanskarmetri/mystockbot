import { ReactNode } from 'react';

export function Spinner() {
  return (
    <div className="flex items-center gap-2 text-slate-400" role="status" aria-label="Loading">
      <span className="inline-block h-4 w-4 animate-spin rounded-full border-2 border-violet-400 border-t-transparent" />
      <span>Loading…</span>
    </div>
  );
}

export function EmptyState({ title, hint }: { title: string; hint?: string }) {
  return (
    <div className="glass p-8 text-center">
      <p className="text-lg font-semibold text-slate-200">{title}</p>
      {hint && <p className="mt-2 text-sm text-slate-400">{hint}</p>}
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="glass border-rose-400/30 p-6" role="alert">
      <p className="font-semibold text-rose-300">Something went wrong</p>
      <p className="mt-1 text-sm text-slate-400">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-3 rounded-lg border border-violet-400/40 bg-violet-500/10 px-4 py-2 text-sm text-violet-200 transition hover:bg-violet-500/20"
        >
          Retry
        </button>
      )}
    </div>
  );
}

export function MetricCard({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="glass glass-hover p-4">
      <p className="text-xs font-medium uppercase tracking-wider text-slate-400">{label}</p>
      <p className="mt-1 text-xl font-semibold text-slate-100">{value}</p>
      {sub && <p className="mt-1 text-xs text-slate-400">{sub}</p>}
    </div>
  );
}

export function Card({ title, children }: { title?: string; children: ReactNode }) {
  return (
    <section className="glass p-5">
      {title && <h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-300">{title}</h2>}
      {children}
    </section>
  );
}

export function EodNotice() {
  return (
    <p className="rounded-lg border border-amber-400/25 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
      Daily end-of-day data — not live. Prices can be stale; nothing here is a live quote.
    </p>
  );
}
