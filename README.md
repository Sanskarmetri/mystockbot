# MyStockBot — Phase 2 (Market-Data Ingestion)

Personal AI-assisted research dashboard for Indian equities (NSE/BSE).
Phase 2 adds read-only historical OHLCV ingestion. Still NO-TRADE only:
no strategy engine, no orders, no payments, no F&O. All trades manual via Groww.

## Quickstart (Apple Silicon Mac)

```bash
cd ~/mystockbot
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pytest -q
streamlit run app.py
```

Config: `config.yaml`. DB: `data/mystockbot.db`. Logs: `logs/mystockbot.log`.

## Structure

- `app.py` — Streamlit dashboard (watchlist, market-data viewer, NO-TRADE list)
- `src/config.py` — YAML + env loading
- `src/validation.py` — Pydantic models (Instrument, PriceBar, SignalReport)
  + freshness helpers (`is_stale`, `freshness_label`, `find_duplicate_timestamps`)
- `src/storage.py` — SQLite (watchlist, signals, paper_trades, app_logs, market_bars)
- `src/marketdata/base.py` — `MarketDataProvider` protocol + `ProviderResult`
- `src/marketdata/stooq.py` — Stooq free daily CSV provider (read-only)
- `src/marketdata/service.py` — fetch-and-store orchestration (no strategy logic)
- `src/logging_utils.py` — file + console logs
- `tests/` — pytest suite (all provider tests mocked; no network required)

## Provider: Stooq free daily CSV

- Endpoint: `https://stooq.com/q/d/l/?s=<symbol>.in&i=d`, no API key.
- Selected because: no key/signup/cost, daily history for NSE India names,
  plain CSV over HTTPS, implementable with existing deps (`requests`+`pandas`
  already present). No new dependency added in Phase 2.
- Symbol mapping: NSE `RELIANCE` → `reliance.in` (lowercase + `.in`).
  BSE uses the same mapping best-effort with an explicit warning.
- Evaluated alternatives:
  - Yahoo Finance / yfinance: broader coverage + intraday, but aggressive
    rate limits, unofficial scraping, extra dependency, ToS uncertainty.
  - NSE official site API: no stable public contract, cookie-gated, bot
    blocking; unsuitable without reverse-engineering + ToS review.
  - Groww Trade API: official and authoritative, but requires account +
    API key/auth; explicitly out of scope until Phase 7. No auth added here.

### Data limitations (read before trusting any chart)

- Unofficial, delayed end-of-day data — NOT exchange-authoritative real-time.
- Daily frequency only; timestamps are trading dates stored as midnight UTC.
- Gaps, late corrections, adjustment quirks, and missing symbols are possible.
- Empty/unknown-symbol responses surface as errors; malformed rows are
  skipped with warnings. Missing observations are NEVER filled or fabricated.
- Duplicate `(symbol, exchange, source, frequency, timestamp)` rows are
  ignored by SQLite primary key.
- Freshness TTL default 1440 min (24 h) suits EOD data; anything older shows
  STALE in the dashboard. Stale data is research history, not a live quote.

## Configuration (`config.yaml` → `data:`)

```yaml
data:
  provider: "stooq"
  freshness_ttl_minutes: 1440
  default_source: "stooq"
  default_frequency: "1d"
  stooq_base_url: "https://stooq.com/q/d/l/"
  timeout_seconds: 15
  lookback_days: 180
```

Env overrides: `MYSTOCKBOT_CAPITAL`, `MYSTOCKBOT_DB`.

## Dashboard

1. Manage watchlist.
2. Select instrument → Fetch history (graceful errors, warnings shown).
3. Inspect latest observation: source, timestamp, frequency, freshness.
4. Price (close) + volume charts, history table, validation notes.
5. Recommendations remain NO-TRADE placeholders with
   `NOT EXECUTED — USER DECISION REQUIRED`.

## Tests

```bash
pytest -q
python -m py_compile app.py src/*.py src/marketdata/*.py tests/*.py
```

New Phase 2 tests (mocked, offline):
- `test_marketdata_stooq.py` — CSV parsing, malformed/empty/rate-limit/network cases
- `test_marketdata_service.py` — save/dedupe, warning+error passthrough, no gap filling
- `test_marketdata_storage.py` — PK dedupe, ordering, latest-bar lookup
- `test_marketdata_validation.py` — missing/invalid OHLC, negative volume, duplicates, stale

## Safety

- `execution_status` is always `NOT EXECUTED — USER DECISION REQUIRED`.
- Retrieval is separate from strategy logic (no strategy engine in Phase 2).
- No Groww auth, no order/payment/live-trading code.
- No secrets in repo; see `.env.example`.
