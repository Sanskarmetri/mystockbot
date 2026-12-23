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

export interface DailyReportRisk {
  basis: string;
  entry_price: number | null;
  atr: number | null;
  atr_stop_mult: number;
  stop_distance: number | null;
  stop_loss: number | null;
  risk_per_share: number | null;
  risk_budget: number;
  risk_per_trade_pct: number;
  reward_to_risk: number;
  target_price: number | null;
  target_gain_per_share: number | null;
  position_size: number;
  position_value: number;
  position_pct_of_account: number;
  notes: string[];
}

export interface DailyReportEntry {
  rank: number | null;
  status: 'ranked' | 'excluded_provisional' | 'excluded_no_data' | string;
  excluded_from_ranking: boolean;
  exclusion_reason: string | null;
  symbol: string;
  exchange: string;
  signal: Signal | null;
  rules_passed: number;
  rules_total: number;
  rule_count: string;
  rule_completion: number;
  trend_strength: number | null;
  latest_close: number | null;
  latest_timestamp: string | null;
  data_freshness: string;
  stale: boolean;
  provisional: boolean;
  reason: string;
  explanation: string;
  reasons: string[];
  conditions_passed: ConditionResult[];
  conditions_failed: ConditionResult[];
  risk_checks: RiskCheckResult[];
  indicators: Record<string, number | null>;
  risk: DailyReportRisk;
  warnings: string[];
}

export interface DailyReportResponse {
  demo?: boolean;
  generated_at: string;
  disclaimer: string;
  settings: {
    account_size: number;
    risk_per_trade_pct: number;
    reward_to_risk: number;
    atr_stop_mult: number;
    risk_budget: number;
  };
  ranked: DailyReportEntry[];
  excluded: DailyReportEntry[];
  provisional_symbols: string[];
  missing_symbols: string[];
  warnings: string[];
}

export interface MLMetrics {
  model?: string;
  label?: string;
  return_pct: number;
  strategy_return_pct?: number;
  gross_return_pct?: number;
  cost_pct_per_trade?: number;
  max_drawdown_pct: number;
  win_rate_pct: number;
  trades: number;
  periods: number;
  oos_accuracy?: number | null;
  oos_precision?: number | null;
  test_predictions?: number;
  predicted_positive?: number;
  actual_positive?: number;
  folds?: number;
  long_signals_in_schedule?: number;
  buy_signals_in_schedule?: number;
  effective_sample_size?: number;
  effective_correct?: number;
  effective_accuracy?: number;
  p_value_raw?: number;
  p_value_adjusted?: number;
  p_value_corrected?: number;
  significant_after_correction?: boolean;
}

export interface MLMultipleTestingGate {
  method?: string;
  correction?: string;
  alpha?: number;
  family_size?: number;
  raw_gate_pass?: boolean;
  corrected_gate_pass?: boolean;
  best_model?: string | null;
  best_model_p_value_raw?: number | null;
  best_model_p_value_adjusted?: number | null;
  significant_after_correction?: boolean;
  raw?: {
    gate_pass?: boolean;
    best_model?: string | null;
    p_value_raw?: number | null;
  };
  corrected?: {
    gate_pass?: boolean;
    best_model?: string | null;
    p_value_adjusted?: number | null;
    significant_after_correction?: boolean;
  };
}

export interface MLBaselineWindowShare {
  windows_beaten: number;
  windows_total: number;
  share: number;
  share_pct: number;
}

export interface MLFoldRobustness {
  fold?: number;
  test_start_date?: string;
  test_end_date?: string;
  rebalance_periods?: number;
  best_model_return_pct?: number | null;
  baseline_returns_pct?: Record<string, number>;
  beats_baselines?: Record<string, boolean>;
}

export interface MLWindowRobustness {
  best_model?: string | null;
  walk_forward_windows: number;
  windows_total?: number;
  baselines: Record<string, MLBaselineWindowShare>;
  baseline_win_share_pct?: Record<string, number>;
  effective_sample_size: number;
  overlap_adjusted_effective_sample_size?: number;
  horizon_days?: number;
  effective_sample_size_definition?: string;
  folds?: MLFoldRobustness[];
}

export interface MLWalkForwardWindow {
  fold: number;
  train_start_date: string;
  train_end_date: string;
  gap_start_date: string;
  gap_end_date: string;
  test_start_date: string;
  test_end_date: string;
  train_size: number;
  gap_size: number;
  test_size: number;
}

