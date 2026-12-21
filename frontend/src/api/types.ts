/** Typed mirrors of the FastAPI responses. Keep in sync with src/api/app.py. */

export type Signal = 'BUY' | 'SELL' | 'HOLD' | 'NO-TRADE';

export interface WatchItem {
  symbol: string;
  exchange: 'NSE' | 'BSE';
  added_at: string;
}

export interface MarketStatusItem {
  symbol: string;
  exchange: string;
  has_data: boolean;
  close: number | null;
  timestamp: string | null;
  source: string;
  frequency: string;
  freshness: string;
  stale: boolean;
  /** Additive: latest bar fetched before 15:30 IST on its own session date. */
  provisional?: boolean;
  /** Additive: latest bar is >= 1 completed NSE session behind. */
  stale_vs_trading_day?: boolean;
  latest_session?: string | null;
  trading_days_behind?: number | null;
}

export interface MarketStatusResponse {
  provider: string;
  items: MarketStatusItem[];
  /** Additive top-level fields (optional for backward compatibility). */
  last_completed_session?: string;
  stale_vs_trading_day?: boolean;
  stale_symbols?: string[];
  provisional_symbols?: string[];
}

export interface Bar {
  symbol: string;
  exchange: string;
  timestamp: string;
  open: number;
  high: number;
  low: number;
  close: number;
  volume: number;
  source: string;
  frequency: string;
  retrieved_at: string;
}

export interface BarsResponse {
  symbol: string;
  exchange: string;
  source: string;
  frequency: string;
  count: number;
  bars: Bar[];
  latest: Bar | null;
  notice: string;
}

export interface AnalysisReport {
  symbol: string;
  exchange: string;
  data_source: string;
  frequency: string;
  bar_count: number;
  latest_timestamp: string | null;
  latest_close: number | null;
  data_freshness: string;
  stale: boolean;
  sma_short: number | null;
  sma_long: number | null;
  rsi: number | null;
  macd: number | null;
  macd_signal: number | null;
  macd_histogram: number | null;
  atr: number | null;
  volume_ratio: number | null;
  volume_average: number | null;
  trend: string;
  momentum: string;
  warnings: string[];
  parameters: Record<string, number>;
  analysis_timestamp: string;
  disclaimer: string;
}

export interface SeriesResponse {
  symbol: string;
  count: number;
  timestamps: string[];
  close: (number | null)[];
  high: (number | null)[];
  low: (number | null)[];
  volume: (number | null)[];
  sma_short: (number | null)[];
  sma_long: (number | null)[];
  rsi: (number | null)[];
  macd: (number | null)[];
  macd_signal: (number | null)[];
  macd_hist: (number | null)[];
  atr: (number | null)[];
  vol_avg: (number | null)[];
}

export interface ConditionResult {
  name: string;
  passed: boolean;
  mandatory: boolean;
  detail: string;
}

export interface RiskCheckResult {
  name: string;
  passed: boolean;
  evaluated: boolean;
  detail: string;
}

export interface SignalResult {
  symbol: string;
  exchange: string;
  signal: Signal;
  strategy_name: string;
  strategy_version: string;
  evaluated_at: string;
  market_data_timestamp: string | null;
  data_source: string;
  data_freshness: string;
  indicators: Record<string, number | null>;
  conditions_passed: ConditionResult[];
  conditions_failed: ConditionResult[];
  risk_checks: RiskCheckResult[];
  rule_completion: number;
  rule_count: string;
  illustrative_qty: number | null;
  reason: string;
  explanation: string;
  warnings: string[];
  disclaimer: string;
  execution_status: string;
}

export interface HistoryRow {
  id: number;
  instrument: string;
  exchange: string;
  signal: string;
  strategy: string;
  strategy_version: string;
  analysis_timestamp: string;
  data_source: string;
  created_at: string;
  payload?: Record<string, unknown>;
}

export interface StrategyInfo {
  name: string;
  version: string;
  experimental: boolean;
  backtested: boolean;
  entry: Record<string, unknown>;
  exit: Record<string, unknown>;
  risk: Record<string, unknown>;
  notice: string;
}

export interface SafeConfig {
  app: Record<string, string | null>;
  data: Record<string, string | number | null>;
  analysis: Record<string, number>;
  strategy: {
    name: string;
    version: string;
    entry: Record<string, unknown>;
    exit: Record<string, unknown>;
  };
  risk: Record<string, unknown>;
}
