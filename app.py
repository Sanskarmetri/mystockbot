"""MyStockBot Phase 1 dashboard — research only, no order execution."""
from __future__ import annotations

from pathlib import Path
import sys

import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.config import get_watchlist, load_config  # noqa: E402
from src.logging_utils import get_logger  # noqa: E402
from src import storage  # noqa: E402
from src.validation import make_no_trade  # noqa: E402

st.set_page_config(page_title="MyStockBot — Phase 1", layout="wide")

try:
    cfg = load_config(ROOT / "config.yaml")
except Exception as e:
    st.error(f"Config load failed: {e}")
    st.stop()

logger = get_logger(level=cfg.get("logging", {}).get("level", "INFO"),
                    log_file=str(ROOT / cfg.get("logging", {}).get("file", "logs/mystockbot.log")))
db_path = ROOT / cfg.get("storage", {}).get("sqlite_path", "data/mystockbot.db")
storage.init_db(db_path)

# Seed watchlist from config on first run
existing = {(w["symbol"], w["exchange"]) for w in storage.list_watch(db_path)}
for w in get_watchlist(cfg):
    if (w["symbol"], w["exchange"]) not in existing:
        storage.add_watch(w["symbol"], w["exchange"], db_path)

st.title("MyStockBot — Analysis Report (Phase 1)")
st.caption("Decision support only. No live orders. All trades manual via Groww.")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Mode", cfg.get("app", {}).get("mode", "research-only"))
with col2:
    st.metric("Strategy", f"{cfg['strategy']['name']} v{cfg['strategy']['version']}")
with col3:
    st.metric("Data source", cfg.get("data", {}).get("default_source", "not-configured"))

st.divider()

# Watchlist
st.subheader("Watchlist")
watch = storage.list_watch(db_path)
if watch:
    st.table(watch)
else:
    st.info("Watchlist empty.")

with st.form("add_watch"):
    c1, c2, c3 = st.columns([2, 1, 1])
    sym = c1.text_input("Symbol (e.g. RELIANCE)").strip().upper()
    exch = c2.selectbox("Exchange", ["NSE", "BSE"])
    submitted = c3.form_submit_button("Add")
    if submitted:
        if not sym:
            st.warning("Enter a symbol.")
        else:
            try:
                storage.add_watch(sym, exch, db_path)
                logger.info(f"Watchlist add {sym} {exch}")
                st.rerun()
            except ValueError as e:
                st.error(str(e))

# Recommendations (Phase 1: always NO-TRADE)
st.subheader("Recommendations — placeholder")
st.warning("Phase 1 generates NO-TRADE only. Analysis engine lands in Phase 3.")
for w in watch:
    rep = make_no_trade(
        instrument=w["symbol"],
        exchange=w["exchange"],
        strategy=cfg["strategy"]["name"],
        strategy_version=cfg["strategy"]["version"],
        data_source=cfg.get("data", {}).get("default_source", "not-configured"),
    )
    with st.expander(f"{rep.instrument} ({rep.exchange}) — {rep.signal}"):
        st.write(f"**Signal:** {rep.signal}")
        st.write(f"**Reason:** {rep.reason}")
        st.write(f"**Data freshness:** {rep.data_freshness}")
        st.write(f"**Warnings:** {rep.data_quality_warnings}")
        st.write(f"**Execution status:** {rep.execution_status}")
        if st.button(f"Record signal for {rep.instrument}", key=f"rec-{rep.instrument}-{rep.exchange}"):
            storage.save_signal(rep.model_dump(mode="json"), db_path)
            st.success("Recorded.")

# History
st.subheader("Signal history")
signals = storage.list_signals(limit=50, db_path=db_path)
if signals:
    st.table([
        {k: s[k] for k in ("id", "instrument", "exchange", "signal", "strategy",
                           "strategy_version", "analysis_timestamp", "created_at")}
        for s in signals
    ])
else:
    st.info("No signals recorded yet.")

# Risk / config visibility (§15: sources and timestamps visible)
with st.expander("Risk limits & config"):
    st.json({
        "risk": cfg.get("risk", {}),
        "data": cfg.get("data", {}),
        "strategy": cfg.get("strategy", {}),
        "db": str(db_path),
    })

st.caption("Limitations: no live data, no profitability claim. See spec §14.")