export interface MLViewResponse {
  demo?: boolean;
  symbol: string;
  exchange?: string | null;
  available?: boolean;
  status?: string;
  show_ml_view: boolean;
  message: string;
  detail?: string | null;
  disclaimer: string;
  generated_at?: string | null;
  best_model?: string | null;
  models?: Record<string, MLMetrics>;
  baselines?: Record<string, MLMetrics>;
  best_model_metrics?: MLMetrics;
  data?: {
    stored_rows?: number;
    feature_rows?: number;
    aligned_feature_rows?: number;
    feature_start_date?: string;
    feature_end_date?: string;
    positive_label_rate?: number;
  };
  walk_forward?: {
    folds?: number;
    min_train_days?: number;
    test_days?: number;
    gap_days?: number;
    effective_gap_days?: number;
    horizon_days?: number;
    windows?: MLWalkForwardWindow[];
  };
  settings?: Record<string, unknown>;
  first_test_date?: string;
  last_test_date?: string;
  rebalance_periods?: number;
  raw_show_ml_view?: boolean;
  raw_gate_pass?: boolean;
  corrected_gate_pass?: boolean;
  survivorship_bias_warning?: string;
  multiple_testing?: MLMultipleTestingGate | null;
  window_robustness?: MLWindowRobustness | null;
  frozen_forward_test?: FrozenForwardMetadata | null;
}

/* ---------- Paper vs Index (virtual money only) ---------- */
export interface PaperFees {
  turnover: number;
  brokerage: number;
  stt: number;
  exchange_txn: number;
  sebi: number;
  stamp_duty: number;
  gst: number;
  total: number;
}

export interface PaperSnapshot {
  month: string;
  date: string;
  contribution: number;
  invested: number;
  cash: number;
  market_value: number;
  value: number;
  return_pct: number;
  drawdown_pct: number;
}

export interface PaperHolding {
  symbol: string;
  exchange: string;
  units: number;
  last_close: number;
  value: number;
}

export interface PaperTrade {
  track: 'index' | 'picks';
  month: string;
  trade_date: string;
  symbol: string;
  exchange: string;
  side: string;
  quantity: number;
  price: number;
  close_price: number;
  gross_value: number;
  fees: PaperFees;
  fees_total: number;
  slippage_cost: number;
  total_cost: number;
  contribution: number;
  rules_passed?: number;
  rules_total?: number;
  signal?: Signal;
  trend_strength?: number;
}

export interface PaperTrack {
  key: 'index' | 'picks';
  label: string;
  benchmark: boolean;
  symbol: string | null;
  exchange: string | null;
  invested: number;
  current_value: number;
  return_pct: number;
  max_drawdown_pct: number;
  months_contributed: number;
  fees_total: number;
  slippage_total: number;
  costs_total: number;
  holdings: PaperHolding[];
  snapshots: PaperSnapshot[];
}

export interface FrozenForwardSymbolStats {
  symbol: string;
  exchange?: string;
  model?: string;
  status?: string;
  first_forward_date?: string;
  latest_forward_date?: string;
  predictions?: number;
  effective_sample_size?: number;
  periods?: number;
  active_trades?: number;
  winning_trades?: number;
  win_rate_pct?: number;
  oos_accuracy?: number;
  net_return_pct?: number;
  last_signal?: string;
  latest_date?: string;
}

export interface FrozenForwardMetadata {
  status?: string;
  frozen_on?: string | null;
  frozen_at?: string | null;
  artifact_path?: string;
  metadata_path?: string;
  artifact_sha256?: string;
  models_saved?: number;
  horizon_days?: number;
  evaluation_rule?: string;
  message?: string | null;
}

export interface FrozenForwardTest {
  status?: 'ok' | 'awaiting_forward_data' | 'unavailable' | 'not_frozen' | string;
  frozen_on?: string | null;
  frozen_at?: string | null;
  days_of_live_oos?: number;
  status_label?: string | null;
  message?: string | null;
  evaluation_rule?: string;
  horizon_days?: number;
  transaction_cost_pct?: number;
  models_frozen?: number;
  evaluated_symbols?: FrozenForwardSymbolStats[];
  awaiting_symbols?: Array<{ symbol: string; exchange?: string; reason?: string }>;
  predictions?: Array<Record<string, unknown>>;
  summary?: {
    symbols_with_forward_outcomes?: number;
    symbols_awaiting?: number;
    evaluated_predictions?: number;
    periods?: number;
    active_trades?: number;
    win_rate_pct?: number;
    oos_accuracy?: number;
    mean_symbol_net_return_pct?: number;
  };
  disclaimer?: string;
  demo?: boolean;
}

