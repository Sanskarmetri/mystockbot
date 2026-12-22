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

Fair ML research pipeline (research only; existing SQLite schema, DB gitignored):

```bash
source .venv/bin/activate
python -m src.ml.pipeline --fetch    # ~5y daily bars, 3 s spacing, retries
python -m src.ml.pipeline --report   # walk-forward + corrections + auto-freeze
python -m src.ml.pipeline --report --no-freeze                  # report only
python -m src.ml.pipeline --freeze --frozen-on YYYY-MM-DD       # explicit freeze
```

`--report` auto-saves the frozen model artifact (`reports/ml_frozen_models.joblib`)
and metadata (`reports/ml_frozen_models.json`) unless `--no-freeze` is passed.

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
  (Dashboard (with daily stock report), Markets, Watchlist, AI Analysis (with
  per-symbol ML research view), Paper vs Index, Strategy, History, Settings)
- `src/api/app.py` — read-only FastAPI layer (health, watchlist, market,
  analysis, signals, strategy, config) reusing existing modules
- `src/config.py` — YAML + env loading
- `src/validation.py` — Pydantic models (Instrument, PriceBar, SignalReport)
  + freshness helpers (`is_stale`, `freshness_label`, `find_duplicate_timestamps`)
- `src/storage.py` — SQLite (watchlist, signals, paper_trades, app_logs, market_bars
  + additive paper_portfolio_trades / paper_portfolio_snapshots)
  + `save_signal_deduped` (identical re-evaluations stored once)
- `src/marketdata/base.py` — `MarketDataProvider` protocol + `ProviderResult`
- `src/marketdata/stooq.py` — Stooq free daily CSV provider (read-only)
- `src/marketdata/yahoo.py` — Yahoo chart-API provider (read-only, verified 2026-10-13)
- `src/marketdata/http.py` — shared HTTP error classification (blocked/empty/rate-limit/server/network)
- `src/marketdata/service.py` — fetch-and-store orchestration (no strategy logic)
- `src/marketdata/trading_calendar.py` — IST close times, 2026 NSE holiday
  calendar, provisional-bar + trading-day staleness helpers (pure, no network)
- `src/refresh.py` — daily EOD refresh CLI (`python -m src.refresh`): weekday/
  holiday guard, spacing, retries with backoff, staleness + provisional warnings
- `src/analysis/indicators.py` — deterministic SMA/RSI/MACD/ATR/volume math (pandas/numpy)
- `src/analysis/report.py` — typed `AnalysisReport`, freshness + warnings (no Streamlit)
- `src/analysis/daily_report.py` — ranked watchlist daily report: deterministic
  signals, rule breakdown, plain-language reasons, ATR(14) stop + risk-based
  position size, provisional-bar exclusion
- `src/ml/features.py` — trailing-only ML features (returns, RSI, MACD, ATR,
  volatility, MA distances, volume change, relative strength vs Nifty) +
  forward relative-return target
- `src/ml/models.py` — modular scikit-learn registry: logistic regression,
  random forest, gradient boosting (fixed seeds, no data shuffle)
- `src/ml/validation.py` — purged expanding walk-forward splits, OOS
  accuracy/precision, cost-aware long/cash strategy simulation & baselines,
  per-fold returns, raw binomial p-values and effective sample size
- `src/ml/hardening.py` — exact one-sided binomial tail, Benjamini-Hochberg /
  Bonferroni adjustments, family-wide symbol × model gate, walk-forward window
  counts/shares and overlap-adjusted effective sample size
- `src/ml/frozen.py` — freeze trained best models at a cutoff date, checksummed
  JSON metadata, strict post-freeze forward evaluation for the paper page
- `src/ml/failure_diagnostics.py` — recorded TATAMOTORS failure and verified
  successor-ticker diagnostics (never auto-substituted)
- `src/ml/pipeline.py` — 5-year fetch (watchlist + configured universe +
  benchmark, 3 s spacing/retries, existing schema), JSON report CLI, optional
  auto-freeze (`--no-freeze` / `--freeze` / `--frozen-on`)
- `src/ml/report.py` — per-symbol ML view sanitizer (only exposes a view when
  best model strictly beat all three OOS baselines AND passes the correction;
  fallback exact message, no metrics leaked; additive warning/gate metadata)
- `src/strategy/models.py` — `StrategyConfig`, `Position`, `PortfolioContext`,
  `SignalResult`, condition/risk result types (BUY/SELL/HOLD/NO-TRADE)
- `src/strategy/baseline.py` — deterministic baseline evaluation (no LLM, no broker)
- `src/strategy/engine.py` — stored-bars → analysis → evaluation wiring
- `src/paper/costs.py` + `src/paper/portfolio.py` — virtual monthly SIP cost
  math and index-vs-picks simulation from stored bars (no broker/orders)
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
- **Provisional bars**: a bar whose `retrieved_at` is before 15:30 IST on
  its *own* session date was captured mid-session and may be revised. The
  API status marks it `provisional: true`, the engine adds a
  `PROVISIONAL BAR:` warning (signal logic unchanged), and the UI labels it
  "Provisional"; the post-close refresh overwrites it via the recent-2 upsert.
- **Staleness vs the NSE calendar**: if the latest bar is at least one
  completed NSE trading day behind the last completed session (close 15:30
  IST, weekends + NSE holidays excluded), `/api/market/status` sets
  `stale_vs_trading_day` / `stale_symbols` and a warning is logged.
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

## Scheduled daily EOD refresh

`python -m src.refresh` (`src/refresh.py`) fetches the full default
watchlist from `config.yaml` through the configured provider (default
`yahoo`, 180-day lookback) via the existing `fetch_and_store` →
`storage.save_bars` path, so the 2-most-recent-sessions upsert still applies.
Schedule it **weekdays at 16:15 IST** (after the 15:30 IST NSE close).

- **Weekends + NSE holidays are skipped**, logged clearly
  (`EOD refresh SKIPPED: 2026-12-25 is an NSE trading holiday (Christmas) —
  no fetch performed; not an error.`) with exit code 0, no provider call and
  no DB write. `--force` explicitly overrides the skip (logged).
- **Spacing + retries**: `refresh.spacing_seconds` (default 3 s) between
  every provider request; each symbol gets `refresh.max_attempts` (default
  3) total attempts with exponential backoff
  `max(spacing_seconds, backoff_seconds * 2**(retry-1))` (default backoff
  2 s → 3 s spacing gives waits 3 s, 4 s; backoff 5 s gives 5 s, 10 s).
- **Partial failure isolation**: a symbol that still fails is logged
  (`ERROR … continuing with remaining symbols`) and reported; remaining
  symbols are still fetched. Exit code 0 = ok or skipped, 1 = failed or
  partial failure.
