import { useState } from 'react';
import { ds, isDemo } from '../api/source';
import { useFetch } from '../lib/hooks';
import { ErrorState, Field, PageHeader, Section, Select, SkeletonRows, TextInput } from '../components/ui';

const EDITABLE: { key: string; label: string; type: 'number' | 'boolean' }[] = [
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
      ...c.strategy.entry,
      ...c.strategy.exit,
      ...c.risk,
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
          setMsg({ ok: false, text: `${def.label} must be a number.` });
          return;
        }
        patch[k] = n;
      } else {
        patch[k] = raw === 'true';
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
      setMsg({ ok: true, text: 'Saved and validated. The previous configuration was backed up server-side.' });
    } catch (err) {
      setMsg({ ok: false, text: err instanceof Error ? err.message : String(err) });
    } finally {
      setSaving(false);
    }
  };

  const dataCfg = cfg.data?.data ?? {};
  const analysisCfg = cfg.data?.analysis ?? {};

  return (
    <div className="flex flex-col gap-10">
      <PageHeader
        eyebrow="Configuration"
        title="Settings"
        lede="Provider status, analysis parameters, and the strategy/risk values signals are computed from. Every edit is re-validated by the backend before it is stored."
      />

      {/* ---- group 1: data & provider (read-only) ---- */}
      <Section title="Data & provider" hint="Read-only — set in config.yaml; no secrets are ever displayed">
        {cfg.loading && <SkeletonRows rows={2} />}
        {cfg.error && <ErrorState message={cfg.error} onRetry={cfg.retry} />}
        {cfg.data && (
          <div className="grid grid-cols-2 gap-6 md:grid-cols-3 xl:grid-cols-5">
            <div>
              <p className="eyebrow">Mode</p>
              <p className={`mt-1.5 text-lg font-semibold ${demo ? 'text-fuchsia-300' : 'text-mist-100'}`}>
                {demo ? 'DEMO' : 'REAL'}
              </p>
              <p className="mt-1 text-xs text-mist-500">
                {demo ? 'isolated fixtures — nothing is real' : 'live backend database'}
              </p>
            </div>
            <div>
              <p className="eyebrow">Provider</p>
              <p className="mt-1.5 text-lg font-semibold text-mist-100">{String(dataCfg.provider ?? '—')}</p>
              <p className="mt-1 text-xs text-mist-500">market-data source</p>
            </div>
            <div>
              <p className="eyebrow">Source / frequency</p>
              <p className="mt-1.5 text-lg font-semibold text-mist-100">
                {String(dataCfg.default_source ?? '—')} · {String(dataCfg.default_frequency ?? '')}
              </p>
              <p className="mt-1 text-xs text-mist-500">stored bar convention</p>
            </div>
            <div>
              <p className="eyebrow">Freshness TTL</p>
              <p className="figure mt-1.5 text-lg font-semibold text-mist-100">
                {String(dataCfg.freshness_ttl_minutes ?? '—')} min
              </p>
              <p className="mt-1 text-xs text-mist-500">beyond this, data is STALE</p>
            </div>
            <div>
              <p className="eyebrow">Lookback</p>
              <p className="figure mt-1.5 text-lg font-semibold text-mist-100">
                {String(dataCfg.lookback_days ?? '—')} days
              </p>
              <p className="mt-1 text-xs text-mist-500">fetch window</p>
            </div>
          </div>
        )}
      </Section>

      {/* ---- group 2: analysis parameters (read-only) ---- */}
      <Section title="Analysis parameters" hint="Indicator periods used by the engine — read-only here">
        {cfg.data ? (
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 xl:grid-cols-8">
            {Object.entries(analysisCfg).map(([k, v]) => (
              <div key={k} className="border-l border-white/[0.08] pl-3">
                <p className="text-[11px] uppercase tracking-wider text-mist-600">{k.replace(/_/g, ' ')}</p>
                <p className="figure mt-1 text-lg font-semibold text-mist-100">{String(v)}</p>
              </div>
            ))}
          </div>
        ) : (
          <SkeletonRows rows={1} />
        )}
      </Section>

      {/* ---- group 3: strategy & risk (editable) ---- */}
      <Section
        title={demo ? 'Strategy & risk — read-only in DEMO' : 'Strategy & risk — editable'}
        hint="Validated on save: ranges, RSI ordering, and positive limits are enforced by the same code the signals use"
      >
        <form onSubmit={save} className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {EDITABLE.map((f) => (
            <Field key={f.key} label={f.label} htmlFor={`set-${f.key}`}>
              {f.type === 'boolean' ? (
                <Select
                  id={`set-${f.key}`}
                  value={current(f.key)}
                  disabled={demo}
                  onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                >
                  <option value="">—</option>
                  <option value="true">true</option>
                  <option value="false">false</option>
                </Select>
              ) : (
                <TextInput
                  id={`set-${f.key}`}
                  value={current(f.key)}
                  disabled={demo}
                  onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                  inputMode="decimal"
                />
              )}
            </Field>
          ))}
        </form>

        {!demo && (
          <button
            type="button"
            onClick={save}
            disabled={saving}
            className="mt-5 inline-flex items-center gap-2 rounded-[10px] border border-iris-500/50 bg-iris-500/15 px-4 py-2.5 text-sm font-medium text-mist-100 transition-all duration-150 hover:bg-iris-500/25 active:scale-[0.98] disabled:opacity-50"
          >
            {saving ? 'Validating…' : 'Validate & save'}
          </button>
        )}

        {msg && (
          <p
            className={`mt-4 text-sm ${msg.ok ? 'text-profit-300' : 'text-loss-300'}`}
            role={msg.ok ? 'status' : 'alert'}
          >
            {msg.text}
          </p>
        )}

        <p className="mt-4 max-w-3xl text-[13px] leading-relaxed text-mist-500">
          Invalid values are rejected with an explanation and nothing is saved half-way. The previous
          configuration file is backed up automatically on every successful write. No broker credentials
          exist in this system — there is nothing to configure for trading, because there is no trading.
        </p>
      </Section>
    </div>
  );
}