export interface PaperSummary {
  demo?: boolean;
  status: 'ok' | 'insufficient_data';
  disclaimer: string;
  as_of_date: string | null;
  monthly_contribution: number;
  tracks: { index: PaperTrack; picks: PaperTrack };
  benchmark: PaperTrack;
  leader: 'index' | 'picks' | 'tie' | 'insufficient_data';
  index_ahead: boolean;
  summary_line: string;
  behind_message: string;
  trades: PaperTrade[];
  warnings: string[];
  frozen_forward_test?: FrozenForwardTest;
  config: {
    monthly_contribution: number;
    index_symbol: string;
    index_exchange: string;
    top_n: number;
    start_date: string | null;
    costs: Record<string, number>;
    index_costs: Record<string, number>;
  };
}

/* ---------- How it works: observability & education (additive) ---------- */
export interface PipelineStageMemory {
  tracemalloc_peak_mb?: number;
  tracemalloc_increment_mb?: number;
  tracemalloc_current_mb?: number;
  process_max_rss_mb?: number;
  process_max_rss_increment_mb?: number;
}

export interface PipelineStageOperation {
  calls?: number;
  wall_time_seconds?: number;
  rows_in?: number;
  rows_out?: number;
  row_counts?: Record<string, number>;
}

export interface PipelineStageProfile {
  status?: 'measured' | 'not_run' | string;
  calls?: number;
  wall_time_seconds?: number;
  rows_in?: number;
  rows_out?: number;
  row_counts?: Record<string, number>;
  memory?: PipelineStageMemory;
  operations?: Record<string, PipelineStageOperation>;
}

export interface PipelineProfile {
  available?: boolean;
  demo?: boolean;
  schema_version?: number;
  generated_at?: string;
  disclaimer?: string;
  measurement?: Record<string, string>;
  environment?: Record<string, string | number | null>;
  stage_order?: string[];
  total_wall_time_seconds?: number;
  instrumented_stages_wall_time_seconds?: number;
  stages?: Record<string, PipelineStageProfile>;
  status?: string;
  message?: string;
}

export interface FeatureInfo {
  name: string;
  description: string;
}

export interface FeatureImportance {
  rank?: number;
  feature: string;
  description?: string;
  importance_mean: number;
  importance_std?: number;
  unit?: string;
}

export interface ExplainabilityModel {
  model: string;
  method?: string;
  scoring?: string;
  n_repeats?: number;
  random_state?: number;
  test_rows?: number;
  test_accuracy?: number | null;
  test_precision?: number | null;
  feature_importances: FeatureImportance[];
}

export interface ExplainabilityExampleFeature {
  feature: string;
  description?: string;
  value: number | null;
  training_mean?: number | null;
  training_std?: number | null;
  z_score?: number | null;
  importance_mean?: number;
  log_odds_contribution?: number | null;
}

export interface ExplainabilityExample {
  date: string;
  row_index?: number;
  selection_reason?: string;
  predicted_label: number;
  actual_label: number;
  predicted_probability?: number | null;
  correct: boolean;
  forward_return_pct?: number | null;
  benchmark_forward_return_pct?: number | null;
  driving_features_basis?: string;
  driving_features: ExplainabilityExampleFeature[];
}

export interface MLExplainability {
  available?: boolean;
  demo?: boolean;
  status?: string;
  symbol?: string;
  exchange?: string;
  generated_at?: string;
  disclaimer?: string;
  methodology?: string;
  importance_is_not_causation?: string;
  target_horizon_days?: number;
  selection_source?: string;
  best_model?: string | null;
  chosen_model?: string | null;
  feature_list?: FeatureInfo[];
  models?: Record<string, ExplainabilityModel>;
  chosen_model_metrics?: {
    test_accuracy?: number | null;
    test_precision?: number | null;
    test_rows?: number;
  };
  fold?: {
    fold?: number;
    train_start_date?: string;
    train_end_date?: string;
    test_start_date?: string;
    test_end_date?: string;
    train_rows?: number;
    test_rows?: number;
    gap_rows?: number;
    horizon_days?: number;
  };
  examples?: ExplainabilityExample[];
  data?: Record<string, unknown>;
  settings?: Record<string, unknown>;
  message?: string;
}