- **Staleness check**: after the run each symbol's latest stored session is
  compared with the last completed NSE session; any symbol ≥ 1 completed
  trading day behind is logged as a `WARNING` and listed in
  `stale_symbols` / `warnings` of the report.
- **Provisional check**: if the latest bar was fetched before 15:30 IST on
  its own session date, a `WARNING` is logged and the symbol appears under
  `provisional_symbols` (also logged when refreshing before the close).
- **Signal logic is never changed** by either marker; staleness/provisional
  are annotations (engine warnings + API status fields + UI labels only).

Manual run:

```bash
source .venv/bin/activate
python -m src.refresh                     # skips weekends/NSE holidays, fetches all 5
python -m src.refresh --force             # explicit override on a closed day
python -m src.refresh --now 2026-12-21T16:15:00+05:30   # clock override (testing)
python -m src.refresh --db data/mystockbot.db --config config.yaml
```

`config.yaml → refresh:`:

```yaml
refresh:
  spacing_seconds: 3.0   # delay between provider requests (also minimum retry wait)
  max_attempts: 3        # total tries per symbol (initial + 2 retries)
  backoff_seconds: 2.0   # retry wait = max(spacing, backoff * 2**(retry-1))
  extra_holidays: []     # optional {date: "YYYY-MM-DD", name: "..."} entries
```

### Cron (macOS/Linux)

macOS cron fires in the machine's local timezone — if the Mac is on IST use
`15 16 * * 1-5` directly; otherwise convert 16:15 IST (= 10:45 UTC — India
has no DST) to local time, or use a cron daemon that honours
`CRON_TZ=Asia/Kolkata`. The script always evaluates the IST date itself, so
weekends/holidays are still skipped correctly.

```cron
15 16 * * 1-5 cd /Users/you/mystockbot && .venv/bin/python -m src.refresh >> logs/refresh-cron.log 2>&1
```

Install with `crontab -e`. Replace `/Users/you/mystockbot` with the project path.

### launchd (macOS)

Save as `~/Library/LaunchAgents/com.mystockbot.eod-refresh.plist` (replace
`/Users/you/mystockbot`; `StartCalendarInterval` uses the Mac's local
timezone — `Hour 16, Minute 15` is correct when the Mac is on IST, otherwise
convert 16:15 IST = 10:45 UTC). launchd needs one dict per weekday
(`Weekday` 1=Monday … 5=Friday):

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>com.mystockbot.eod-refresh</string>
  <key>ProgramArguments</key>
  <array>
    <string>/Users/you/mystockbot/.venv/bin/python</string>
    <string>-m</string><string>src.refresh</string>
  </array>
  <key>WorkingDirectory</key><string>/Users/you/mystockbot</string>
  <key>StartCalendarInterval</key>
  <array>
    <dict><key>Weekday</key><integer>1</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>2</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>3</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>4</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
    <dict><key>Weekday</key><integer>5</integer><key>Hour</key><integer>16</integer><key>Minute</key><integer>15</integer></dict>
  </array>
  <key>StandardOutPath</key><string>/Users/you/mystockbot/logs/refresh-launchd.log</string>
  <key>StandardErrorPath</key><string>/Users/you/mystockbot/logs/refresh-launchd.log</string>
