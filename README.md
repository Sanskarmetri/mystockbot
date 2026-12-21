# MyStockBot — Research Dashboards (Streamlit + React) over a Python engine

Personal AI-assisted research dashboards for Indian equities (NSE/BSE):
a Streamlit app (`app.py`, kept intact) and a premium React frontend
(`frontend/`) served by a read-only FastAPI layer (`src/api/`) over the
same Python engine (market data → indicators → baseline signals).

> Explicit statement: historical backtesting has NOT been done. These signals
> are preliminary research hypotheses, not profit forecasts. All trades are
> executed manually in Groww. No live trading, broker auth, payments, or F&O.

## Quickstart (Apple Silicon Mac)

Backend + Streamlit:

```bash
cd ~/mystockbot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
streamlit run app.py
```

Research API (same engine, read-only JSON):

```bash
source .venv/bin/activate
uvicorn src.api.app:app --host 127.0.0.1 --port 8000
curl http://127.0.0.1:8000/api/health
```

React frontend (needs the API running):

```bash
cd ~/mystockbot/frontend
cp .env.example .env   # optional; defaults work with the dev proxy
npm install
npm run dev            # http://localhost:5173, /api proxied to :8000
npm run build          # production build + type check
npm test               # vitest unit tests
```

Config: `config.yaml`. DB: `data/mystockbot.db`. Logs: `logs/mystockbot.log`.

## Architecture

```
frontend/ (React 18 + TS + Vite + Tailwind + lightweight-charts)
   │  fetch('/api/*') — dev proxy or VITE_API_URL; DEMO fixtures when VITE_DEMO=true
   ▼
src/api/app.py (FastAPI, read-only; CORS for localhost:5173/5174)
   │  reuses storage / analysis / strategy / marketdata / config — no duplicated logic
   ▼
SQLite (data/mystockbot.db): watchlist, market_bars, signals, paper_trades, app_logs
app.py (Streamlit) reads/writes the same modules and tables — kept intact.
```

## Environment configuration

- Backend: `MYSTOCKBOT_DB` (override SQLite path, used by tests),
  `MYSTOCKBOT_CONFIG` (override config path, used by tests),
  `MYSTOCKBOT_CAPITAL` (paper capital override). No secrets exist anywhere.
- Frontend `.env`: `VITE_API_URL` (default same-origin, dev proxy covers it),
  `VITE_DEMO=true` for isolated sample fixtures.
- API responses never include secrets or server file paths (tested).

## Real data vs demo data

- REAL: every number comes from `/api/*` backed by SQLite `market_bars`.
  Empty states say so explicitly; stale data wears a STALE badge; EOD pages
  carry a "daily, not live" notice.
- DEMO (`VITE_DEMO=true`): built-in sample fixtures in `frontend/src/api/demo.ts`,
  every response flagged, app-wide DEMO banner + sidebar badge, no write paths
  to production, demo signals fixed to NO-TRADE-labeled fixtures. Impossible to
  confuse: different banner, badge, and data source on every page.

## Structure

- `app.py` — Streamlit dashboard (watchlist, market-data viewer, technical analysis, signals)
- `frontend/` — React 18 + TypeScript + Vite + Tailwind v4 + lightweight-charts
  (Dashboard, Markets, Watchlist, AI Analysis, Strategy, History, Settings)
- `src/api/app.py` — read-only FastAPI layer (health, watchlist, market,
  analysis, signals, strategy, config) reusing existing modules
- `src/config.py` — YAML + env loading
- `src/validation.py` — Pydantic models (Instrument, PriceBar, SignalReport)
  + freshness helpers (`is_stale`, `freshness_label`, `find_duplicate_timestamps`)
- `src/storage.py` — SQLite (watchlist, signals, paper_trades, app_logs, market_bars)
  + `save_signal_deduped` (identical re-evaluations stored once)
- `src/marketdata/base.py` — `MarketDataProvider` protocol + `ProviderResult`
- `src/marketdata/stooq.py` — Stooq free daily CSV provider (read-only)
- `src/marketdata/yahoo.py` — Yahoo chart-API provider (read-only, verified 2026-10-13)
- `src/marketdata/http.py` — shared HTTP error classification (blocked/empty/rate-limit/server/network)
- `src/marketdata/service.py` — fetch-and-store orchestration (no strategy logic)
- `src/analysis/indicators.py` — deterministic SMA/RSI/MACD/ATR/volume math (pandas/numpy)
- `src/analysis/report.py` — typed `AnalysisReport`, freshness + warnings (no Streamlit)
- `src/strategy/models.py` — `StrategyConfig`, `Position`, `PortfolioContext`,
  `SignalResult`, condition/risk result types (BUY/SELL/HOLD/NO-TRADE)