export interface LeakageDemoResult {
  label?: string;
  rule_followed?: string;
  rule_broken?: string;
  accuracy?: number | null;
  precision?: number | null;
  test_rows?: number;
  train_rows?: number;
  folds?: number;
  model?: string;
  leaked_feature?: string;
  leaky_method?: string;
  accuracy_inflation_vs_honest?: number | null;
}

export interface LeakageDemo {
  available?: boolean;
  demo?: boolean;
  what_not_to_do?: boolean;
  status?: string;
  symbol?: string;
  exchange?: string;
  model?: string;
  generated_at?: string;
  warning?: string;
  takeaway?: string;
  data?: Record<string, unknown>;
  results?: Record<string, LeakageDemoResult>;
  inflation_summary?: {
    honest_accuracy?: number | null;
    random_shuffle_inflation?: number | null;
    future_feature_inflation?: number | null;
  };
  message?: string;
}

export interface ScaleBenchmarkRow {
  rows: number;
  output_rows?: number;
  repeats?: number;
  timings_seconds: Record<string, number>;
  raw_timings_seconds?: Record<string, number[]>;
  rows_per_second?: Record<string, number | null>;
  max_abs_diff_vs_numpy?: Record<string, number | null>;
  allclose_vs_numpy?: Record<string, boolean>;
  verified_equal?: boolean;
}

export interface ScaleBenchmark {
  available?: boolean;
  demo?: boolean;
  status?: string;
  generated_at?: string;
  synthetic?: boolean;
  warning?: string;
  feature?: Record<string, unknown>;
  methods?: Record<string, string>;
  environment?: Record<string, string | number | null>;
  sizes?: number[];
  results?: ScaleBenchmarkRow[];
  message?: string;
}

export interface LearningStage {
  key: string;
  title: string;
  code_file: string;
  what_happens: string;
}

/* ---------- Learning dashboard (additive, artifact-only) ---------- */
export interface LearningSectionBase {
  available: boolean;
  status: string;
  message?: string | null;
  demo?: boolean;
  source?: string;
  generated_at?: string | null;
  takeaway?: string;
  disclaimer?: string | null;
}

export interface LearningDailyML extends LearningSectionBase {
  chance_note?: string;
  combinations_tested?: number | null;
  tests?: number | null;
  raw_passing_count?: number | null;
  corrected_passing_count?: number | null;
  raw_passing_symbols?: string[];
  corrected_passing_symbols?: string[];
  withheld_after_correction?: string[];
  multiple_testing?: Record<string, unknown>;
  survivorship_bias_warning?: string | null;
}

export interface LearningLeakageDemo extends LearningSectionBase {
  what_not_to_do?: boolean;
  warning?: string | null;
  artifact_takeaway?: string | null;
  symbol?: string | null;
  exchange?: string | null;
  model?: string | null;
  honest_accuracy?: number | null;
  inflation_summary?: {
    honest_accuracy?: number | null;
    random_shuffle_inflation?: number | null;
    future_feature_inflation?: number | null;
  };
  results?: Record<string, LeakageDemoResult>;
}

export interface LearningIntradayModel {
  model: string;
  gross_return_pct?: number | null;
  net_return_pct?: number | null;
  cost_drag_pct?: number | null;
  mean_gross_return_pct?: number | null;
  mean_return_pct?: number | null;
  mean_cost_drag_pct?: number | null;
  mean_oos_accuracy?: number | null;
  symbols?: number | null;
  total_trades?: number | null;
  total_turnover_inr?: number | null;
  mean_effective_sample_size?: number | null;
}

export interface LearningIntradaySample {
  symbols?: number | null;
  sessions?: number | Record<string, number> | null;
  sessions_per_symbol?: Record<string, number>;
  symbol_names?: string[];
  bars_fetched?: number | null;
}

export interface LearningIntraday extends LearningSectionBase {
  combinations_tested?: number | null;
  symbols_requested?: number | null;
  evaluated_symbols?: number | null;
  by_model?: Record<string, LearningIntradayModel>;
  multiple_testing?: Record<string, unknown>;
  sample?: LearningIntradaySample;
  provider?: Record<string, unknown>;
}

