/**
 * Unified data source: real backend client by default, isolated DEMO
 * fixtures when VITE_DEMO=true. Demo responses are always flagged and
 * can never reach production storage (demo has no write paths except a
 * fake local acknowledge for record()).
 */
import { api, type PositionInput } from './client';
import { demo } from './demo';

export const isDemo = (): boolean =>
  (import.meta.env.VITE_DEMO as string | undefined) === 'true';

const D = () => isDemo();

export const ds = {
  demo: D(),
  health: () => (D() ? Promise.resolve({ status: 'ok', provider: 'demo', strategy: 'demo', strategy_version: '0.0.0', mode: 'demo' }) : api.health()),
  watchlist: () => (D() ? demo.watchlist() : api.watchlist()),
  addWatch: (symbol: string, exchange: string) =>
    D() ? Promise.resolve({ added: { symbol, exchange, added_at: new Date().toISOString() } }) : api.addWatch(symbol, exchange),
  removeWatch: (symbol: string, exchange: string) =>
    D() ? Promise.resolve({ removed: { symbol, exchange, added_at: '' } }) : api.removeWatch(symbol, exchange),
  marketStatus: () => (D() ? demo.marketStatus() : api.marketStatus()),
  bars: (symbol: string, exchange = 'NSE', limit = 365) => (D() ? demo.bars() : api.bars(symbol, exchange, limit)),
  analysis: (symbol: string, exchange = 'NSE') => (D() ? demo.analysis() : api.analysis(symbol, exchange)),
  series: (symbol: string, exchange = 'NSE') => (D() ? demo.series() : api.series(symbol, exchange)),
  evaluate: (symbol: string, exchange = 'NSE', position?: PositionInput) =>
    D() ? demo.evaluate() : api.evaluate(symbol, exchange, position),
  record: (result: Parameters<typeof api.record>[0]) =>
    D() ? Promise.resolve({ id: -1, inserted: true }) : api.record(result),
  history: (limit = 50) => (D() ? demo.history() : api.history(limit)),
  strategy: () => (D() ? demo.strategy() : api.strategy()),
  config: () => (D() ? demo.config() : api.config()),
  paperSummary: () => (D() ? demo.paperSummary() : api.paperSummary()),
  dailyReport: () => (D() ? demo.dailyReport() : api.dailyReport()),
  mlReport: (symbol: string) => (D() ? demo.mlReport(symbol) : api.mlReport(symbol)),
  howItWorks: () => (D() ? demo.howItWorks() : api.howItWorks()),
  learningSummary: () => (D() ? demo.learningSummary() : api.learningSummary()),
  updateStrategy: (patch: Record<string, unknown>) =>
    D()
      ? Promise.reject(new Error('Configuration edits are disabled in DEMO mode.'))
      : api.updateStrategy(patch),
};