- `src/strategy/baseline.py` — deterministic baseline evaluation (no LLM, no broker)
- `src/strategy/engine.py` — stored-bars → analysis → evaluation wiring
- `src/logging_utils.py` — file + console logs
- `tests/` — pytest suite (all provider tests mocked; no network required)

## Strategy: trend-follow-baseline v0.1.0 (NOT backtested)

Configurable daily trend-following baseline. Initial hypothesis for Phase 5
evaluation — inclusion here implies nothing about profitability.

BUY candidate requires ALL of these (mandatory):
- Trend: SMA20 above SMA50 (`trend_sma`)
- Momentum: RSI14 within [`rsi_min`, `rsi_overbought`] (default 50–70)
- MACD line above signal line (`macd_above_signal`; disable via `require_macd: false`)
- Data: all required indicators present, history ≥ longest warm-up
  (default ≥ 50 bars), observation fresh within TTL
- Risk: every *evaluated* risk check passes (see below)

Signal definitions:
- BUY — no position supplied and every mandatory entry rule + evaluated
  risk check passes. A preliminary candidate, not an order.
- SELL — a matching user-supplied position exists AND an exit trigger fires
  (SMA short below long, MACD below signal, or RSI below `exit_rsi_floor`).
  Never returned without an explicit position.
- HOLD — a matching position exists and no exit trigger fires.
- NO-TRADE — missing/stale/insufficient data, conflicting entry rules,
  failed risk check, position mismatch, or SELL/HOLD requested without
  position data. Precedence: data gates → exit evaluation (with position) →
  entry + risk evaluation (without).

Rule completion (e.g. "5/6") counts mandatory entry rules passed. It is a
bookkeeping fraction, NOT a probability of profit. No AI score is shown.

## Risk controls (`config.yaml → risk:`, validated at load)

- `max_position_pct` (5): per-position capital share; sizes an *illustrative*
  quantity only — never an order.
- `max_total_exposure_pct` (25): blocks entries breaching portfolio ceiling
  (needs `current_exposure_pct`, else NOT EVALUATED).
- `max_concurrent_positions` (10): blocks when count reached (else NOT EVALUATED).
- `max_risk_per_trade_pct` (1.0): illustrative qty × 2×ATR stop vs limit
  (else NOT EVALUATED).
- `max_atr_pct` (10.0): always evaluated; blocks entries when ATR/close
  exceeds the cap or ATR is unavailable.
- `data_quality`: always evaluated; fails on unusable market data.
- `min_bars` (50, under `strategy.entry`): minimum history for entries.
- Portfolio checks without portfolio data are marked NOT EVALUATED — never
  claimed as passed — and do not block entries. The dashboard has no
  portfolio input in Phase 4, so they show NOT EVALUATED there.
- Invalid configuration (non-positive limits, RSI min ≥ overbought, …)
  raises at load instead of silently running.

## Configuration (`config.yaml → strategy:`)

```yaml
strategy:
  name: "trend-follow-baseline"
  version: "0.1.0"
  entry:
    rsi_min: 50.0
    rsi_overbought: 70.0
    require_macd: true
    require_volume_confirm: false
    volume_min_ratio: 1.2
    min_bars: 50
  exit:
    exit_trend_break: true
    exit_macd_cross_down: true
    exit_rsi_floor: 30.0
```

## Provider status (verified 2026-10-13, this machine)

Default provider: **`yahoo`** — verified end-to-end the same day
(63 real RELIANCE NSE daily bars fetched, validated, and stored; latest
2026-10-09 session). `stooq` remains selectable via config.

Coverage update **2026-12-21**: the full default watchlist (RELIANCE,
HDFCBANK, INFY, TCS, TITAN — NSE) fetched politely (spaced requests,
180-day lookback) with **125 fresh daily bars each**, latest session
2026-12-21, zero errors/warnings, PK dedupe verified (RELIANCE gained
62 new rows on top of the 63 stored). `/api/market/status` reports all
five `has_data: true`, `stale: false`. DB rows are local-only
(`data/*.db` is gitignored).

### Root cause of the Stooq failure

`https://stooq.com/q/d/l/?s=reliance.in&i=d` returns **HTTP 200 with
`Content-Type: text/html`** — a ~800-byte JavaScript bot-check page
("This site requires JavaScript to verify your browser") instead of CSV.
So this is neither a network outage nor rate limiting: the edge blocks
plain-HTTP clients. The provider now reports an explicit
`provider blocked … bot-check/HTML page` error; HTML is never parsed as
prices and no records are created. No bypass was attempted and none will
be — bot protection is respected.

### Alternatives evaluated

