"""MyStockBot Phase 3 dashboard — research only, no order execution."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
import sys

import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from src.analysis.report import (  # noqa: E402
    analysis_series,
    analyze_symbol,
    format_value,
)
from src.strategy.engine import evaluate_symbol_with_config  # noqa: E402
from src.config import get_watchlist, load_config  # noqa: E402
from src.logging_utils import get_logger  # noqa: E402
from src import storage  # noqa: E402
from src.strategy.models import Position  # noqa: E402
from src.validation import freshness_label, is_stale  # noqa: E402
from src.marketdata.service import fetch_and_store  # noqa: E402
from src.marketdata import get_provider  # noqa: E402

st.set_page_config(page_title="MyStockBot — Phase 4", layout="wide")

try:
    cfg = load_config(ROOT / "config.yaml")
except Exception as e:
    st.error(f"Config load failed: {e}")
    st.stop()

data_cfg = cfg.get("data", {})
logger = get_logger(level=cfg.get("logging", {}).get("level", "INFO"),
                    log_file=str(ROOT / cfg.get("logging", {}).get("file", "logs/mystockbot.log")))
db_path = ROOT / cfg.get("storage", {}).get("sqlite_path", "data/mystockbot.db")
storage.init_db(db_path)

# Seed watchlist from config on first run
existing = {(w["symbol"], w["exchange"]) for w in storage.list_watch(db_path)}
for w in get_watchlist(cfg):
    if (w["symbol"], w["exchange"]) not in existing:
        storage.add_watch(w["symbol"], w["exchange"], db_path)

st.title("MyStockBot — Analysis Report (Phase 4)")
st.caption("Decision support only. No live orders. All trades manual via Groww. "
           "Market data: free, delayed, unofficial — not exchange real-time.")

col1, col2, col3 = st.columns(3)
with col1:
    st.metric("Mode", cfg.get("app", {}).get("mode", "research-only"))
with col2:
    st.metric("Strategy", f"{cfg['strategy']['name']} v{cfg['strategy']['version']}")
with col3:
    st.metric("Data provider", f"{data_cfg.get('provider','stooq')} ({data_cfg.get('default_frequency','1d')})")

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

st.divider()

provider_name = data_cfg.get("provider", "yahoo")
frequency = data_cfg.get("default_frequency", "1d")
ttl = int(data_cfg.get("freshness_ttl_minutes", 1440))
lookback = int(data_cfg.get("lookback_days", 180))

# ---- Market data (provider from config; delayed, research-only) ----
st.subheader(f"Market Data — {provider_name} daily (delayed, research-only)")
st.info(
    "Free, unofficial end-of-day data — delayed; gaps possible. "
    "Blocked/empty/malformed responses surface as explicit errors and never "
    "become price records. Missing rows are never filled. Verify before any decision. "
    "See README 'Provider status' for the current provider situation."
)

a_cfg = cfg.get("analysis", {})
A_PARAMS = {
    "sma_short": int(a_cfg.get("sma_short", 20)),
    "sma_long": int(a_cfg.get("sma_long", 50)),
    "rsi_period": int(a_cfg.get("rsi_period", 14)),
    "macd_fast": int(a_cfg.get("macd_fast", 12)),
    "macd_slow": int(a_cfg.get("macd_slow", 26)),
    "macd_signal": int(a_cfg.get("macd_signal", 9)),
    "atr_period": int(a_cfg.get("atr_period", 14)),
    "volume_window": int(a_cfg.get("volume_window", 20)),
}

if watch:
    options = [f"{w['symbol']} ({w['exchange']})" for w in watch]
    sel = st.selectbox("Instrument", options)
    sel_symbol = sel.split(" ")[0]
    sel_exchange = sel.split("(")[1].rstrip(")")
else:
    sel_symbol, sel_exchange = "", "NSE"

c1, c2 = st.columns([1, 3])
with c1:
    fetch_clicked = st.button("Fetch history", disabled=not bool(watch))
with c2:
    st.caption(f"Provider={provider_name} · Frequency={frequency} · Lookback≈{lookback}d · TTL={ttl} min")

if fetch_clicked and sel_symbol:
    try:
        prov = get_provider(provider_name, data_cfg)
    except ValueError as e:
        st.error(str(e))
        prov = None
    if prov is not None:
        with st.spinner(f"Fetching {sel_symbol} via {provider_name} ..."):
            try:
                summary = fetch_and_store(
                    sel_symbol, sel_exchange, frequency, prov, db_path, lookback
                )
            except Exception as e:
                st.error(f"Fetch failed safely (no data fabricated): {e}")
                logger.warning(f"Fetch exception {sel_symbol}: {e}")
                summary = None
        if summary is not None:
            st.write(f"Fetched {summary['fetched']} valid bar(s), saved {summary['saved']} new.")
            for wmsg in summary["warnings"]:
                st.warning(wmsg)
            for emsg in summary["errors"]:
                st.error(emsg)
            if not summary["warnings"] and not summary["errors"]:
                st.success("No warnings or errors.")

# Latest observation + charts for selected symbol
if sel_symbol:
    source = provider_name
    bars = storage.get_bars(sel_symbol, sel_exchange, source, frequency, limit=365, db_path=db_path)
    latest = storage.get_latest_bar(sel_symbol, sel_exchange, source, frequency, db_path=db_path)
    if latest:
        try:
            ts = datetime.fromisoformat(latest["timestamp"])
        except Exception:
            ts = None
        fresh_txt = freshness_label(ts, ttl) if ts else "unknown timestamp"
        stale = is_stale(ts, ttl) if ts else True
        m1, m2, m3, m4 = st.columns(4)
        m1.metric("Latest close", f"{latest['close']:.2f}")
        m2.metric("Observation", str(latest["timestamp"]))
        m3.metric("Source / freq", f"{latest['source']} / {latest['frequency']}")
        m4.metric("Freshness", fresh_txt)
        if stale:
            st.warning(
                "Data is STALE relative to TTL — treat as research history, "
                "not a live quote. NO-TRADE remains the safe default."
            )
        if bars:
            xs = [b["timestamp"] for b in bars]
            closes = [b["close"] for b in bars]
            vols = [b["volume"] for b in bars]
            fig_p = go.Figure()
            fig_p.add_trace(go.Scatter(x=xs, y=closes, mode="lines", name="Close"))
            fig_p.update_layout(title=f"{sel_symbol} — Close ({source}, {frequency})",
                                xaxis_title="Date", yaxis_title="Price (INR)",
                                height=320, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_p, use_container_width=True)
            fig_v = go.Figure()
            fig_v.add_trace(go.Bar(x=xs, y=vols, name="Volume"))
            fig_v.update_layout(title="Volume", xaxis_title="Date",
                                height=220, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_v, use_container_width=True)
            with st.expander(f"History table ({len(bars)} rows)"):
                st.dataframe(bars, use_container_width=True)
        # Validation note: rows in DB already passed PriceBar checks at ingest.
        st.caption("Validation: OHLC relationships, positive prices, non-negative volume "
                   "enforced at ingest; malformed rows skipped with warnings, never filled.")
    else:
        st.info(f"No stored bars for {sel_symbol} yet — click Fetch history.")

st.divider()

# ---- Phase 3: Technical analysis (descriptive only, still NO-TRADE) ----
st.subheader("Technical Analysis — descriptive, not a trading signal")
st.caption(
    f"SMA{A_PARAMS['sma_short']}/SMA{A_PARAMS['sma_long']} · RSI{A_PARAMS['rsi_period']} · "
    f"MACD{A_PARAMS['macd_fast']},{A_PARAMS['macd_slow']},{A_PARAMS['macd_signal']} · "
    f"ATR{A_PARAMS['atr_period']} · Volume vs prior {A_PARAMS['volume_window']}-bar average. "
    "Values appear only after enough valid bars; nothing is fabricated."
)
if sel_symbol:
    try:
        rep = analyze_symbol(
            sel_symbol, sel_exchange, source, frequency, db_path, ttl, **A_PARAMS
        )
    except Exception as e:
        st.error(f"Analysis failed safely: {e}")
        logger.warning(f"Analysis exception {sel_symbol}: {e}")
        rep = None
    if rep is not None:
        st.write(f"**Trend:** {rep.trend}")
        st.write(f"**Momentum:** {rep.momentum}")
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Close", format_value(rep.latest_close))
        k1.caption(f"SMA{A_PARAMS['sma_short']}: {format_value(rep.sma_short, need='warming up')}")
        k2.metric(f"SMA{A_PARAMS['sma_long']}", format_value(rep.sma_long, need="warming up"))
        k2.caption(f"RSI{A_PARAMS['rsi_period']}: {format_value(rep.rsi, digits=1, need='warming up')}")
        k3.metric("MACD", format_value(rep.macd, digits=3, need="warming up"))
        k3.caption(f"Signal: {format_value(rep.macd_signal, digits=3, need='warming up')}")
        k4.metric("ATR", format_value(rep.atr, need="warming up"))
        vr = f"{rep.volume_ratio:.2f}x" if rep.volume_ratio is not None else "n/a (warming up)"
        k4.caption(f"Volume vs avg: {vr}")
        st.caption(f"Data: {rep.data_source} · {rep.data_freshness} · "
                   f"{rep.bar_count} bar(s) · {rep.disclaimer}")
        for wmsg in rep.warnings:
            st.warning(wmsg)
        series = analysis_series(
            storage.get_bars(sel_symbol, sel_exchange, source, frequency,
                             limit=400, db_path=db_path), **A_PARAMS
        )
        if series:
            xs = list(series["timestamps"].astype(str))
            fig_p = go.Figure()
            fig_p.add_trace(go.Scatter(x=xs, y=list(series["close"]), mode="lines", name="Close"))
            fig_p.add_trace(go.Scatter(x=xs, y=list(series["sma_short"]), mode="lines",
                                       name=f"SMA{A_PARAMS['sma_short']}"))
            fig_p.add_trace(go.Scatter(x=xs, y=list(series["sma_long"]), mode="lines",
                                       name=f"SMA{A_PARAMS['sma_long']}"))
            fig_p.update_layout(title=f"{sel_symbol} — Price + moving averages",
                                xaxis_title="Date", yaxis_title="Price (INR)",
                                height=340, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_p, use_container_width=True)
            fig_r = go.Figure()
            fig_r.add_trace(go.Scatter(x=xs, y=list(series["rsi"]), mode="lines", name="RSI"))
            fig_r.add_hline(y=70, line_dash="dash", annotation_text="70")
            fig_r.add_hline(y=30, line_dash="dash", annotation_text="30")
            fig_r.update_layout(title=f"RSI{A_PARAMS['rsi_period']}", yaxis_range=[0, 100],
                                xaxis_title="Date", height=240,
                                margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_r, use_container_width=True)
            fig_m = go.Figure()
            fig_m.add_trace(go.Scatter(x=xs, y=list(series["macd"]), mode="lines", name="MACD"))
            fig_m.add_trace(go.Scatter(x=xs, y=list(series["macd_signal"]), mode="lines", name="Signal"))
            fig_m.add_trace(go.Bar(x=xs, y=list(series["macd_hist"]), name="Histogram"))
            fig_m.update_layout(title="MACD", xaxis_title="Date",
                                height=260, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_m, use_container_width=True)
            fig_v = go.Figure()
            fig_v.add_trace(go.Bar(x=xs, y=list(series["volume"]), name="Volume"))
            fig_v.add_trace(go.Scatter(x=xs, y=list(series["vol_avg"]), mode="lines",
                                       name=f"Prior {A_PARAMS['volume_window']}-bar avg"))
            fig_v.update_layout(title="Volume vs historical average", xaxis_title="Date",
                                height=240, margin=dict(l=10, r=10, t=40, b=10))
            st.plotly_chart(fig_v, use_container_width=True)
else:
    st.info("Add a watchlist symbol to run technical analysis.")

st.divider()

# Signals (Phase 4: explainable baseline engine; research only, NOT backtested)
st.subheader("Trading Signals — experimental baseline (not backtested)")
st.error(
    "Experimental strategy: these BUY/SELL/HOLD/NO-TRADE outputs are preliminary "
    "research hypotheses. Historical backtesting has NOT been done (Phase 5 pending). "
    "They are not profit forecasts. You execute any trade manually in Groww."
)
with st.expander("My position for the selected instrument (optional)"):
    st.caption("Supplied by you, stored only for this evaluation — never fabricated. "
               "Without it, only BUY-candidate vs NO-TRADE is evaluated; SELL/HOLD need a position.")
    with st.form("position_form"):
        p1, p2, p3 = st.columns(3)
        in_price = p1.number_input("Entry price (INR)", min_value=0.0, value=0.0, step=1.0)
        in_qty = p2.number_input("Quantity", min_value=0.0, value=0.0, step=1.0)
        in_date = p3.date_input("Entry date")
        use_position = st.form_submit_button("Use this position")
user_position = None
if use_position:
    if in_price > 0 and in_qty > 0:
        try:
            from datetime import datetime as _dt
            user_position = Position(
                symbol=sel_symbol, exchange=sel_exchange,
                entry_price=float(in_price), quantity=float(in_qty),
                entry_timestamp=_dt(in_date.year, in_date.month, in_date.day),
            )
            st.success(f"Evaluating as holding {in_qty:g} @ Rs.{in_price:,.2f} since {in_date}.")
        except Exception as e:
            st.error(f"Ignoring invalid position: {e}")
    else:
        st.warning("Enter a positive price and quantity to use a position; otherwise none is used.")
if sel_symbol:
    try:
        sig = evaluate_symbol_with_config(
            cfg, sel_symbol, sel_exchange, db_path,
            position=user_position, portfolio=None,
        )
    except Exception as e:
        st.error(f"Signal evaluation failed safely: {e}")
        logger.warning(f"Signal exception {sel_symbol}: {e}")
        sig = None
    if sig is not None:
        s1, s2, s3 = st.columns(3)
        s1.metric("Signal", sig.signal)
        s2.metric("Strategy", f"{sig.strategy_name} v{sig.strategy_version}")
        s3.metric("Rule completion", sig.rule_count)
        st.write(f"**Evaluated:** {sig.evaluated_at.isoformat()}")
        st.write(f"**Market data:** {sig.market_data_timestamp} · {sig.data_freshness}")
        st.write(f"**Reason:** {sig.reason}")
        with st.expander("Indicator snapshot"):
            st.table([{"indicator": k, "value": v}
                      for k, v in sig.indicators.items()])
        cpass, cfail = st.columns(2)
        with cpass:
            st.write("**Conditions passed**")
            if sig.conditions_passed:
                st.table([{"rule": c.name, "detail": c.detail}
                          for c in sig.conditions_passed])
            else:
                st.info("None.")
        with cfail:
            st.write("**Conditions failed**")
            if sig.conditions_failed:
                st.table([{"rule": c.name, "detail": c.detail}
                          for c in sig.conditions_failed])
            else:
                st.info("None.")
        st.write("**Risk checks**")
        st.table([{"check": r.name,
                   "status": "PASSED" if (r.evaluated and r.passed)
                   else "FAILED" if r.evaluated else "NOT EVALUATED",
                   "detail": r.detail} for r in sig.risk_checks])
        if sig.illustrative_qty:
            st.caption(f"Illustrative size ~{sig.illustrative_qty} shares — estimate only, "
                       "never submitted to a broker (no portfolio capital configured; "
                       "size shown only when computable).")
        with st.expander("Full explanation"):
            st.text(sig.explanation)
        for wmsg in sig.warnings:
            st.warning(wmsg)
        st.write(f"**Execution status:** {sig.execution_status}")
        if st.button(f"Record signal for {sel_symbol}", key=f"sig-{sel_symbol}-{sel_exchange}"):
            row_id, inserted = storage.save_signal_deduped(sig.to_signal_payload(), db_path)
            st.success(f"{'Recorded' if inserted else 'Already recorded'} (id={row_id}).")
else:
    st.info("Add a watchlist symbol to evaluate signals.")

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
        "data": data_cfg,
        "strategy": cfg.get("strategy", {}),
        "db": str(db_path),
    })

st.caption("Limitations: delayed unofficial data, no live quotes, no profitability claim. See README + spec §14.")