export interface LearningTimingStage {
  key: string;
  label?: string;
  status?: string;
  calls?: number | null;
  wall_time_seconds?: number | null;
  rows_in?: number | null;
  rows_out?: number | null;
  row_counts?: Record<string, number>;
  memory?: Record<string, number | null>;
  operations?: Record<string, unknown>;
}

export interface LearningProfile extends LearningSectionBase {
  stage_order?: string[];
  stages?: Record<string, LearningTimingStage>;
  total_wall_time_seconds?: number | null;
  instrumented_stages_wall_time_seconds?: number | null;
  environment?: Record<string, string | number | null>;
  measurement?: Record<string, string>;
}

export interface LearningScaleRow {
  rows: number;
  output_rows?: number | null;
  repeats?: number | null;
  timings_seconds?: Record<string, number | null>;
  rows_per_second?: Record<string, number | null>;
  verified_equal?: boolean;
}

export interface LearningScaleBenchmark extends LearningSectionBase {
  chart_scale?: string;
  synthetic?: boolean;
  warning?: string | null;
  feature?: Record<string, unknown>;
  methods?: Record<string, string>;
  sizes?: number[];
  results?: LearningScaleRow[];
}

export interface LearningFrozenPaperTrack {
  key?: string;
  label?: string | null;
  symbol?: string | null;
  exchange?: string | null;
  invested?: number | null;
  current_value?: number | null;
  return_pct?: number | null;
  max_drawdown_pct?: number | null;
  months_contributed?: number | null;
}

export interface LearningFrozenPaper {
  available: boolean;
  status: string;
  message?: string | null;
  detail?: string | null;
  paper_status?: string | null;
  as_of_date?: string | null;
  leader?: string | null;
  index_ahead?: boolean;
  summary_line?: string | null;
  monthly_contribution?: number | null;
  benchmark_symbol?: string | null;
  benchmark?: LearningFrozenPaperTrack;
  picks?: LearningFrozenPaperTrack;
  tracks?: { index?: LearningFrozenPaperTrack; picks?: LearningFrozenPaperTrack };
  benchmark_return_pct?: number | null;
  picks_return_pct?: number | null;
}

export interface LearningFrozenForward extends LearningSectionBase {
  frozen_on?: string | null;
  frozen_at?: string | null;
  days_of_live_oos?: number;
  status_label?: string | null;
  evaluation_status?: string;
  evaluation_rule?: string | null;
  horizon_days?: number | null;
  transaction_cost_pct?: number | null;
  models_frozen?: number | null;
  artifact_sha256?: string | null;
  summary?: Record<string, number | null> | null;
  evaluated_symbols?: FrozenForwardSymbolStats[];
  awaiting_symbols?: Array<{ symbol: string; exchange?: string; reason?: string }>;
  paper?: LearningFrozenPaper;
}

export interface LearningLimits extends LearningSectionBase {
  survivorship_bias_warning?: string | null;
  survivorship_warning?: string | null;
  intraday_sessions?: number | null;
  intraday_symbols?: number | null;
  small_intraday_sample?: LearningSectionBase & {
    sessions?: number | Record<string, number> | null;
    symbols?: number | null;
    sessions_per_symbol?: Record<string, number>;
    symbol_names?: string[];
    bars_fetched?: number | null;
  };
  yahoo_source?: LearningSectionBase & {
    name?: string;
    unofficial?: boolean;
    limit_note?: string | null;
    note?: string;
  };
  explainability?: LearningSectionBase & {
    symbol?: string | null;
    chosen_model?: string | null;
    importance_is_not_causation?: string | null;
  };
}

export interface LearningSummaryResponse {
  available: boolean;
  demo?: boolean;
  generated_at?: string;
  disclaimer: string;
  data_policy?: string;
  what_would_change_my_mind?: string[];
  daily_ml: LearningDailyML;
  leakage_demo: LearningLeakageDemo;
  intraday: LearningIntraday;
  pipeline_profile: LearningProfile;
  where_time_goes?: LearningProfile;
  scale_benchmark: LearningScaleBenchmark;
  frozen_forward_test: LearningFrozenForward;
  limits: LearningLimits;
  explainability?: MLExplainability;
  sections?: Record<string, unknown>;
}

export interface HowItWorksResponse {
  available: boolean;
  demo?: boolean;
  generated_at?: string;
  disclaimer: string;
  pipeline_profile: PipelineProfile;
  explainability: MLExplainability;
  leakage_demo: LeakageDemo;
  scale_benchmark: ScaleBenchmark;
  learning_guide?: LearningStage[];
}