| Source | Coverage | Auth | Cost | Verdict |
|---|---|---|---|---|
| Yahoo chart API (`query1…/v8/finance/chart/RELIANCE.NS`) | NSE (`.NS`) + BSE (`.BO`), daily OHLCV, Asia/Kolkata sessions | None | Free, unofficial, no SLA; rate limits (429) when polled hard; personal research only, no redistribution | **Adopted** (verified live). Raw unadjusted prices; null bars skipped with warnings |
| Stooq CSV | NSE `.in`, daily | None | Free, unofficial | Blocked by JS challenge here; kept as fallback option |
| NSE/BSE official EOD (bhavcopy files) | Authoritative | None | Free | Per-day files, cookie-gated + similarly bot-guarded; history assembly burden — future fallback, not implemented |
| Groww Trade API | Official broker data | Account + API key | Per Groww terms | Out of scope until Phase 7; no credentials introduced |
| Key-based vendors (Alpha Vantage et al.) | Varies | Signup + key | Tight free tiers | Not introduced — would need credentials first, reported here instead |

Yahoo mapping: NSE `RELIANCE` → `RELIANCE.NS`, BSE → `.BO`. Requested
history maps onto Yahoo's range grid (5d/1mo/3mo/6mo/1y/2y/5y).
Timestamps are exchange instants stored as UTC. Yahoo null placeholders
(e.g. trailing non-session rows) are skipped with warnings, never filled.

### Data limitations (read before trusting any chart)

- Unofficial, delayed end-of-day data — NOT exchange-authoritative real-time.
- Daily frequency only; Stooq dates are trading days at midnight UTC, Yahoo
  instants are stored as UTC.
- Yahoo prices are RAW (unadjusted for splits/dividends); Stooq adjustments
  are whatever Stooq reports. No adjustment logic in this project.
- Gaps, late corrections, adjustment quirks, and missing symbols are possible.
- Blocked/empty/malformed responses surface as explicit errors
  (`provider blocked…`, `empty response…`, `rate limited…`,
  `server error…`, `network error…`); malformed rows are skipped with
  warnings. Missing observations are NEVER filled or fabricated.
- Duplicate `(symbol, exchange, source, frequency, timestamp)` rows are
  ignored by SQLite primary key. Exception: the **2 most recent sessions
  per symbol** are upserted on re-fetch, so a partial bar saved before the
  NSE close (3:30 PM IST) is corrected instead of being locked in forever;
  older rows are never overwritten (no schema change, no migration).
- Freshness TTL default 1440 min (24 h) suits EOD data; anything older shows
  STALE in the dashboard. Stale data is research history, not a live quote.

## Configuration (`config.yaml` → `data:`)

```yaml
data:
  provider: "yahoo"  # or "stooq"; unknown names are rejected, never defaulted silently
  freshness_ttl_minutes: 1440
  default_source: "yahoo"
  default_frequency: "1d"
  stooq_base_url: "https://stooq.com/q/d/l/"
  timeout_seconds: 15
  lookback_days: 180
```

`default_source` should match `provider` so stored rows are found by the
dashboard/analysis queries. Env overrides: `MYSTOCKBOT_CAPITAL`, `MYSTOCKBOT_DB`.

### How to verify a real fetch

1. Dashboard: select an instrument → Fetch history → expect
   "Fetched N valid bar(s), saved M new", no errors, charts populated.
   A blocked provider shows `provider blocked…` and stores nothing.
2. CLI (single polite request, no loop):
   `python -c "from src.marketdata import get_provider; ..."` via
   `fetch_and_store('RELIANCE','NSE','1d',get_provider('yahoo',cfg['data']),db,90)`
   then `count_bars()` grows only by validated rows.
3. Success = validated `PriceBar` rows in `market_bars`; anything else
   (HTML/empty/timeout) must appear under errors with zero new rows.
   Do not claim fetching works unless step 1 or 2 shows stored bars.

## Technical analysis (`src/analysis/`)

Pure pandas/numpy functions over chronological stored bars. No Streamlit,
no network, no strategy logic. Missing values coerce to NaN and propagate —
never filled or fabricated. Each value is shown only after warm-up:

| Indicator | Formula | Needs |
|---|---|---|
| SMA20 / SMA50 | mean of last N closes | N valid closes |
| RSI14 | Wilder: 100 − 100/(1+RS), RS = Wilder-avg gain / Wilder-avg loss (α=1/14); flat history → 50 | 15 closes (14 changes) |
| MACD 12,26,9 | MACD = EMA12 − EMA26; signal = EMA9(MACD); hist = MACD − signal (adjust=False, seeded from first close) | 26 closes for MACD line; 34 for full signal/histogram |
| ATR14 | Wilder-smoothed true range, TR = max(H−L, \|H−prevC\|, \|L−prevC\|) | 14 bars |
| Volume ratio | latest volume ÷ mean of prior 20 volumes (current bar excluded); None on short history or zero average | 21 bars |

