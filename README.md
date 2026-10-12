# MyStockBot — Phase 1 Foundation

Personal AI-assisted research dashboard for Indian equities (NSE/BSE).
Phase 1 only: config + watchlist + local SQLite + placeholder NO-TRADE dashboard.
No live orders, no payments, no F&O. All trades manual via Groww.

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

- `app.py` — Streamlit dashboard
- `src/config.py` — YAML + env loading
- `src/validation.py` — Pydantic models (Instrument, PriceBar, SignalReport)
- `src/storage.py` — SQLite (watchlist, signals, paper_trades, app_logs)
- `src/logging_utils.py` — file + console logs
- `tests/` — pytest suite

## Safety

- `execution_status` is always `NOT EXECUTED — USER DECISION REQUIRED`.
- Invalid/stale data must block signals (enforced from Phase 2 onward).
- No secrets in repo; see `.env.example`.
