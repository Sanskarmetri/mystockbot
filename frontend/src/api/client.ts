/** Real backend client. Throws ApiError on HTTP errors. */
import type {
  AnalysisReport,
  BarsResponse,
  DailyReportResponse,
  HistoryRow,
  HowItWorksResponse,
  LearningSummaryResponse,
  MarketStatusResponse,
  MLViewResponse,
  PaperSummary,
  SafeConfig,
  SeriesResponse,
  SignalResult,
  StrategyInfo,
  WatchItem,
} from './types';

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || '';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${BASE}${path}`, {
      headers: { 'Content-Type': 'application/json' },
      ...init,
    });
  } catch (e) {
    throw new ApiError(0, `Backend unreachable at ${BASE || '(proxy)'} — is the API running? (${String(e)})`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = (await res.json()) as { detail?: unknown };
      if (typeof body.detail === 'string') detail = body.detail;
    } catch {
      /* keep statusText */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

export interface PositionInput {
  symbol: string;
  exchange: 'NSE' | 'BSE';
  entry_price: number;
  quantity: number;
  entry_timestamp: string;
}

export const api = {
  health: () => req<{ status: string; provider: string; strategy: string; strategy_version: string; mode: string }>('/api/health'),
  watchlist: () => req<{ watchlist: WatchItem[] }>('/api/watchlist'),
  addWatch: (symbol: string, exchange: string) =>
    req<{ added: WatchItem }>('/api/watchlist', { method: 'POST', body: JSON.stringify({ symbol, exchange }) }),
  removeWatch: (symbol: string, exchange: string) =>
    req<{ removed: WatchItem }>(`/api/watchlist/${encodeURIComponent(symbol)}?exchange=${encodeURIComponent(exchange)}`, { method: 'DELETE' }),
  marketStatus: () => req<MarketStatusResponse>('/api/market/status'),
  bars: (symbol: string, exchange = 'NSE', limit = 365) =>
    req<BarsResponse>(`/api/market/bars?symbol=${encodeURIComponent(symbol)}&exchange=${encodeURIComponent(exchange)}&limit=${limit}`),
  analysis: (symbol: string, exchange = 'NSE') =>
    req<AnalysisReport>(`/api/analysis?symbol=${encodeURIComponent(symbol)}&exchange=${encodeURIComponent(exchange)}`),
  series: (symbol: string, exchange = 'NSE') =>
    req<SeriesResponse>(`/api/analysis/series?symbol=${encodeURIComponent(symbol)}&exchange=${encodeURIComponent(exchange)}`),
  evaluate: (symbol: string, exchange = 'NSE', position?: PositionInput) =>
    req<SignalResult>('/api/signals/evaluate', {
      method: 'POST',
      body: JSON.stringify({ symbol, exchange, position: position ?? null }),
    }),
  record: (result: SignalResult) =>
    req<{ id: number; inserted: boolean }>('/api/signals/record', {
      method: 'POST',
      body: JSON.stringify({ result }),
    }),
  history: (limit = 50) => req<{ signals: HistoryRow[] }>(`/api/signals/history?limit=${limit}`),
  strategy: () => req<StrategyInfo>('/api/strategy'),
  config: () => req<SafeConfig>('/api/config'),
  updateStrategy: (patch: Record<string, unknown>) =>
    req<SafeConfig>('/api/config/strategy', { method: 'PUT', body: JSON.stringify(patch) }),
  paperSummary: () => req<PaperSummary>('/api/paper/summary'),
  dailyReport: () => req<DailyReportResponse>('/api/analysis/report'),
  mlReport: (symbol: string) =>
    req<MLViewResponse>(`/api/ml/report?symbol=${encodeURIComponent(symbol)}`),
  howItWorks: () => req<HowItWorksResponse>('/api/ml/how-it-works'),
  learningSummary: () => req<LearningSummaryResponse>('/api/learning/summary'),
};