`AnalysisReport` carries symbol/exchange, source, latest timestamp,
freshness + stale flag, latest close, all indicator values (None until
warm-up), descriptive trend/momentum text, data-quality warnings, bar
count, parameters used, and an explicit not-a-signal disclaimer.
`config.yaml → analysis:` sets the periods (defaults above).

Required history for a full report: 50+ daily bars recommended
(SMA50 is the longest warm-up).

### Known limitations

- Indicators describe past action on delayed, unofficial EOD data; they are
  not backtested strategies and imply nothing about future returns.
- Weekends/holidays create expected gaps; a >5-day break raises a warning
  and indicators span it unadjusted (no calendar alignment).
- Corporate actions (splits/bonus/dividends): Yahoo prices are raw and
  unadjusted, Stooq values are whatever Stooq reports; no adjustment logic
  exists, so action dates can appear as artificial gaps.
- Thin/zero-volume histories yield no volume ratio rather than a guess.
- Stale observations are analyzed but flagged; freshness TTL (default 24 h)
  suits EOD data, not intraday use.

## Dashboard

1. Manage watchlist.
2. Select instrument → Fetch history (graceful errors, warnings shown).
3. Inspect latest observation: source, timestamp, frequency, freshness.
4. Price (close) + volume charts, history table, validation notes.
5. Technical-analysis cards + price/MA, RSI, MACD, and volume-vs-average
   charts with warm-up/stale warnings.
6. Signal panel per selected instrument: latest signal, timestamps,
   strategy name/version, indicator snapshot, passed/failed conditions,
   risk checks (PASSED/FAILED/NOT EVALUATED), explanation, warnings,
   optional user-supplied position for SELL/HOLD evaluation, and deduped
   recording into signal history (`NOT EXECUTED — USER DECISION REQUIRED`).

## Tests

```bash
pytest -q
python -m py_compile app.py src/*.py src/marketdata/*.py src/analysis/*.py src/strategy/*.py src/api/*.py tests/*.py
```

Backend API tests (`tests/test_api.py`, TestClient, isolated tmp config+DB):
health/watchlist CRUD/market status/bars/analysis/series/evaluate/record-dedupe/
history/config-strategy display + validated updates + HTTP error codes.

Frontend (`frontend/`):

```bash
npm install
npm test        # vitest: format helpers, demo isolation, nav contract, all-route render
npm run build   # tsc + production bundle
```

Integration verified 2026-10-13: API + `npm run dev` running together —
frontend served, `/api/health` and real `POST /api/signals/evaluate`
(RELIANCE, 63 stored bars) answered through the dev proxy.

New Phase 2 tests (mocked, offline):
- `test_marketdata_stooq.py` — CSV parsing, malformed/empty/rate-limit/network cases
- `test_marketdata_service.py` — save/dedupe, warning+error passthrough, no gap filling
- `test_marketdata_storage.py` — PK dedupe, ordering, latest-bar lookup
- `test_marketdata_validation.py` — missing/invalid OHLC, negative volume, duplicates, stale

New Phase 3 tests (deterministic synthetic data, offline):
- `test_analysis_indicators.py` — SMA exactness, RSI rising/falling/flat,
  MACD warm-up + histogram relation, ATR levels + gaps, volume ratios,
  missing-value handling
- `test_analysis_report.py` — insufficient/stale/invalid/duplicate handling,
  DB-backed `analyze_symbol`, display formatting, chart-series alignment

New Phase 4 tests (deterministic synthetic data, offline):
- `test_strategy_baseline.py` — valid BUY, blocks (insufficient/stale/risk/
  conflict), SELL/HOLD with position, no SELL/HOLD without position,
  mismatch, invalid data, explanation contents
- `test_strategy_risk.py` — NOT EVALUATED portfolio checks, exposure/count
  blocks, invalid config/portfolio rejection, YAML config loading
- `test_strategy_storage.py` — repeat-evaluation dedupe, new-data inserts,
  offline engine end-to-end incl. app-config path

Provider-hardening tests (all responses mocked, offline):
- `test_marketdata_provider_errors.py` — valid CSV/JSON, HTML page, JS
  bot-check page, empty body, HTTP 429/5xx, timeouts, malformed payloads,
  symbol mapping, range grid, provider factory; asserts zero bars on every
  invalid response

## Safety

- `execution_status` is always `NOT EXECUTED — USER DECISION REQUIRED`.
- Historical backtesting has NOT been done; signals are unvalidated hypotheses.
- Retrieval, analysis, and strategy logic are separate modules; the engine
  never fetches, never trades, and never calls an LLM to decide.
- No Groww auth, no order/payment/live-trading code.
- No secrets in repo; see `.env.example`.
- Frontend limitations: React UI is a viewer — it cannot fetch market data
  itself (no provider path; history comes from the backend DB), shows no
  intraday/live prices, computes no indicators itself (all math is the
  backend's), and its Settings form only edits validated strategy/risk keys
  with server-side re-validation + backup.