</dict>
</plist>
```

Load/unload:

```bash
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.mystockbot.eod-refresh.plist
# reload after edits:
launchctl bootout gui/$(id -u)/com.mystockbot.eod-refresh
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.mystockbot.eod-refresh.plist
```

The script logs to `logs/mystockbot.log` (and console → cron/launchd log).
If the Mac is asleep at 16:15 IST the trigger may be delayed or missed
depending on the scheduler; the staleness warning in the next refresh or
`/api/market/status` check surfaces any missed session, and `python -m
src.refresh` can be run manually any time.

### NSE holiday calendar

`src/marketdata/trading_calendar.py` embeds the 15 NSE equity full-day
trading holidays for **2026** (NSE circular NSE/CMTR/71775; weekends handled
separately; special sessions such as Muhurat trading on Sunday 2026-11-08 are
not regular EOD sessions and are ignored). Years without a list (e.g. 2027
until updated) log a warning and treat weekdays as trading days — add the
next official NSE list each December. Add the official NSE list to config.yaml each December
as `refresh.extra_holidays` (optional entries
`{date: "YYYY-MM-DD", name: "..."}`). Configured entries are validated when
config loads/at startup (bad date formats, malformed entries, duplicate dates
or overlap with built-ins raise a clear error), merged with the built-in
`NSE_HOLIDAYS`, and used by the refresh skip, staleness check and
last-completed-session logic in both refresh and `/api/market/status`. A year
represented by either the built-in list or configured entries no longer emits
the unknown-year warning. The shipped `config.yaml` leaves `extra_holidays`
empty. Tests inject custom holiday sets.

### Status output additions (`/api/market/status`)

Existing response keys are unchanged; only additive fields:

- per item: `provisional`, `stale_vs_trading_day`, `latest_session`,
  `trading_days_behind`
- top level: `last_completed_session`, `stale_vs_trading_day` (true if any
  symbol is flagged), `stale_symbols`, `provisional_symbols`

The React Dashboard shows a staleness warning banner and a provisional-bar
note; Freshness badges in Dashboard/Markets/Watchlist show "Provisional".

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

## Paper vs Index (virtual portfolio, analysis only)

A virtual monthly SIP comparing two paper tracks over stored daily bars.
**No broker calls, no order placement, no real money.**

> Educational analysis with virtual money, not investment advice.

- **Tracks**: both receive the same configured `paper.monthly_contribution`
  (default ₹1,000) on the first stored trading session of each calendar month
  (or from optional `paper.start_date`). Fractional virtual units avoid
  affordability distortion on small SIPs.
  - **Index SIP** (the benchmark): buys the configured Nifty 50 proxy
    `paper.index_symbol` (default `NIFTYBEES` on NSE; fetch its daily bars
    with the existing provider first — nothing is fabricated).
  - **Bot picks**: splits the contribution equally across the top
    `paper.top_n` (default 1) ranked watchlist symbols **as of that
    contribution date**. Ranking uses the existing rules engine
    (`analyze_bars` → `evaluate`) on bars whose session date is ≤ the
    contribution date only (no lookahead; later bars cannot affect earlier
    picks); ties break by trend strength then symbol. Contributions with no
    ranked candidate are held in cash and reported.
- **Costs** (`config.yaml → paper.costs` for the picks track, all configurable):
  flat + % brokerage, STT 0.1%, exchange transaction, SEBI, stamp duty (buy),
  18% GST on brokerage + exchange + SEBI, and adverse slippage (default 0.1%).
  `paper.index_costs` defaults to zero explicit charges (index-fund style) and
  can be configured to model a tradable proxy's charges. Trade solvers
  (`src/paper/costs.py`) invest `contribution − explicit fees` at the
  slipped execution price.
- **Comparison**: invested, current value, return %, max drawdown (monthly
  peak-to-trough), explicit fees, slippage and total cost drag per track.
  `/api/paper/summary` shows the leader, the Nifty benchmark track, and when
  the bot track is behind: *"The index SIP is ahead. Consider keeping your
  real money in the index fund."*
- **Storage**: additive migration adds **new** tables
  `paper_portfolio_trades` and `paper_portfolio_snapshots` (existing tables
  unchanged; DB remains gitignored). Re-running replaces the virtual records
  atomically (idempotent, no duplicate accumulation).
- **Additive API**: `GET /api/paper/summary` (alias `/api/paper/portfolio`,
  `POST /api/paper/run`) recomputes + persists, `GET /api/paper/trades?track=`,
  `GET /api/paper/snapshots?track=`.
- **Frozen forward-test (additive, same `/api/paper/summary`)**: when a frozen
  artifact exists (`reports/ml_frozen_models.joblib`, override with
  `MYSTOCKBOT_ML_FROZEN`), the paper summary includes `frozen_forward_test`.
  Each saved model's best reported model is trained using only stored bars with
  session dates `<= frozen_on`; evaluation passes the model only feature rows
  whose session date is **strictly `> frozen_on`** (no pre-freeze row ever
  enters prediction/metrics). The response carries `frozen_on`,
  `days_of_live_oos`, evaluated/awaiting symbols, per-day predictions, and the
  exact label format `frozen on <date>, N days of live out-of-sample` (for
  example `frozen on 2026-12-21, 0 days of live out-of-sample` before any new
  session is stored, with status `awaiting_forward_data`). If no artifact exists
  the block honestly reports `status: unavailable`. The Paper vs Index UI adds
  a "Frozen ML forward test" panel showing the label, evaluated symbols or the
  awaiting reason, and any post-freeze predictions.
- **UI**: "Paper vs Index" page with the required notice, two-track metrics,
  a lightweight-charts comparison line, monthly snapshot table, holdings,
  frozen forward-test panel, and assumptions. `DEMO` fixtures are synthetic,
  flagged and isolated.
- **Tests**: `tests/test_paper.py` covers cost calculation, monthly
  contribution timing, no-lookahead (mutating future bars leaves past trades
  identical), comparison math/messages, additive tables and API; vitest
  `src/lib/paper.test.tsx` (9 tests) covers leader/notice/format/
  insufficient-data UI, the exact frozen status helper/label, evaluated
  forward rows, awaiting-data honesty and demo isolation.
  Real local verification (2026-12-21, 7 monthly contributions, stored
  NIFTYBEES + watchlist bars): index SIP **6.76%** vs bot picks **1.51%**
  (difference 5.25 pp, paper). Frozen artifact from the same session:
  `frozen on 2026-12-21, 0 days of live out-of-sample` (50 models saved;
  awaiting post-freeze bars).

## Daily stock analysis report (signals + risk levels)

A watchlist-wide daily view reusing the deterministic rules engine over stored
daily bars. **No orders, no broker, no LLM.**

> Educational analysis, not investment advice. Signals are not guaranteed.

- **Per watchlist symbol**: latest signal, mandatory rules passed/failed
  (`conditions_passed` / `conditions_failed`), rule completion, plain-language
  `reasons` for every pass/fail, evaluated risk checks, freshness flags and
  plain reason/explanation text. Symbols without stored bars are reported in
  `excluded` with `excluded_no_data` — nothing is invented.
- **Ranking**: sorted by mandatory rules passed (descending), ties broken by
  trend strength (SMA short/long spread %, fallback close vs SMA short %), then
  symbol. The browser displays the API's ranked order unchanged.
- **Provisional bars**: if a symbol's latest bar was fetched before the 15:30
  IST NSE close on its own session date, it is flagged (`provisional: true`),
  listed in `provisional_symbols` and moved to `excluded`
  (`status: excluded_provisional`, with `exclusion_reason` + `PROVISIONAL BAR`
  warning) so unfinished-session signals are **never ranked**. Fetch the
  post-close bar to include it on the next report.
- **Risk levels** (`config.yaml → report:`, validated; all computed from stored
  bars only):
  - `account_size` (default `500000` INR virtual account),
  - `risk_per_trade_pct` (default `1.0` → risk budget = account × %),
  - `atr_stop_mult` (default `2.0` → stop distance = mult × ATR(14) from the
    latest analysis; `stop_loss = latest_close − stop distance`),
  - `reward_to_risk` (default `2.0` → `target_price = latest_close +
    reward_to_risk × stop distance`),
  - `position_size = floor(risk_budget / stop distance)` whole shares at the
    latest close; `position_value`, `position_pct_of_account` and notes are
    included. Missing/non-positive ATR or close, a stop at/below zero, or a
    budget below one share yields `n/a` / size `0` with explanatory notes (never
    a guessed price). Long-entry research illustration only.
- **Additive API**: `GET /api/analysis/report` (existing routes unchanged).
  Returns `disclaimer`, `settings`, `ranked`, `excluded`, `provisional_symbols`,
  `missing_symbols`, `warnings`, `generated_at`.
- **UI**: Dashboard "Daily stock report" table (rank, signal, rules passed with
  bar, trend strength, latest close, ATR stop, position size, 2R target) with an
  expandable `Rule breakdown` (`<details>`) listing passed/failed conditions,
  plain-language reasons and risk notes; excluded/provisional symbols are
  visibly flagged. `DEMO` fixtures are synthetic and flagged.
- **Tests**: `tests/test_daily_report.py` (9 tests: ranking/tie-breaks, ATR
  stop + risk-budget position sizing + invalid inputs, config validation,
  provisional/no-data exclusion, custom settings, JSON safety, API endpoint +
  bad-config 400) and vitest `src/lib/dailyReport.test.tsx` (helpers,
  disclaimer, ranked table/rule breakdown rendering, provisional flags,
  empty-ranking honesty, configurable labels, demo isolation).

## ML research pipeline (walk-forward model comparison, research only)

A fair, leakage-controlled comparison of three modular scikit-learn models
against the existing 6-rule engine, buy-and-hold and Nifty. **No broker, no
orders, no live trading, no LLM.** Everything below is educational research,
not investment advice.

> Educational analysis, not investment advice. Past performance does not predict future results.

- **5-year history fetch** (`python -m src.ml.pipeline --fetch`): retrieves
  ~5 years (`ml.lookback_days: 1825`) of daily bars for the configured
  watchlist, the configurable `ml.universe` (shipped with 50 NSE symbols; edit
  it as the official Nifty 50 constituents change) and the benchmark
  `ml.benchmark_symbol: "^NSEI"` (Yahoo's `^` prefix is passed through; NSE/BSE
  equities keep `.NS`/`.BO`). Uses the existing configured provider and
  `fetch_and_store` path → existing `market_bars` schema and 2-session upsert.
  Requests wait `ml.fetch.spacing_seconds` (default **3.0 s**) and retry
  `ml.fetch.max_attempts` (3) times with exponential backoff
  (`max(spacing, backoff * 2**(attempt−2))`, backoff default 2 s); one failed
  symbol never aborts the rest. The SQLite DB stays gitignored/not committed.
- **Features — past bars only** (`src/ml/features.py`, trailing windows, no
  fills): returns `ret_1d/5d/10d/20d/60d`, `rsi_14`, normalized
  `macd_line`/`macd_signal`/`macd_histogram`, `atr_pct`, `volatility_20d`,
  `ma20_dist`/`ma50_dist`/`ma20_ma50_spread`, `volume_change` vs prior 20-day
  average, and relative strength vs Nifty `rs_5d`/`rs_20d`/`rs_60d`. Rows with
  warm-up NaNs are dropped, never filled. The **target** at date `t` is the only
  forward-looking quantity: `label = 1` iff the stock's `target_horizon_days`
  (default **10**) forward close-to-close return is **strictly greater** than
  Nifty's same 10-day forward return; the last `horizon` rows have no known
  label and are dropped.
- **Models** (`src/ml/models.py`, modular registry): `logistic_regression`
  (StandardScaler + L2 lbfgs), `random_forest` (150 trees, depth 5, min leaf 5)
  and `gradient_boosting` (`HistGradientBoostingClassifier`, 120 iterations,
  lr 0.05, depth 4, L2 1.0). Fixed seeds only for model-internal randomness;
  **no random shuffle of rows** anywhere.
- **Expanding walk-forward validation** (`src/ml/validation.py`): chronological
  train blocks always start at row 0 and expand forward; each next test block
  is contiguous and later in time. A purge gap of
  `max(gap_days, target_horizon_days)` bars separates the last training sample
  from the first test sample so training labels (which look 10 days ahead)
  cannot overlap the test window (defaults: `min_train_days: 252`,
  `test_days: 126`, `gap_days: 10`). Tests assert disjoint train/gap/test
  ranges and train-only fitting.
- **OOS report** (`python -m src.ml.pipeline --report`, writes
  `reports/ml_model_comparison.json` by default; configurable `ml.report_path`):
  - classification on all walk-forward test predictions: `oos_accuracy`,
    `oos_precision` (precision = 0.0 if no positive predictions),
    test/predicted/actual positive counts;
  - long-or-cash strategy on non-overlapping horizon-spaced rebalance dates:
    return after configurable round-trip costs (`ml.transaction_cost_pct`,
    default **0.2% per active trade**, deducted from every active trade for all
    ML models, the 6-rule engine, buy-and-hold and Nifty), gross return,
    max drawdown, win rate, trade/period counts;
  - baselines on the identical OOS window/cost rule: deterministic 6-rule
    engine (`rules_engine`, same `baseline.evaluate` rules as-of each bar close),
    `buy_and_hold`, and `nifty` (`^NSEI` benchmark).
- **Survivorship-bias warning (exact, always visible)**: the report root,
  `settings`, `summary`, every API root/per-symbol view and UI (including
  fallback views) carry
  `"Universe is today's index constituents; historical results are optimistic."`
  The universe remains shipped as current index constituents; historical
  simulation over it is explicitly labeled optimistic rather than silently
  treated as point-in-time.
- **Family-wide multiple-testing control** (`src/ml/hardening.py`):
  - The tested family is **all evaluated symbol × model combinations**
    (`ml.multiple_testing`, defaults: `correction: benjamini_hochberg`,
    `alpha: 0.05`; `bonferroni` also supported and validated).
  - Raw p-values use a **one-sided exact binomial test** of non-overlapping
    horizon-spaced OOS directional accuracy `> 0.5`; overlapping 10-day target
    rows are not counted as independent samples (the exact binomial upper tail
    is computed directly, no normal approximation).
  - `raw_show_ml_view`: the symbol's best model strictly beats all three OOS
    baselines after costs (same strict raw gate as before).
  - `show_ml_view` (the effective gate): raw pass **and** the combination's
    adjusted p-value `<= alpha` after BH/Bonferroni correction across the
    family. Raw and corrected results are reported side by side: report
    `multiple_testing.results` lists all 150 tested symbol × model
    combinations with raw/adjusted p-values and raw/corrected gate flags, and
    `multiple_testing` plus `summary.multiple_testing` expose
    `raw_passing_symbols` / `corrected_passing_symbols` /
    `withheld_after_correction` and counts.
  - Each evaluated symbol's `multiple_testing` carries `raw` and `corrected`
    gate blocks (raw p, adjusted p, pass/fail); per-model metrics carry
    `p_value_raw`, `p_value_adjusted`, `significant_after_correction`.
- **Window robustness and effective sample size** (per symbol, based on its
  best model): `window_robustness` reports `walk_forward_windows` (number of
  OOS folds), for each baseline (`rules_engine`, `buy_and_hold`, `nifty`) the
  `windows_beaten` count, `windows_total`, `share` / `share_pct`, plus per-fold
  model vs baseline returns and beat flags, and
  `effective_sample_size` / `overlap_adjusted_effective_sample_size` — the
  number of non-overlapping horizon-spaced OOS periods after overlapping
  10-day targets are removed (definition included inline).
- **Frozen forward-test**: `--report` auto-freezes (`--no-freeze` skips;
  `--freeze` re-freezes from the existing report; `--frozen-on YYYY-MM-DD`
  chooses the cutoff, default latest stored session). `src/ml/frozen.py` fits
  each evaluated symbol's best reported model using only bars/labels with
  session dates `<= frozen_on`, then saves:
  - `reports/ml_frozen_models.joblib` (compressed trained models + freeze date,
    configurable `ml.frozen_model_path`),
  - `reports/ml_frozen_models.json` (human-readable metadata with
    `frozen_on`, `frozen_at`, per-symbol model/train-row/date ranges,
    `models_saved`, `artifact_sha256`; configurable `ml.frozen_metadata_path`).
  The report records this under additive `frozen_forward_test`. The Paper vs
  Index page/API loads the artifact and evaluates it only on stored rows with
  dates **strictly after `frozen_on`** (see Paper vs Index section), displaying
  the exact format `frozen on <date>, N days of live out-of-sample`.
- **TATAMOTORS failure diagnosis**: the 2026-12-21/22 live run shows
  `TATAMOTORS` Yahoo returns **HTTP 404** with no stored bars created; it is
  reported as insufficient/unavailable, not fabricated. `src/ml/failure_diagnostics.py`
  records the failure and lists the verified candidate successor tickers
  `TMPV` (`TMPV.NS`, Tata Motors Passenger Vehicles Limited) and `TMCV`
  (`TMCV.NS`, Tata Motors Limited): both resolved via the configured Yahoo
  provider (4 daily bars each, last resolved session `2026-12-18`,
  checked `2026-12-22`), with `substituted: false`. They are shown in
  `fetch_failure_diagnostics` diagnostics only — **neither is auto-substituted
  or added to `ml.universe`**; confirm a ticker resolves to real data before
  changing the universe.
- **Sanitized API contract preserved**: `GET /api/ml/report?symbol=SYMBOL`
  exposes full model/baseline metrics only when `show_ml_view` passes. When the
  corrected gate withholds a symbol (even if the raw gate passed), the view
  returns the exact fallback `"No reliable ML edge found"` with no model,
  baseline or `return_pct` metrics, while still showing the survivorship warning
  and raw-vs-corrected gate metadata. The root payload's `multiple_testing` is
  sanitized to aggregate fields (no `results` metrics) when no ML view passes;
  the offline JSON report keeps the full audit table. Existing routes unchanged.
- **UI**: AI Analysis page includes the per-symbol "ML research view" with the
  exact survivorship-bias warning (always visible), raw-vs-corrected gate panel
  (raw p, adjusted p, correction, alpha, why withheld), window-robustness panel
  (window counts, share beating each baseline, effective N), and best-model
  comparison only when proven; otherwise only `"No reliable ML edge found"` and
  why, with no leaked metrics. The exact disclaimer appears in the report JSON,
  API payloads and UI (`DEMO` fixtures are synthetic and explicitly flagged).
- **Tests**: `tests/test_ml_pipeline.py` (16 tests: feature leakage checks,
  target/tail drop, strict beats equal returns, expanding purged walk-forward
  splits & train-only fitting, exact cost/drawdown/win-rate math,
  classification metrics, strict-best-model gate, config validation, 3 s
  spacing/exponential retry/failure isolation/1825-day lookback/existing
  schema, report JSON safety and API fallback sanitization) plus
  `tests/test_ml_hardening.py` (10 tests: exact binomial/BH/Bonferroni math,
  raw vs corrected gate side-by-side, Bonferroni config, window counts/shares/
  effective N, pipeline report integration, sanitized API no-metric fallback
  while showing raw vs corrected, freeze trains only through cutoff and
  post-freeze forward evaluation passes only strict `> frozen_on` rows,
  frozen forward API status after loading saved artifact, unavailable/awaiting
  frozen status, TATAMOTORS verified-successor diagnostics without
  substitution). Frontend vitest `src/lib/ml.test.tsx` (6 tests) covers exact
  disclaimer/fallback, proven comparison table, raw-vs-corrected withheld panel
  without metrics, warning in fallback, and demo isolation.
  Live local verification on 2026-12-21/22 (`yahoo`; 52 requested symbols
  incl. `^NSEI` — 50 configured index constituents + watchlist-only `TITAN` +
  benchmark; 8 expanding folds, first/last test `2023-04-10` → `2026-12-07`):
  50 of 51 equity symbols evaluated, `TATAMOTORS` unavailable (Yahoo 404),
  3 models. **150 symbol × model combinations tested.** Raw gate passed 6
  symbols (`LT`, `AXISBANK`, `MAXHEALTH`, `WIPRO`, `NESTLEIND`, `ONGC`);
  **after BH correction at alpha=0.05, 0 symbols pass** — all 6 are withheld
  (`show_ml_view: false`; e.g. `LT` raw p=0.104087, adjusted p=0.74348) and
  the API returns the exact fallback for every symbol. Best-model counts:
  logistic regression 20, random forest 16, gradient boosting 14. Frozen
  artifact: 50 models saved, `frozen_on: "2026-12-21"`, metadata SHA-256
  `83fe31cf7156eefdb63bb10c2582a79787311abfcef7a2923ee49a4c3481d438`; paper
  summary label `frozen on 2026-12-21, 0 days of live out-of-sample`
  (awaiting post-freeze bars). `reports/ml_model_comparison.json` is computed
  from fetched data stored in the gitignored local DB; these are historical
  research results, not forecasts.

## Observability, explainability & the "How it works" page

Everything in this section is additive and analysis-only. Existing
`/api/ml/report` payloads, report JSON contracts, SQLite schema, frozen
artifacts, and strategy/paper code are unchanged. New artifacts live under
`reports/`; the additive API route is `GET /api/ml/how-it-works` and the
additive frontend route is `/how-it-works` (nav item **How it works**). The
page visibly flags DEMO fixtures; missing artifacts are shown honestly as
`available: false` with a regeneration hint, never as fabricated numbers, and
no server filesystem paths are returned.

### Pipeline profile (`reports/pipeline_profile.json`)

`src/ml/profiling.py` instruments the pipeline with `perf_counter` wall-clock
time, row counts and memory per non-overlapping stage, and
`src/ml/pipeline.py` writes the profile. Stages:

- `fetch` — provider fetch when `--fetch` runs (`provider_fetch`), and stored
  SQLite bar loading (`stored_db_load`) when `--report` / research runs.
- `feature_build` — trailing features plus forward relative-return labels
  (`src/ml/features.py`).
- `walk_forward` — chronological expanding split construction only
  (`expanding_walk_forward_splits`).
- `training` — fold model fits/predictions (`fit_predict` in `src/ml/models.py`).
- `evaluation` — OOS classification metrics, cost-aware simulations, rule/
  buy-and-hold/Nifty baselines, fold robustness and the family-wide
  multiple-testing gate (`src/ml/validation.py` + `src/ml/hardening.py`).

Memory is measured with process max RSS/increment for every stage plus
`tracemalloc` current/peak/increment on lightweight stages. Heavy tree-model
training folds are measured by process RSS only (Python tracing is paused there
to avoid a large timing overhead). `tracemalloc` values of `0.0` for `training`
in the artifact mean "not traced", not zero allocation. Timings and memory are
machine/load dependent engineering diagnostics, not market results.

Commands:

```bash
source .venv/bin/activate
python -m src.ml.pipeline --fetch              # provider fetch (instruments fetch stage)
python -m src.ml.pipeline --report             # writes ml_model_comparison.json + pipeline_profile.json; auto-freezes
python -m src.ml.pipeline --report --no-freeze # avoid changing frozen artifacts
python -m src.ml.explainability --symbol RELIANCE
python -m src.ml.leakage_demo --symbol RELIANCE
python -m src.ml.scale_benchmark
```

Actual local profile generated `2026-12-22T06:57:02Z` from the gitignored local
SQLite DB (stored-bar loading only in this run; 52 stored-DB loads = benchmark +
51 equity candidates; 50 evaluated, `TATAMOTORS` still insufficient/unavailable
as documented above). Total wall time **60.034296 s**, instrumented stages
**59.946610 s**:

| Stage | Calls | Wall time | Rows in → out | Row counts | Process max RSS (MB) / RSS increment (MB) | tracemalloc peak (MB) |
|---|---:|---:|---:|---|---:|---:|
| `fetch` | 52 | 0.372388 s | 52 → 62,622 | `symbols=52`, `stored_bars=62,622` | 222.8281 / +1.5000 | 1.3024 |
| `feature_build` | 50 | 1.982373 s | 61,387 → 57,837 | `symbols=50`, `feature_rows=57,837` | 222.8281 / +5.1719 | 1.7559 |
| `walk_forward` | 50 | 0.001664 s | 57,837 → 44,737 | `symbols=50`, `folds=396`, `train_rows=273,420`, `test_rows=44,737` | 222.8281 / 0.0000 | 0.0033 |
| `training` | 1,188 | 50.488718 s | 820,260 → 134,211 | `model_fits=1,188`; 396 fits/model (396 folds × 3 models); `train_rows=820,260`, `test_rows=134,211` | 222.8281 / +0.9062 | 0.0000 (not traced; RSS used) |
| `evaluation` | 251 | 7.101467 s | 139,166 → 22,739 | `models_evaluated=150`, `baseline_evaluations=150`, `folds_evaluated=396`, `multiple_testing_tests=150`, `oos_rows=134,211`, `rebalance_periods=18,032`, `symbols_evaluated=50` | 222.9375 / +0.1094 | 0.2160 |

Per-operation training split: `fold_fit:logistic_regression` 0.898919 s (396
calls), `random_forest` 35.797232 s (396), `gradient_boosting` 13.792567 s
(396). Profile environments/versions and the exact measurement notes are in
`reports/pipeline_profile.json`; rerun commands above for this machine's current
numbers rather than treating these as fixed.

### Feature explainability (`reports/ml_explainability.json`)

`src/ml/explainability.py` rebuilds one chosen symbol's leakage-free feature
frame from stored bars only (`ml.explainability_symbol`, default `RELIANCE`),
uses the most recent complete chronological walk-forward fold (falling back to
the last fold if none is complete), trains each configured model on that fold's
training rows only, and computes
`sklearn.inspection.permutation_importance(scoring="accuracy", n_repeats=5,
random_state=42)` on the held-out test rows. A model's importance is the mean
accuracy drop achieved by shuffling one feature. The page shows the full feature
list, importances for every model, and a few deterministic held-out examples
with the feature values that drove the prediction; logistic examples also show
standardized coefficient × value log-odds contributions. **Feature importance
is not causation** — it is specific to this fitted model, fold and historical
sample; correlated features can share/mask importance and changing a feature in
the real world need not change future returns.

Actual local run (`2026-12-22`, `RELIANCE`, NSE, chosen fold 7: train
`2022-03-17` → `2026-04-20`, 1,008 rows; 10-row purge gap; held-out test
`2026-05-06` → `2026-11-04`, 126 rows; 1,165 feature rows; positive-label rate
0.44206). Chosen model is `gradient_boosting` from the existing report's
`best_model` (`selection_source: report.best_model`) — not re-selected on the
test fold. Sample test diagnostic (not proof of an edge):

| Model | Held-out accuracy | Precision | Top feature importances (mean accuracy drop) |
|---|---:|---:|---|
| `logistic_regression` | 0.531746 | 0.310345 | `atr_pct` 0.063492, `rs_20d` 0.063492, `macd_signal` 0.060317 |
| `random_forest` | 0.658730 | 0.619048 | `rs_20d` 0.034921, `atr_pct` 0.031746, `rs_60d` 0.031746 |
| `gradient_boosting` | 0.587302 | 0.458333 | `rs_60d` 0.041270, `macd_signal` 0.036508, `rs_20d` 0.033333 |

Example held-out predictions shown by the page (each lists its five driving
features with value, training mean/std, z-score and, where available, log-odds
contribution): `2026-06-12` predicted 1 / actual 0 (probability 0.843042;
missed highest-confidence long), `2026-08-06` predicted 0 / actual 1
(probability 0.116209; missed lowest-confidence cash), `2026-08-07` predicted 0
/ actual 0 (probability 0.153644; correct). Forward/benchmark returns and
feature values are read directly from the stored frame and saved in the JSON.

### Leakage demonstration — WHAT NOT TO DO (`reports/leakage_demo.json`)

`src/ml/leakage_demo.py` is an explicitly labeled teaching script, **never**
used by the real gate or report. It compares an honest purged chronological
walk-forward logistic regression with deliberately broken variants on the same
stores: (1) random row shuffle across all rows (destroys chronology and lets
overlapping/neighboring targets leak), and (2) adding
`future_10d_excess_return = forward_return - benchmark_forward_return` as a
feature (computed from future closes — effectively the answer key).

> **DEMONSTRATION ONLY — WHAT NOT TO DO:** these deliberately leaky methods
> break chronological validation or use future data. Their inflated accuracy is
> an artifact, not a real result or an ML edge.

Actual local run (`RELIANCE`, logistic regression, 1,165 feature rows, 8 folds):

| Method | Accuracy | Precision | Test rows | Inflation vs honest |
|---|---:|---:|---:|---:|
| Honest purged chronological walk-forward | 0.496124 | 0.418685 | 903 | — |
| Leaky: random row shuffle | 0.558219 | 0.526316 | 292 | +0.062095 |
| Leaky: future-data feature | 0.975637 | 0.989848 | 903 | +0.479513 |

The lesson: if accuracy looks too good, inspect the split and feature timing
first. The honest result here is near chance and no symbol passes the corrected
production gate; the leaky numbers are meaningless as performance.

### Scale benchmark (`reports/scale_benchmark.json`)

`src/ml/scale_benchmark.py` runs the same trailing feature calculation
(`sma20_dist = close[t] / mean(close[t-19 .. t]) - 1`, window 20, first 20 rows
warm-up) in a plain Python loop, vectorized pandas
(`Series.rolling(20).mean()`) and NumPy (`cumsum` rolling window) over
deterministic **synthetic** closes of 10k, 100k, 1M and 5M rows. Native input
containers are built before timing; outputs are verified against the NumPy
reference with `np.allclose`. No market data or model behavior is involved.
Actual local run (`2026-12-22`; Python 3.14.7, NumPy 2.5.4, pandas 3.0.6,
macOS arm64, 10 CPUs):

| Input rows | Repeats | Python loop (s) | pandas vectorized (s) | NumPy vectorized (s) | `np.allclose` |
|---:|---:|---:|---:|---:|---|
| 10,000 | 5 | 0.000547 | 0.000079 | 0.000028 | all true |
| 100,000 | 3 | 0.005935 | 0.000516 | 0.000290 | all true |
| 1,000,000 | 2 | 0.057919 | 0.004846 | 0.003135 | all true |
| 5,000,000 | 1 | 0.289825 | 0.024162 | 0.015490 | all true |

All methods matched the reference (max absolute difference 0, 5e-12, 4.6e-11
and 1.82e-10 respectively); timings vary by machine and are synthetic
implementation-cost measurements only. The same warning is embedded in the
JSON, CLI output and UI.

## Learning guide: follow the pipeline stage by stage

Run the research pipeline in order (research only — no orders/broker/live
trading code; stored SQLite bars and fetched data stay gitignored):

1. **Raw data & storage** — `src/ml/pipeline.py` (`fetch_ml_history`,
   `run_ml_research`) uses the existing provider through
   `src/marketdata/service.py` / `src/storage.py`; scheduled refresh lives in
   `src/refresh.py`. `--fetch` requests ~5 years (`lookback_days=1825`) for the
   watchlist, `ml.universe` and `^NSEI` benchmark using existing `market_bars`
   and 2-session upsert, with spacing/retries/failure isolation. Today's index
   constituents create survivorship bias (the warning always shows). `--report`
   reads stored bars only.
2. **Features & forward label** — `src/ml/features.py` (`build_feature_frame`):
   trailing-only returns (`ret_1d/5d/10d/20d/60d`), Wilder RSI, normalized MACD
   line/signal/histogram, ATR%, 20-day volatility, MA distances/spread, volume
   change, and relative strength (`rs_5d/20d/60d`) vs Nifty. Each row uses bars
   at or before its date; warm-up NaNs are dropped, never filled. The label is
   the only forward-looking quantity: `1` iff the stock's next
   `target_horizon_days` (default 10) return is strictly greater than Nifty's;
   unknown tail rows are dropped.
3. **Walk-forward splits & purge gap** — `src/ml/validation.py`
   (`expanding_walk_forward_splits`): expanding chronological train windows from
   row 0, contiguous next test blocks, gap `max(gap_days, target_horizon_days)`
   (defaults 10) so a training label cannot overlap the test window. Rows are
   never shuffled.
4. **Model training** — `src/ml/models.py` (`build_model`, `fit_predict`):
   logistic regression (StandardScaler + L2), random forest (150 trees, depth
   5, min leaf 5) and gradient boosting (`HistGradientBoostingClassifier`, 120
   iterations, depth 4). Each fold creates fresh models and fits only that
   fold's training rows; fixed seeds do not randomize row order.
5. **Cost-aware OOS evaluation** — `src/ml/validation.py`
   (`evaluate_models_and_baselines`, `simulate_strategy`,
   `classification_metrics`): classification metrics over all OOS predictions;
   long-or-cash simulation on non-overlapping horizon-spaced rebalance dates with
   round-trip `ml.transaction_cost_pct` (default 0.2% per active trade) applied
   identically to models, the 6-rule engine, buy-and-hold and Nifty. Per-fold
   robustness, effective non-overlapping sample size and window counts live in
   `src/ml/hardening.py` (`summarize_walk_forward_windows`).
6. **False-positive control** — `src/ml/hardening.py` (`binomial_upper_tail`,
   `benjamini_hochberg`, `bonferroni`, `multiple_testing_control`,
   `apply_multiple_testing_gate`) and `src/ml/pipeline.py`. Every evaluated
   symbol × model combination gets a one-sided exact binomial accuracy p-value
   on non-overlapping periods; a symbol can show an ML view only if its best
   model beats all baselines after costs AND survives family-wide BH/Bonferroni
   correction. Defaults: BH, alpha 0.05. Otherwise the exact message is
   `No reliable ML edge found` and the API withholds model/baseline metrics.
7. **Frozen forward test** — `src/ml/frozen.py` (`freeze_trained_models`,
   `evaluate_frozen_forward`, artifact loading) + `src/paper/portfolio.py`.
   `--report` saves the best models (`reports/ml_frozen_models.joblib` and
   metadata JSON) with `frozen_on`; Paper vs Index evaluates only rows strictly
   after that date and labels the result `frozen on <date>, N days of live
   out-of-sample`. `--no-freeze` leaves existing frozen artifacts untouched.
8. **Report, API & existing ML UI** — `src/ml/report.py`
   (`load_ml_report`, `build_ml_api_payload`, `build_symbol_ml_view`),
   `src/api/app.py` (`/api/ml/report`) and the existing AI Analysis ML view
   (`frontend/src/pages/Analysis.tsx` and `frontend/src/lib/ml.test.tsx`). The
   report JSON is `reports/ml_model_comparison.json`; existing sanitization and
   fallback contracts remain unchanged.
9. **Pipeline profiling** — `src/ml/profiling.py` (`PipelineProfiler`,
   `stage_ctx`, `write_pipeline_profile`) integrated into `src/ml/pipeline.py`
   and `src/ml/validation.py`; output `reports/pipeline_profile.json`, shown on
   `/how-it-works`.
10. **Explainability** — `src/ml/explainability.py` (`explain_symbol`,
    `write_explainability`); output `reports/ml_explainability.json`; teaches
    permutation importance and why importance is not causation.
11. **Leakage demonstration** — `src/ml/leakage_demo.py` (`run_leakage_demo`,
    `write_leakage_demo`); output `reports/leakage_demo.json`; explicitly
    marked WHAT NOT TO DO.
12. **Scale benchmark** — `src/ml/scale_benchmark.py`
    (`benchmark_feature_calculation`, `write_scale_benchmark`); output
    `reports/scale_benchmark.json`; synthetic timings with output verification.
13. **How-it-works API/UI** — `src/ml/education.py`
    (`build_how_it_works_payload`, `LEARNING_GUIDE`) + additive route in
    `src/api/app.py` + `frontend/src/api/{types,client,source,demo}.ts` +
    `frontend/src/pages/HowItWorks.tsx` + `frontend/src/App.tsx` +
    `frontend/src/lib/nav.ts`. This page renders the profile, chosen-symbol
    feature importances/examples, leakage warning, benchmark and this guide.
14. **Tests** — `tests/test_ml_education.py`, `tests/test_ml_hardening.py`,
    `tests/test_ml_pipeline.py`, `tests/test_api.py`, plus frontend
    `src/lib/howItWorks.test.tsx`, `src/lib/nav.test.ts` and
    `src/routes.test.tsx`.

## Intraday readiness design (design only — no intraday data fetched)

**Status: proposal only.** No intraday fetch path, schema, Parquet write,
scheduler, UI or broker integration has been added; no 1m/5m data has been
fetched or committed. All provider-specific numbers below must be checked
against current provider documentation/terms before any implementation.

### Storage design (1m/5m Parquet, partitioned by symbol/month)

Proposed path layout (columnar Parquet, one dataset per frequency/exchange):

```text
data/intraday/parquet/frequency={1m|5m}/exchange={NSE|BSE}/symbol={SYMBOL}/year={YYYY}/month={MM}/part-*.parquet
```

- Partition by frequency, exchange, symbol and month (year/month nested under
  symbol); query only the symbols/months needed for one walk-forward window.
- Required columns: `timestamp_utc` (bar open or bar close with a named
  convention), `session_date_ist`, `symbol`, `exchange`, `frequency`,
  `open`, `high`, `low`, `close`, `volume`, `source`, `ingested_at`,
  `is_final`/provisional flag if the provider emits forming bars.
- Bars are UTC/IST-consistent, session-boundary aware (09:15–15:30 IST for NSE
  equities; holidays/weekends absent), deduplicated by
  `(exchange, symbol, frequency, timestamp_utc)` with atomic partition writes
  and upsert/rewrite rules that never overwrite older final bars with partial
  ones. The existing daily SQLite schema remains unchanged for the current app.
- Resampling 1m → 5m must align to session open (not naive clock bins across
  overnight gaps), drop incomplete final buckets unless explicitly marked, and
  warm up indicators with prior sessions within the same session/day logic.
- Plan for corporate actions/splits and retention (raw 1m is much larger than
  daily/5m); record adjustment policy/tests before trusting continuity.

### Provider limits — all values `"verify"`

No provider limit is asserted here; these fields are deliberately marked
`"verify"` and must be measured/confirmed before coding any ingestion:

| Question / provider | Value | Status |
|---|---|---|
| Existing provider: max 1m lookback depth | `"verify"` | `"verify"` |
| Existing provider: max 5m lookback depth | `"verify"` | `"verify"` |
| Existing provider: rate limits / request cap / throttling | `"verify"` | `"verify"` |
| Existing provider: pre/post-market, auction, partial-bar behavior | `"verify"` | `"verify"` |
| Existing provider: split/dividend adjustment and timestamp convention | `"verify"` | `"verify"` |
| Alternative provider: coverage, auth, terms, redistribution | `"verify"` | `"verify"` |
| NSE/BSE official feeds: licensing, latency, entitlement, costs | `"verify"` | `"verify"` |

Before implementation: verify limits empirically on a tiny sample outside this
repo's pipeline, record terms-of-service compliance, estimate API/storage costs,
and decide whether the research universe must shrink to a liquid subset.

### Cost and evaluation changes for intraday

- Daily `0.2%` round-trip default is **not** assumed appropriate for intraday;
  model explicit spread/slippage, brokerage/statutory charges (STT, exchange
  fees, SEBI, stamp duty, GST — current rates `"verify"`), and both entry/exit
  sides. Expect far higher turnover and cost drag per unit edge; report cost
  sensitivity and net return after costs on every trade/period, with no fills
  assumed at the signal bar close unless latency is documented.
- Signals/features at bar close must execute no earlier than the next bar open
  (or apply a documented execution delay); avoid using the current forming bar's
  final high/low/close. Include overnight/session gap risk and liquidity/tick
  constraints; test sparse/illiquid minutes and no data gap filling.
- Track intraday turnover, holding time, trade counts, capacity/lot sizing and
  slippage distribution alongside accuracy/return; accuracy on overlapping
  intraday horizons is not independent evidence.

### Walk-forward and validation changes for intraday

- Split by chronological **sessions/bars**, never by shuffled rows. Purge gap
  must be at least the label horizon in bars/minutes plus execution delay
  (e.g. a 30-minute label needs at least 30 minutes of purge; overnight gaps
  need explicit treatment), and expanding folds must warm up indicators from
  prior sessions without leaking test-session bars.
- Evaluation must use non-overlapping horizon-spaced periods within sessions
  and across session closes, and avoid treating overlapping intraday labels as
  independent trials. Handle session boundaries, holidays (2026 NSE dates are
  configured; optional 2027 dates are not invented), early closes and timezone
  conversions explicitly. The multiple-testing family grows by
  symbols × models × frequencies × horizons × sessions; pre-register tests or
  apply BH/Bonferroni across the whole family. Freeze models with an explicit
  cutoff timestamp and evaluate only strictly later final bars.
- Intraday readiness remains a design document until provider limits are
  verified and a separate, reviewed data/validation project is approved; no
  intraday fetch has been executed here.

## Tests

```bash
source .venv/bin/activate
pytest -q          # 218 tests currently pass
python -m py_compile app.py src/*.py src/marketdata/*.py src/analysis/*.py src/strategy/*.py src/api/*.py src/paper/*.py src/ml/*.py tests/*.py
```

Backend ML hardening tests (`tests/test_ml_hardening.py`, 10 tests, offline):
p-value corrections (exact binomial/BH/Bonferroni), family-wide gate raw vs
corrected side by side, Bonferroni option, window counts/shares/effective N,
pipeline report integration + warning + strict JSON, sanitized API withholding
metrics, freeze cutoff training invariance + strict post-freeze evaluation
(including paper summary flow), frozen API status loading saved artifact,
unavailable/awaiting status, and TATAMOTORS verified-successor diagnostics
without substitution. Existing `tests/test_ml_pipeline.py` (16 tests) remains
intact.

New observability/education tests (`tests/test_ml_education.py`, 11 tests,
offline deterministic fixtures): pipeline profiler fetch-stage instrumentation
and all five research stages + CLI profile writing without changing report
contract, chosen-symbol explainability features/importances/examples/causation
note and honest insufficient-data fallback, leaky random-shuffle/future-feature
demo warning + accuracy inflation, scale benchmark method agreement/timings/CLI,
additive `/api/ml/how-it-works` loading/missing-artifact/path-sanitization while
keeping `/api/ml/report` fallback contract, and config/env path validation.
Frontend vitest `src/lib/howItWorks.test.tsx` (3 tests) covers demo flag/section
coverage, server-rendered profile/explainability/leakage warning/benchmark/guide,
and honest missing-artifact fallbacks; nav/routes tests include `/how-it-works`.

Backend API tests (`tests/test_api.py`, TestClient, isolated tmp config+DB):
health/watchlist CRUD/market status/bars/analysis/series/evaluate/record-dedupe/
history/config-strategy display + validated updates + HTTP error codes.

Frontend (`frontend/`):

```bash
npm install
npm test        # vitest: 48 tests pass (9 files) — includes 6 ML + 9 paper + 3 How-it-works tests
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

Scheduled-refresh + bar-quality tests (offline, tmp DB):
- `test_bar_upsert.py` — partial bar corrected on re-fetch (2 most recent
  sessions per symbol), older rows never overwritten, row counts unchanged
- `test_trading_calendar.py` — IST conversion, 15:30 close boundary, 2026 NSE
  holidays, weekends, provisional-bar boundaries, staleness vs completed sessions
- `test_refresh.py` — spacing/lookback/storage reuse, retry + exponential
  backoff, partial-failure isolation, weekend/holiday skip (+ `--force`),
  staleness + provisional warnings, CLI exit codes
- `test_provisional_engine.py` — provisional warning on analysis/engine with
  identical signal output, latest-bar-only rule, missing fetched-time handling
- `test_api.py` additions — additive `/api/market/status` fields, provisional
  flag, staleness flag + warning log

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
