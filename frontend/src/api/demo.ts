/**
 * Isolated DEMO fixtures for frontend development.
 *
 * Rules: every payload carries `demo: true`; nothing here is ever written
 * to the real database or presented without a DEMO badge. The real client
 * (client.ts) is the only path to production data.
 */
import type {
  AnalysisReport,
  BarsResponse,
  HistoryRow,
  MarketStatusItem,
  MarketStatusResponse,
  SafeConfig,
  SeriesResponse,
  SignalResult,
  StrategyInfo,
  WatchItem,
} from './types';

export const DEMO = true;

function closes(n: number): number[] {
  const out: number[] = [];
  let p = 100;
  for (let i = 0; i < n; i++) {
    p += Math.sin(i / 5) * 2 + 0.4;
    out.push(Math.round(p * 100) / 100);
  }
  return out;
}

const C = closes(80);
const T0 = Date.parse('2026-09-01T00:00:00Z');
const ts = (i: number) => new Date(T0 + i * 86400000).toISOString();

const demoBars = C.map((c, i) => ({
  symbol: 'DEMO',
  exchange: 'NSE',
  timestamp: ts(i),
  open: c - 0.5,
  high: c + 1,
  low: c - 1,
  close: c,
  volume: 100000 + i * 1000,
  source: 'demo',
  frequency: '1d',
  retrieved_at: new Date().toISOString(),
}));

const delay = <T>(v: T, ms = 250): Promise<T> => new Promise((r) => setTimeout(() => r(v), ms));

export const demo = {
  flag: true as const,
  watchlist: () =>
    delay({ watchlist: [{ symbol: 'DEMO', exchange: 'NSE', added_at: ts(0) }] as WatchItem[] }),
  marketStatus: (): Promise<MarketStatusResponse> =>
    delay({
      provider: 'demo',
      items: [
        {
          symbol: 'DEMO', exchange: 'NSE', has_data: true, close: C[C.length - 1],
          timestamp: ts(C.length - 1), source: 'demo', frequency: '1d',
          freshness: 'demo fixture (not real)', stale: true,
          provisional: false, stale_vs_trading_day: false,
          latest_session: null, trading_days_behind: null,
        },
      ] as MarketStatusItem[],
      last_completed_session: undefined,
      stale_vs_trading_day: false,
      stale_symbols: [],
      provisional_symbols: [],
    }),
  bars: (): Promise<BarsResponse> =>
    delay({
      symbol: 'DEMO', exchange: 'NSE', source: 'demo', frequency: '1d',
      count: demoBars.length, bars: demoBars, latest: demoBars[demoBars.length - 1],
      notice: 'DEMO fixture — not real market data.',
    }),
  series: (): Promise<SeriesResponse> =>
    delay({
      symbol: 'DEMO', count: C.length, timestamps: C.map((_, i) => ts(i)),
      close: C, high: C.map((c) => c + 1), low: C.map((c) => c - 1),
      volume: C.map((_, i) => 100000 + i * 1000),
      sma_short: C.map((_, i) => (i >= 19 ? C.slice(i - 19, i + 1).reduce((a, b) => a + b, 0) / 20 : null)),
      sma_long: C.map(() => null),
      rsi: C.map((_, i) => (i >= 14 ? 55 + Math.sin(i) * 10 : null)),
      macd: C.map((_, i) => (i >= 25 ? Math.sin(i / 4) : null)),
      macd_signal: C.map((_, i) => (i >= 33 ? Math.sin(i / 4) * 0.9 : null)),
      macd_hist: C.map((_, i) => (i >= 33 ? Math.sin(i / 4) * 0.1 : null)),
      atr: C.map((_, i) => (i >= 13 ? 2.1 : null)),
      vol_avg: C.map((_, i) => (i >= 20 ? 100000 + i * 1000 : null)),
    }),
  analysis: (): Promise<AnalysisReport> =>
    delay({
      symbol: 'DEMO', exchange: 'NSE', data_source: 'demo', frequency: '1d',
      bar_count: C.length, latest_timestamp: ts(C.length - 1), latest_close: C[C.length - 1],
      data_freshness: 'demo fixture (not real)', stale: true,
      sma_short: C.slice(-20).reduce((a, b) => a + b, 0) / 20, sma_long: null,
      rsi: 58.2, macd: 0.42, macd_signal: 0.31, macd_histogram: 0.11, atr: 2.1,
      volume_ratio: 1.1, volume_average: 150000,
      trend: 'Demo trend text (not a real read).',
      momentum: 'Demo momentum text (not a real read).',
      warnings: ['DEMO fixture — indicator values are illustrative, not real.'],
      parameters: { sma_short: 20, sma_long: 50 },
      analysis_timestamp: new Date().toISOString(),
      disclaimer: 'DEMO — not a real analysis.',
    }),
  evaluate: (): Promise<SignalResult> =>
    delay({
      symbol: 'DEMO', exchange: 'NSE', signal: 'NO-TRADE',
      strategy_name: 'demo', strategy_version: '0.0.0',
      evaluated_at: new Date().toISOString(), market_data_timestamp: ts(C.length - 1),
      data_source: 'demo', data_freshness: 'demo fixture (not real)',
      indicators: { close: C[C.length - 1] },
      conditions_passed: [], conditions_failed: [],
      risk_checks: [], rule_completion: 0, rule_count: '0/0 (DEMO)',
      illustrative_qty: null, reason: 'DEMO fixture — not a real recommendation.',
      explanation: 'DEMO fixture. Never treat demo output as a recommendation.',
      warnings: ['DEMO MODE — sample data only.'],
      disclaimer: 'DEMO — not real.',
      execution_status: 'NOT EXECUTED — USER DECISION REQUIRED',
    }),
  history: (): Promise<{ signals: HistoryRow[] }> => delay({ signals: [] }),
  strategy: (): Promise<StrategyInfo> =>
    delay({
      name: 'demo', version: '0.0.0', experimental: true, backtested: false,
      entry: {}, exit: {}, risk: {},
      notice: 'DEMO fixture — see the real Strategy page with VITE_DEMO=false.',
    }),
  config: (): Promise<SafeConfig> =>
    delay({
      app: { name: 'MyStockBot (DEMO)', mode: 'demo', timezone: 'Asia/Kolkata' },
      data: { provider: 'demo' },
      analysis: {}, strategy: { name: 'demo', version: '0.0.0', entry: {}, exit: {} }, risk: {},
    }),
};
