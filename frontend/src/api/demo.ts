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
  DailyReportEntry,
  DailyReportResponse,
  HistoryRow,
  HowItWorksResponse,
  MLMetrics,
  MLViewResponse,
  MarketStatusItem,
  MarketStatusResponse,
  PaperSnapshot,
  PaperSummary,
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
  paperSummary: (): Promise<PaperSummary> => {
    const snap = (track: 'index' | 'picks', values: number[], rets: number[]): PaperSnapshot[] =>
      values.map((value, i) => ({
        month: ['2026-10', '2026-11', '2026-12'][i],
        date: ['2026-10-30', '2026-11-30', '2026-12-21'][i],
        contribution: 1000,
        invested: 1000 * (i + 1),
        cash: 0,
        market_value: value,
        value,
        return_pct: rets[i],
        drawdown_pct: track === 'picks' && i === 0 ? 1.4 : 0,
      }));
    const idxSnaps = snap('index', [1010, 2030, 3068], [1.0, 1.5, 2.27]);
    const pickSnaps = snap('picks', [986, 1984, 3001], [-1.4, -0.8, 0.03]);
    const indexTrack: PaperSummary['tracks']['index'] = {
      key: 'index', label: 'Index SIP (Nifty 50 proxy, DEMO)', benchmark: true,
      symbol: 'NIFTYBEES', exchange: 'NSE',
      invested: 3000, current_value: 3068, return_pct: 2.27, max_drawdown_pct: 0,
      months_contributed: 3, fees_total: 0, slippage_total: 0, costs_total: 0,
      holdings: [{ symbol: 'NIFTYBEES', exchange: 'NSE', units: 10.5, last_close: 292.19, value: 3068 }],
      snapshots: idxSnaps,
    };
    const picksTrack: PaperSummary['tracks']['picks'] = {
      key: 'picks', label: 'Bot picks (DEMO)', benchmark: false, symbol: null, exchange: null,
      invested: 3000, current_value: 3001, return_pct: 0.03, max_drawdown_pct: 1.4,
      months_contributed: 3, fees_total: 54.6, slippage_total: 13.2, costs_total: 67.8,
      holdings: [{ symbol: 'DEMO', exchange: 'NSE', units: 12.1, last_close: 248.02, value: 3001 }],
      snapshots: pickSnaps,
    };
    return delay({
      demo: true,
      status: 'ok',
      disclaimer: 'Educational analysis with virtual money, not investment advice.',
      as_of_date: '2026-12-21',
      monthly_contribution: 1000,
      tracks: { index: indexTrack, picks: picksTrack },
      benchmark: indexTrack,
      leader: 'index',
      index_ahead: true,
      summary_line: 'Index SIP is ahead: 2.27% vs bot picks 0.03% (DEMO fixture).',
      behind_message: 'The index SIP is ahead. Consider keeping your real money in the index fund.',
      trades: [],
      warnings: ['DEMO fixture — synthetic illustrative values only; not real market results.'],
      frozen_forward_test: {
        status: 'ok',
        frozen_on: '2026-12-18',
        frozen_at: '2026-12-18T12:00:00Z',
        days_of_live_oos: 3,
        status_label: 'frozen on 2026-12-18, 3 days of live out-of-sample',
        evaluation_rule:
          'Only stored daily rows with session date strictly after frozen_on are evaluated by the frozen models; earlier rows are never passed to them.',
        horizon_days: 10,
        transaction_cost_pct: 0.2,
        models_frozen: 3,
        demo: true,
        evaluated_symbols: [],
        awaiting_symbols: [
          {
            symbol: 'DEMO',
            exchange: 'NSE',
            reason: 'DEMO fixture — awaiting realized post-freeze forward outcomes.',
          },
        ],
        predictions: [],
        summary: {
          symbols_with_forward_outcomes: 0,
          symbols_awaiting: 1,
          evaluated_predictions: 0,
          periods: 0,
          active_trades: 0,
          win_rate_pct: 0,
          oos_accuracy: 0,
          mean_symbol_net_return_pct: 0,
        },
        disclaimer:
          'Educational analysis, not investment advice. Past performance does not predict future results.',
      },
      config: {
        monthly_contribution: 1000, index_symbol: 'NIFTYBEES', index_exchange: 'NSE',
        top_n: 1, start_date: null, costs: {}, index_costs: {},
      },
    });
  },
  dailyReport: (): Promise<DailyReportResponse> => {
    const cond = (name: string, passed: boolean, detail: string) => ({
      name, passed, mandatory: true, detail,
    });
    const risk = (
      close: number, atr: number, passPct: number,
    ) => {
      const stop = Math.round((close - 2 * atr) * 100) / 100;
      const target = Math.round((close + 2 * (close - stop)) * 100) / 100;
      const qty = Math.floor(5000 / (close - stop));
      return {
        basis: 'long entry at latest close; ATR(14) stop; target at reward:risk',
        entry_price: close, atr, atr_stop_mult: 2, stop_distance: close - stop,
        stop_loss: stop, risk_per_share: close - stop, risk_budget: 5000,
        risk_per_trade_pct: 1, reward_to_risk: 2, target_price: target,
        target_gain_per_share: target - close, position_size: qty,
        position_value: qty * close, position_pct_of_account: (qty * close / 500000) * 100,
        notes: passPct > 0 ? [] : [],
      };
    };
    const base = (over: Partial<DailyReportEntry>): DailyReportEntry => ({
      rank: null, status: 'ranked', excluded_from_ranking: false, exclusion_reason: null,
      symbol: 'DEMO', exchange: 'NSE', signal: 'HOLD', rules_passed: 0, rules_total: 6,
      rule_count: '0/6', rule_completion: 0, trend_strength: 0, latest_close: null,
      latest_timestamp: null, data_freshness: 'DEMO', stale: false, provisional: false,
      reason: 'DEMO fixture', explanation: 'DEMO fixture — synthetic example only.',
      reasons: [], conditions_passed: [], conditions_failed: [], risk_checks: [],
      indicators: {}, risk: risk(100, 5, 0), warnings: ['DEMO fixture — synthetic example.'],
      ...over,
    });
    const demoReasons = [
      'Passed: required indicators available — all inputs finite.',
      'Passed: sufficient stored history — 80 demo bars.',
      'Passed: data freshness — DEMO fixture.',
      'Passed: trend (short SMA above long SMA) — demo SMA20 1240 vs SMA50 1180.',
      'Failed: RSI inside entry range — demo RSI outside range.',
      'Failed: MACD above signal line — demo histogram negative.',
    ];
    const ranked1 = base({
      rank: 1, symbol: 'DEMO', signal: 'BUY', rules_passed: 4, rules_total: 6,
      rule_count: '4/6', rule_completion: 4 / 6, trend_strength: 2.4,
      latest_close: 1250, latest_timestamp: '2026-12-21T10:00:00Z',
      data_freshness: 'DEMO (post-close synthetic)',
      reason: 'DEMO fixture: all mandatory entry conditions satisfied.',
      explanation: 'DEMO fixture — synthetic rule breakdown for UI preview only.',
      reasons: demoReasons,
      conditions_passed: [
        cond('data_indicators_available', true, 'all inputs finite'),
        cond('data_sufficient_history', true, '80 demo bars'),
        cond('data_fresh', true, 'DEMO fixture'),
        cond('trend_sma', true, 'demo SMA20 1240 vs SMA50 1180'),
      ],
      conditions_failed: [
        cond('rsi_range', false, 'demo RSI outside entry range'),
        cond('macd_above_signal', false, 'demo histogram negative'),
      ],
      indicators: { rsi: 58.2, atr: 25, sma_short: 1240, sma_long: 1180 },
      risk: risk(1250, 25, 1),
    });
    const ranked2 = base({
      rank: 2, symbol: 'DEMO2', signal: 'HOLD', rules_passed: 3, rules_total: 6,
      rule_count: '3/6', rule_completion: 0.5, trend_strength: 1.1,
      latest_close: 840, latest_timestamp: '2026-12-21T10:00:00Z',
      data_freshness: 'DEMO (post-close synthetic)',
      reason: 'DEMO fixture: fewer mandatory rules passed; held for watch.',
      explanation: 'DEMO fixture — synthetic rule breakdown for UI preview only.',
      reasons: [
        'Passed: required indicators available — all inputs finite.',
        'Passed: sufficient stored history — 80 demo bars.',
        'Passed: data freshness — DEMO fixture.',
        'Failed: trend (short SMA above long SMA) — demo SMA20 below SMA50.',
        'Failed: RSI inside entry range — demo RSI outside range.',
        'Failed: MACD above signal line — demo histogram negative.',
      ],
      conditions_passed: [
        cond('data_indicators_available', true, 'all inputs finite'),
        cond('data_sufficient_history', true, '80 demo bars'),
        cond('data_fresh', true, 'DEMO fixture'),
      ],
      conditions_failed: [
        cond('trend_sma', false, 'demo SMA20 below SMA50'),
        cond('rsi_range', false, 'demo RSI outside entry range'),
        cond('macd_above_signal', false, 'demo histogram negative'),
      ],
      indicators: { rsi: 44.0, atr: 18 },
      risk: risk(840, 18, 1),
    });
    const provisional = base({
      status: 'excluded_provisional', excluded_from_ranking: true,
      exclusion_reason: 'provisional bar — fetched before 15:30 IST close; excluded from ranking',
      symbol: 'DEMO3', signal: 'BUY', rules_passed: 4, rules_total: 6, rule_count: '4/6',
      rule_completion: 4 / 6, trend_strength: 3.1, latest_close: 500,
      latest_timestamp: '2026-12-21T03:45:00Z', data_freshness: 'Provisional (DEMO)',
      provisional: true, reason: 'DEMO fixture: provisional bar excluded.',
      explanation: 'DEMO fixture — provisional bar is skipped from ranking.',
      reasons: demoReasons,
      conditions_passed: ranked1.conditions_passed,
      conditions_failed: ranked1.conditions_failed,
      indicators: { rsi: 60, atr: 10 },
      risk: { ...risk(500, 10, 1), notes: ['Computed from a provisional bar — excluded from ranking.'] },
      warnings: ['PROVISIONAL BAR: DEMO fixture — excluded from ranking.'],
    });
    const missing = base({
      status: 'excluded_no_data', excluded_from_ranking: true,
      exclusion_reason: 'no stored daily bars — nothing invented',
      symbol: 'DEMO4', signal: null, rules_passed: 0, rules_total: 0, rule_count: '0/0',
      trend_strength: null, latest_close: null, data_freshness: 'no data', stale: true,
      reason: 'no stored market data for this symbol',
      explanation: 'Fetch stored daily history first; risk levels are not invented.',
      indicators: {},
      risk: {
        basis: 'long entry at latest close; ATR(14) stop; target at reward:risk',
        entry_price: null, atr: null, atr_stop_mult: 2, stop_distance: null,
        stop_loss: null, risk_per_share: null, risk_budget: 5000, risk_per_trade_pct: 1,
        reward_to_risk: 2, target_price: null, target_gain_per_share: null,
        position_size: 0, position_value: 0, position_pct_of_account: 0,
        notes: ['latest close unavailable — risk levels not computed'],
      },
      warnings: ['no stored daily bars'],
    });
    return delay({
      demo: true,
      generated_at: '2026-12-21T12:00:00Z',
      disclaimer: 'Educational analysis, not investment advice. Signals are not guaranteed.',
      settings: {
        account_size: 500000, risk_per_trade_pct: 1, reward_to_risk: 2,
        atr_stop_mult: 2, risk_budget: 5000,
      },
      ranked: [ranked1, ranked2],
      excluded: [provisional, missing],
      provisional_symbols: ['DEMO3'],
      missing_symbols: ['DEMO4'],
      warnings: ['DEMO fixture — synthetic illustrative values only; not real market results.'],
    });
  },
  mlReport: (symbol: string): Promise<MLViewResponse> => {
    const disclaimer =
      'Educational analysis, not investment advice. Past performance does not predict future results.';
    const sym = (symbol || '').trim().toUpperCase();
    const base: MLViewResponse = {
      demo: true,
      symbol: sym || 'UNKNOWN',
      exchange: 'NSE',
      available: false,
      status: 'insufficient_data',
      show_ml_view: false,
      message: 'No reliable ML edge found',
      detail: 'DEMO fixture — no ML edge shown for this symbol.',
      disclaimer,
      survivorship_bias_warning:
        "Universe is today's index constituents; historical results are optimistic.",
      generated_at: '2026-12-21T12:00:00Z',
    };
    if (sym !== 'DEMO') return delay(base);
    const model = (
      name: string, ret: number, acc: number, prec: number, dd: number,
      win: number, trades: number,
    ): MLMetrics => ({
      model: name, return_pct: ret, strategy_return_pct: ret,
      gross_return_pct: ret + 0.2 * trades, cost_pct_per_trade: 0.2,
      oos_accuracy: acc, oos_precision: prec, max_drawdown_pct: dd,
      win_rate_pct: win, trades, periods: 90, test_predictions: 180,
      predicted_positive: Math.round(trades * 4), actual_positive: 80,
      folds: 4, long_signals_in_schedule: trades,
    });
    const baseline = (
      label: string, ret: number, dd: number, win: number, trades: number,
    ): MLMetrics => ({
      label, return_pct: ret, strategy_return_pct: ret,
      gross_return_pct: ret + 0.2 * trades, cost_pct_per_trade: 0.2,
      max_drawdown_pct: dd, win_rate_pct: win, trades, periods: trades,
    });
    const models: Record<string, MLMetrics> = {
      logistic_regression: model('logistic_regression', 1.8, 0.51, 0.49, 12.4, 47.6, 31),
      random_forest: model('random_forest', 6.4, 0.56, 0.54, 8.2, 55.0, 24),
      gradient_boosting: model('gradient_boosting', 4.9, 0.54, 0.52, 9.1, 52.4, 27),
    };
    const baselines: Record<string, MLMetrics> = {
      rules_engine: baseline('6-rule deterministic engine', 2.1, 10.5, 45.0, 12),
      buy_and_hold: baseline('Buy & hold', 3.8, 16.3, 0, 1),
      nifty: baseline('Nifty 50 (^NSEI benchmark)', 2.9, 14.8, 0, 1),
    };
    return delay({
      ...base,
      available: true,
      status: 'evaluated',
      show_ml_view: true,
      message: 'Best model beat all OOS baselines in this research run.',
      detail: 'DEMO fixture — synthetic ML comparison for UI preview only.',
      best_model: 'random_forest',
      best_model_metrics: models.random_forest,
      models,
      baselines,
      data: {
        stored_rows: 320, feature_rows: 250, aligned_feature_rows: 250,
        feature_start_date: '2025-01-02', feature_end_date: '2026-12-18',
        positive_label_rate: 0.47,
      },
      walk_forward: {
        folds: 4, min_train_days: 120, test_days: 32, gap_days: 10,
        effective_gap_days: 10, horizon_days: 10, windows: [],
      },
      multiple_testing: {
        method: 'benjamini_hochberg',
        correction: 'benjamini_hochberg',
        alpha: 0.05,
        family_size: 150,
        raw_gate_pass: true,
        corrected_gate_pass: true,
        best_model: 'random_forest',
        best_model_p_value_raw: 0.004,
        best_model_p_value_adjusted: 0.03,
        significant_after_correction: true,
        raw: { gate_pass: true, best_model: 'random_forest', p_value_raw: 0.004 },
        corrected: {
          gate_pass: true, best_model: 'random_forest',
          p_value_adjusted: 0.03, significant_after_correction: true,
        },
      },
      window_robustness: {
        best_model: 'random_forest',
        walk_forward_windows: 4,
        windows_total: 4,
        baselines: {
          rules_engine: { windows_beaten: 3, windows_total: 4, share: 0.75, share_pct: 75.0 },
          buy_and_hold: { windows_beaten: 4, windows_total: 4, share: 1.0, share_pct: 100.0 },
          nifty: { windows_beaten: 4, windows_total: 4, share: 1.0, share_pct: 100.0 },
        },
        baseline_win_share_pct: { rules_engine: 75.0, buy_and_hold: 100.0, nifty: 100.0 },
        effective_sample_size: 90,
        overlap_adjusted_effective_sample_size: 90,
        horizon_days: 10,
        effective_sample_size_definition:
          'DEMO fixture — non-overlapping horizon-spaced OOS periods only.',
      },
      survivorship_bias_warning:
        "Universe is today's index constituents; historical results are optimistic.",
      raw_show_ml_view: true,
      raw_gate_pass: true,
      corrected_gate_pass: true,
      settings: {
        target_horizon_days: 10, transaction_cost_pct: 0.2,
        benchmark_symbol: '^NSEI', effective_gap_days: 10, models: Object.keys(models),
      },
      first_test_date: '2025-07-01',
      last_test_date: '2026-12-05',
      rebalance_periods: 90,
    });
  },
  howItWorks: (): Promise<HowItWorksResponse> => {
    const warning =
      'DEMONSTRATION ONLY — WHAT NOT TO DO: these deliberately leaky methods break chronological validation or use future data. Their inflated accuracy is an artifact, not a real result or an ML edge.';
    const featureList = [
      { name: 'ret_20d', description: '20-session close-to-close return' },
      { name: 'rsi_14', description: 'Wilder RSI(14) from trailing closes' },
      { name: 'macd_histogram', description: 'MACD histogram divided by close' },
      { name: 'volatility_20d', description: '20-session return volatility' },
      { name: 'ma20_dist', description: 'close / SMA20 - 1' },
      { name: 'rs_20d', description: '20-session relative strength vs benchmark' },
    ];
    const importances = [
      { rank: 1, feature: 'rs_20d', description: '20-session relative strength vs benchmark', importance_mean: 0.031, importance_std: 0.009 },
      { rank: 2, feature: 'ret_20d', description: '20-session close-to-close return', importance_mean: 0.018, importance_std: 0.007 },
      { rank: 3, feature: 'rsi_14', description: 'Wilder RSI(14) from trailing closes', importance_mean: 0.011, importance_std: 0.004 },
      { rank: 4, feature: 'ma20_dist', description: 'close / SMA20 - 1', importance_mean: 0.006, importance_std: 0.003 },
      { rank: 5, feature: 'volatility_20d', description: '20-session return volatility', importance_mean: 0.002, importance_std: 0.002 },
      { rank: 6, feature: 'macd_histogram', description: 'MACD histogram divided by close', importance_mean: -0.001, importance_std: 0.002 },
    ];
    const driving = [
      { feature: 'rs_20d', description: '20-session relative strength vs benchmark', value: 0.042, training_mean: 0.004, training_std: 0.03, z_score: 1.27, importance_mean: 0.031, log_odds_contribution: 0.42 },
      { feature: 'ret_20d', description: '20-session close-to-close return', value: 0.031, training_mean: 0.005, training_std: 0.04, z_score: 0.65, importance_mean: 0.018, log_odds_contribution: 0.21 },
      { feature: 'rsi_14', description: 'Wilder RSI(14) from trailing closes', value: 61.4, training_mean: 52.0, training_std: 8.5, z_score: 1.11, importance_mean: 0.011, log_odds_contribution: 0.17 },
    ];
    return delay({
      available: true,
      demo: true,
      generated_at: '2026-12-21T12:00:00Z',
      disclaimer:
        'DEMO fixture — synthetic illustrative profile and explanations only; not real timings, market data or investment advice.',
      pipeline_profile: {
        available: true,
        demo: true,
        schema_version: 1,
        generated_at: '2026-12-21T12:00:00Z',
        disclaimer: 'DEMO fixture — synthetic illustrative stage timings only.',
        stage_order: ['fetch', 'feature_build', 'walk_forward', 'training', 'evaluation'],
        total_wall_time_seconds: 2.48,
        measurement: {
          wall_clock: 'time.perf_counter (DEMO values)',
          memory: 'tracemalloc + process max RSS (DEMO values)',
        },
        stages: {
          fetch: {
            status: 'measured', calls: 1, wall_time_seconds: 0.082, rows_in: 1, rows_out: 320,
            row_counts: { symbols: 1, stored_bars: 320 },
            memory: { tracemalloc_peak_mb: 2.4, process_max_rss_mb: 92.1 },
            operations: { stored_db_load: { calls: 1, wall_time_seconds: 0.082, rows_out: 320 } },
          },
          feature_build: {
            status: 'measured', calls: 1, wall_time_seconds: 0.114, rows_in: 320, rows_out: 250,
            row_counts: { symbols: 1, feature_rows: 250 },
            memory: { tracemalloc_peak_mb: 3.8, process_max_rss_mb: 94.6 },
          },
          walk_forward: {
            status: 'measured', calls: 1, wall_time_seconds: 0.006, rows_in: 250, rows_out: 120,
            row_counts: { symbols: 1, folds: 4, train_rows: 482, test_rows: 120 },
            memory: { tracemalloc_peak_mb: 0.4, process_max_rss_mb: 94.6 },
          },
          training: {
            status: 'measured', calls: 12, wall_time_seconds: 1.74, rows_in: 1920, rows_out: 360,
            row_counts: { model_fits: 12, train_rows: 1920, test_rows: 360 },
            memory: { tracemalloc_peak_mb: 6.2, process_max_rss_mb: 101.3 },
          },
          evaluation: {
            status: 'measured', calls: 8, wall_time_seconds: 0.538, rows_in: 900, rows_out: 310,
            row_counts: { models_evaluated: 3, baseline_evaluations: 3, folds_evaluated: 4 },
            memory: { tracemalloc_peak_mb: 1.9, process_max_rss_mb: 101.8 },
          },
        },
      },
      explainability: {
        available: true,
        demo: true,
        status: 'ok',
        symbol: 'DEMO',
        exchange: 'NSE',
        generated_at: '2026-12-21T12:00:00Z',
        disclaimer: 'DEMO fixture — synthetic explanation for UI preview only.',
        best_model: 'logistic_regression',
        chosen_model: 'logistic_regression',
        importance_is_not_causation:
          "Feature importance is not causation: permutation importance only measures how much this fitted model's held-out accuracy dropped when one feature's values were shuffled.",
        feature_list: featureList,
        models: {
          logistic_regression: {
            model: 'logistic_regression', method: 'permutation_importance', test_accuracy: 0.57,
            test_precision: 0.55, test_rows: 32, feature_importances: importances,
          },
          random_forest: {
            model: 'random_forest', method: 'permutation_importance', test_accuracy: 0.54,
            test_precision: 0.52, test_rows: 32,
            feature_importances: importances.map((f, i) => ({ ...f, importance_mean: f.importance_mean * (0.85 - i * 0.05) })),
          },
          gradient_boosting: {
            model: 'gradient_boosting', method: 'permutation_importance', test_accuracy: 0.55,
            test_precision: 0.53, test_rows: 32,
            feature_importances: importances.map((f, i) => ({ ...f, importance_mean: f.importance_mean * (0.92 - i * 0.06) })),
          },
        },
        fold: {
          fold: 4, train_start_date: '2024-01-02', train_end_date: '2026-08-01',
          test_start_date: '2026-08-20', test_end_date: '2026-10-02',
          train_rows: 250, test_rows: 32, gap_rows: 10, horizon_days: 10,
        },
        examples: [
          {
            date: '2026-09-04', predicted_label: 1, actual_label: 1, predicted_probability: 0.71, correct: true,
            selection_reason: 'highest-confidence long prediction',
            driving_features_basis: 'DEMO fixture — synthetic contribution values.',
            driving_features: driving,
          },
          {
            date: '2026-09-10', predicted_label: 0, actual_label: 0, predicted_probability: 0.32, correct: true,
            selection_reason: 'lowest-confidence short/cash prediction',
            driving_features_basis: 'DEMO fixture — synthetic contribution values.',
            driving_features: driving.map((f) => ({ ...f, log_odds_contribution: f.log_odds_contribution != null ? -f.log_odds_contribution : null })),
          },
          {
            date: '2026-09-17', predicted_label: 1, actual_label: 0, predicted_probability: 0.58, correct: false,
            selection_reason: 'held-out misclassification',
            driving_features_basis: 'DEMO fixture — synthetic contribution values.',
            driving_features: driving,
          },
        ],
      },
      leakage_demo: {
        available: true,
        demo: true,
        what_not_to_do: true,
        status: 'ok',
        symbol: 'DEMO',
        model: 'logistic_regression',
        generated_at: '2026-12-21T12:00:00Z',
        warning,
        takeaway: 'If an accuracy looks too good, inspect the split and feature timing first.',
        results: {
          honest_walk_forward: {
            label: 'Honest: purged chronological walk-forward',
            rule_followed: 'Expanding chronological folds with a purge gap >= horizon; trailing-only features.',
            accuracy: 0.52, precision: 0.5, test_rows: 120, folds: 4, model: 'logistic_regression',
          },
          leak_random_shuffle: {
            label: 'Leaky: random row shuffle',
            rule_broken: 'Chronological order destroyed by randomly mixing rows across train and test.',
            accuracy: 0.71, precision: 0.69, test_rows: 63, train_rows: 187,
            accuracy_inflation_vs_honest: 0.19, model: 'logistic_regression',
          },
          leak_future_feature: {
            label: 'Leaky: future-data feature',
            rule_broken: 'Adds future_10d_excess_return (computed from future closes) as a feature.',
            leaked_feature: 'future_10d_excess_return',
            accuracy: 1.0, precision: 1.0, test_rows: 120, folds: 4,
            accuracy_inflation_vs_honest: 0.48, model: 'logistic_regression',
          },
        },
      },
      scale_benchmark: {
        available: true,
        demo: true,
        status: 'ok',
        synthetic: true,
        generated_at: '2026-12-21T12:00:00Z',
        warning: 'DEMO fixture — synthetic timings only; not measured results.',
        feature: { name: 'sma20_dist', window: 20 },
        methods: {
          python_loop: 'plain Python for-loop',
          pandas_vectorized: 'pandas rolling mean',
          numpy_vectorized: 'NumPy cumsum window',
        },
        results: [
          { rows: 10000, timings_seconds: { python_loop: 0.004, pandas_vectorized: 0.002, numpy_vectorized: 0.001 }, verified_equal: true },
          { rows: 100000, timings_seconds: { python_loop: 0.035, pandas_vectorized: 0.009, numpy_vectorized: 0.004 }, verified_equal: true },
          { rows: 1000000, timings_seconds: { python_loop: 0.34, pandas_vectorized: 0.08, numpy_vectorized: 0.03 }, verified_equal: true },
          { rows: 5000000, timings_seconds: { python_loop: 1.7, pandas_vectorized: 0.4, numpy_vectorized: 0.15 }, verified_equal: true },
        ],
      },
      learning_guide: [
        {
          key: 'features', title: '2. Features & forward label', code_file: 'src/ml/features.py',
          what_happens: 'Trailing-only indicators at each row; label is forward relative return; unknown future rows are dropped.',
        },
        {
          key: 'splits', title: '3. Walk-forward splits & purge gap', code_file: 'src/ml/validation.py',
          what_happens: 'Chronological expanding folds, never shuffled, with a purge gap at least as wide as the label horizon.',
        },
        {
          key: 'evaluation', title: '5. Cost-aware OOS evaluation', code_file: 'src/ml/validation.py',
          what_happens: 'Non-overlapping horizon-spaced trades pay round-trip costs and are compared with rules, buy-and-hold and Nifty.',
        },
      ],
    });
  },
};
