"""
dashboard.py — Real-time Streamlit dashboard for the trading bot.

Run with:
    streamlit run bot/dashboard.py

Opens in browser at http://localhost:8501
Auto-refreshes every 30 seconds.
"""

import streamlit as st
import pandas as pd
import plotly.graph_objects as go
import plotly.express as px
from datetime import datetime, timezone
import time

# Page config — must be first Streamlit call
st.set_page_config(
    page_title="ScalpBot Dashboard",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ── Try to connect to MT5 ────────────────────────────────────
try:
    import MetaTrader5 as mt5
    import bot.config as cfg
    from bot.data_feed  import DataFeed
    from bot.indicators import Indicators
    from bot.signals    import SignalEngine

    cfg.validate()

    connected = mt5.initialize(
        path=cfg.MT5_PATH,
        login=cfg.MT5_LOGIN,
        password=cfg.MT5_PASSWORD,
        server=cfg.MT5_SERVER,
    )
    feed = DataFeed() if connected else None
    ind  = Indicators()
    sig  = SignalEngine()

except Exception as e:
    connected = False
    feed = None
    st.error(f"MT5 connection failed: {e}")

# ── Styling ──────────────────────────────────────────────────
st.markdown("""
<style>
    .metric-card {
        background: #1e1e2e;
        border: 1px solid #2a2a3e;
        border-radius: 8px;
        padding: 16px;
        text-align: center;
    }
    .green { color: #00ff88; }
    .red   { color: #ff4444; }
</style>
""", unsafe_allow_html=True)

# ── Header ───────────────────────────────────────────────────
col_title, col_status = st.columns([3, 1])
with col_title:
    st.title("📈 ScalpBot — MT5 Forex Dashboard")
    st.caption(f"EURUSD + XAUUSD | 15-min scalping | "
               f"Updated: {datetime.now(timezone.utc).strftime('%H:%M:%S')} UTC")
with col_status:
    st.metric(
        "Connection",
        "🟢 LIVE" if connected else "🔴 OFFLINE",
        delta=cfg.TRADING_MODE.upper() if connected else None,
    )

st.divider()

# ── Account metrics ──────────────────────────────────────────
if connected and feed:
    account = feed.get_account_info()
    if account:
        c1, c2, c3, c4, c5 = st.columns(5)
        c1.metric("Balance",     f"${account['balance']:,.2f}")
        c2.metric("Equity",      f"${account['equity']:,.2f}")
        c3.metric("Free Margin", f"${account['free_margin']:,.2f}")
        c4.metric("Open P&L",    f"${account['profit']:+,.2f}",
                  delta=f"{account['profit']:+.2f}")
        c5.metric("Leverage",    f"1:{account['leverage']}")
else:
    st.warning("Not connected to MT5 — showing sample data")
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Balance",     "$1,000.00")
    c2.metric("Equity",      "$1,000.00")
    c3.metric("Free Margin", "$1,000.00")
    c4.metric("Open P&L",    "$0.00")
    c5.metric("Leverage",    "1:100")

st.divider()

# ── Open positions table ──────────────────────────────────────
st.subheader("Open Positions")
if connected and feed:
    positions = feed.get_open_positions()
    if positions:
        df_pos = pd.DataFrame(positions)
        df_pos["P&L"] = df_pos["profit"].apply(
            lambda x: f"🟢 ${x:+.2f}" if x >= 0 else f"🔴 ${x:+.2f}"
        )
        st.dataframe(
            df_pos[["symbol","type","volume","open_price","sl","tp","profit","comment"]],
            use_container_width=True,
        )
    else:
        st.info("No open positions")
else:
    st.info("Connect to MT5 to see positions")

st.divider()

# ── Signal scanner ────────────────────────────────────────────
st.subheader("Live Signal Scanner")

if connected and feed:
    cols = st.columns(len(cfg.SYMBOLS))

    for i, symbol in enumerate(cfg.SYMBOLS):
        with cols[i]:
            st.markdown(f"**{symbol}**")
            try:
                df_m15 = feed.get_candles(symbol, "M15", 300)
                df_h1  = feed.get_candles(symbol, "H1",  100)

                if df_m15 is not None and df_h1 is not None:
                    df_m15 = ind.calculate_all(df_m15)
                    df_h1  = ind.calculate_all(df_h1)

                    direction, score = sig.score(df_m15, df_h1)
                    votes = sig.get_vote_breakdown(df_m15, df_h1)

                    # Signal badge
                    if direction == 1:
                        st.success(f"🟢 BUY  ({score}/8)")
                    elif direction == -1:
                        st.error(f"🔴 SELL ({score}/8)")
                    else:
                        st.info(f"⚪ WAIT ({score}/8)")

                    # Indicator votes
                    for name, vote in votes.items():
                        icon = "✅" if vote == 1 else ("❌" if vote == -1 else "➖")
                        st.caption(f"{icon} {name}")

                    # Current price
                    tick = feed.get_current_price(symbol)
                    if tick:
                        st.metric("Price", f"{tick['ask']:.5f}",
                                  delta=f"Spread: {tick['spread']:.1f} pts")
            except Exception as e:
                st.error(f"Error: {e}")
else:
    for symbol in cfg.SYMBOLS:
        st.info(f"{symbol}: Connect MT5 to scan")

st.divider()

# ── Price chart ───────────────────────────────────────────────
st.subheader("Price Chart")

chart_symbol = st.selectbox("Symbol", cfg.SYMBOLS, key="chart_symbol")
chart_tf     = st.selectbox("Timeframe", ["M15", "H1"], key="chart_tf")

if connected and feed:
    df_chart = feed.get_candles(chart_symbol, chart_tf, 100)
    if df_chart is not None:
        df_chart = ind.calculate_all(df_chart)

        fig = go.Figure()

        # Candlestick
        fig.add_trace(go.Candlestick(
            x=df_chart.index,
            open=df_chart["open"],
            high=df_chart["high"],
            low=df_chart["low"],
            close=df_chart["close"],
            name="Price",
        ))

        # EMA lines
        fig.add_trace(go.Scatter(
            x=df_chart.index, y=df_chart[f"ema_{cfg.EMA_FAST}"],
            name=f"EMA {cfg.EMA_FAST}", line=dict(color="orange", width=1)
        ))
        fig.add_trace(go.Scatter(
            x=df_chart.index, y=df_chart[f"ema_{cfg.EMA_SLOW}"],
            name=f"EMA {cfg.EMA_SLOW}", line=dict(color="blue", width=1)
        ))

        # Bollinger Bands
        fig.add_trace(go.Scatter(
            x=df_chart.index, y=df_chart["bb_upper"],
            name="BB Upper", line=dict(color="gray", width=1, dash="dot")
        ))
        fig.add_trace(go.Scatter(
            x=df_chart.index, y=df_chart["bb_lower"],
            name="BB Lower", line=dict(color="gray", width=1, dash="dot"),
            fill="tonexty", fillcolor="rgba(128,128,128,0.05)"
        ))

        fig.update_layout(
            template="plotly_dark",
            height=500,
            xaxis_rangeslider_visible=False,
            legend=dict(orientation="h", y=1.05),
        )
        st.plotly_chart(fig, use_container_width=True)
else:
    st.info("Connect MT5 to see live charts")

st.divider()

# ── Auto-refresh ──────────────────────────────────────────────
st.caption(f"Auto-refreshing every {cfg.DASHBOARD_REFRESH_SECONDS} seconds")
time.sleep(cfg.DASHBOARD_REFRESH_SECONDS)
st.rerun()
