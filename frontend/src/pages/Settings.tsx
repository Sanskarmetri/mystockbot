import { useState } from 'react';
import { ds, isDemo } from '../api/source';
import { useFetch } from '../lib/hooks';
import { Card, ErrorState, Spinner } from '../components/ui';

const EDITABLE: { key: string; label: string; type: 'number' | 'boolean' | 'text' }[] = [
  { key: 'rsi_min', label: 'RSI minimum', type: 'number' },
  { key: 'rsi_overbought', label: 'RSI overbought cap', type: 'number' },
  { key: 'require_macd', label: 'Require MACD above signal', type: 'boolean' },
  { key: 'require_volume_confirm', label: 'Require volume confirmation', type: 'boolean' },
  { key: 'volume_min_ratio', label: 'Min volume ratio', type: 'number' },
  { key: 'min_bars', label: 'Min bars', type: 'number' },
  { key: 'exit_on_trend_break', label: 'Exit on trend break', type: 'boolean' },
  { key: 'exit_on_macd_cross_down', label: 'Exit on MACD cross down', type: 'boolean' },
  { key: 'exit_rsi_floor', label: 'Exit RSI floor', type: 'number' },
  { key: 'max_position_pct', label: 'Max position %', type: 'number' },
  { key: 'max_total_exposure_pct', label: 'Max exposure %', type: 'number' },
  { key: 'max_concurrent_positions', label: 'Max concurrent positions', type: 'number' },
  { key: 'max_risk_per_trade_pct', label: 'Max risk/trade %', type: 'number' },
  { key: 'max_atr_pct', label: 'Max ATR %', type: 'number' },
  { key: 'atr_stop_mult', label: 'ATR stop multiple', type: 'number' },
];

export function Settings() {
  const cfg = useFetch(() => ds.config(), []);
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const demo = isDemo();

  const current = (key: string): string => {
    if (key in draft) return draft[key];
    const c = cfg.data;
    if (!c) return '';
    const merged: Record<string, unknown> = {
      ...c.strategy.entry, ...c.strategy.exit, ...c.risk,
      exit_trend_break: (c.strategy.exit as Record<string, unknown>).exit_trend_break,
      exit_macd_cross_down: (c.strategy.exit as Record<string, unknown>).exit_macd_cross_down,
    };
    const v = merged[key];
    return v === null || v === undefined ? '' : String(v);
  };

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    const patch: Record<string, unknown> = {};
    for (const [k, raw] of Object.entries(draft)) {
      const def = EDITABLE.find((d) => d.key === k);
      if (!def || raw === '') continue;
      if (def.type === 'number') {
        const n = Number(raw);
        if (Number.isNaN(n)) {
          setMsg({ ok: false, text: `${k} must be a number.` });
          return;
        }
        patch[k] = n;
      } else if (def.type === 'boolean') {
        patch[k] = raw === 'true';
      } else {
        patch[k] = raw;
      }
    }
    if (Object.keys(patch).length === 0) {
      setMsg({ ok: false, text: 'Change at least one value first.' });
      return;
    }
    setSaving(true);
    try {
      await ds.updateStrategy(patch);
      setDraft({});
      cfg.retry();
      setMsg({ ok: true, text: 'Saved and validated. Previous config backed up server-side.' });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="flex flex-col gap-4">
      <h1 className="text-2xl font-bold">Settings</h1>

      <Card title="Mode & provider">
        <p className="text-sm text-slate-300">
          Mode: <span className="font-semibold">{demo ? 'DEMO (isolated fixtures — nothing here is real)' : 'REAL (backend database)'}</span>
        </p>
        <p className="mt-1 text-sm text-slate-300">
          API: <span className="font-mono text-xs">{(import.meta.env.VITE_API_URL as string | undefined) || '(same-origin proxy /api)'}</span>
        </p>
        {cfg.data && (
          <p className="mt-1 text-sm text-slate-300">
            Provider: <span className="font-semibold">{String(cfg.data.data.provider ?? '—')}</span> ·
            source {String(cfg.data.data.default_source ?? '—')} · {String(cfg.data.data.default_frequency ?? '')} ·
            TTL {String(cfg.data.data.freshness_ttl_minutes ?? '—')} min
          </p>
        )}
        <p className="mt-1 text-xs text-slate-500">No secrets are displayed anywhere in this UI. There is nothing to configure for brokers — none are connected.</p>
      </Card>

      <Card title="Analysis parameters">
        {cfg.loading && <Spinner />}
        {cfg.error && <ErrorState message={cfg.error} onRetry={cfg.retry} />}
        {cfg.data && (
          <div className="grid grid-cols-2 gap-2 text-sm md:grid-cols-4">
            {Object.entries(cfg.data.analysis).map(([k, v]) => (
              <div key={k} className="rounded-lg bg-black/20 p-2">
                <p className="text-xs text-slate-400">{k}</p>
                <p className="font-semibold text-slate-100">{String(v)}</p>
              </div>
            ))}
          </div>
        )}
      </Card>

      <Card title={demo ? 'Strategy & risk (read-only in DEMO)' : 'Strategy & risk (validated on save)'}>
        <form onSubmit={save} className="grid grid-cols-1 gap-3 md:grid-cols-2 xl:grid-cols-3">
          {EDITABLE.map((f) => (
            <div key={f.key}>
              <label htmlFor={`set-${f.key}`} className="text-xs text-slate-400">{f.label}</label>
              {f.type === 'boolean' ? (
                <select
                  id={`set-${f.key}`}
                  value={current(f.key)}
                  disabled={demo}
                  onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                  className="block w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100 disabled:opacity-50"
                >
                  <option value="">—</option>
                  <option value="true">true</option>
                  <option value="false">false</option>
                </select>
              ) : (
                <input
                  id={`set-${f.key}`}
                  value={current(f.key)}
                  disabled={demo}
                  onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                  inputMode="decimal"
                  className="block w-full rounded-lg border border-slate-600 bg-slate-900 px-3 py-2 text-sm text-slate-100 disabled:opacity-50"
                />
              )}
            </div>
          ))}
        </form>
        {!demo && (
          <button
            onClick={save}
            disabled={saving}
            className="mt-4 rounded-lg border border-violet-400/40 bg-violet-500/10 px-4 py-2 text-sm text-violet-200 transition hover:bg-violet-500/20 disabled:opacity-50"
          >
            {saving ? 'Validating…' : 'Validate & save'}
          </button>
        )}
        {msg && (
          <p className={`mt-2 text-sm ${msg.ok ? 'text-emerald-300' : 'text-rose-300'}`} role={msg.ok ? 'status' : 'alert'}>
            {msg.text}
          </p>
        )}
        <p className="mt-2 text-xs text-slate-500">
          Every change is validated against the same rules as the backend (ranges, RSI ordering, positive
          limits). Invalid values are rejected with an explanation; nothing is saved half-way.
        </p>
      </Card>
    </div>
  );
}
