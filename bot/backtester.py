"""
backtester.py — Validate the strategy on historical data before going live.
Run this BEFORE enabling live trading.

Usage:
    python -c "from bot.backtester import run_backtest; run_backtest()"

Minimum passing criteria:
    Win rate  >= 55%
    Sharpe    >= 1.2
    Max DD    <= 20%
"""

import logging
import pandas as pd
import numpy as np
from datetime import datetime

import MetaTrader5 as mt5

import bot.config as cfg
from bot.data_feed  import DataFeed
from bot.indicators import Indicators
from bot.signals    import SignalEngine

log = logging.getLogger("backtester")


def run_backtest(
    symbol: str = "EURUSD",
    candles: int = 5000,
    initial_balance: float = 1000.0,
):
    """
    Run a backtest on historical MT5 data.
    Prints a full performance report.
    """
    print(f"\n{'='*55}")
    print(f"  BACKTEST: {symbol} | M15 | {candles} candles")
    print(f"  Starting balance: ${initial_balance:,.2f}")
    print(f"{'='*55}\n")

    # ── Fetch data ────────────────────────────────────────────
    feed = DataFeed()
    ind  = Indicators()
    sig  = SignalEngine()

    df = feed.get_candles(symbol, "M15", candles)
    if df is None or len(df) < 300:
        print("ERROR: Not enough historical data from MT5")
        return

    df_h1 = feed.get_candles(symbol, "H1", candles // 4)
    if df_h1 is None:
        print("ERROR: Cannot fetch H1 data")
        return

    # Calculate indicators on full dataset
    df    = ind.calculate_all(df)
    df_h1 = ind.calculate_all(df_h1)

    # ── Simulate trades ───────────────────────────────────────
    balance   = initial_balance
    equity    = initial_balance
    trades    = []
    open_trade = None

    # Walk forward candle by candle (skip first 200 for indicator warmup)
    for i in range(200, len(df) - 1):
        slice_m15 = df.iloc[:i+1]
        slice_h1  = df_h1[df_h1.index <= df.index[i]].tail(200)

        if len(slice_h1) < 50:
            continue

        current_price = df["close"].iloc[i]
        current_time  = df.index[i]

        # ── Manage open trade ─────────────────────────────────
        if open_trade:
            sl = open_trade["sl"]
            tp = open_trade["tp"]
            direction = open_trade["direction"]

            # Check SL/TP hit on this candle
            high = df["high"].iloc[i]
            low  = df["low"].iloc[i]

            closed = False
            if direction == 1:   # BUY
                if low <= sl:
                    pnl = sl - open_trade["entry"]
                    closed = True
                elif high >= tp:
                    pnl = tp - open_trade["entry"]
                    closed = True
            else:                # SELL
                if high >= sl:
                    pnl = open_trade["entry"] - sl
                    closed = True
                elif low <= tp:
                    pnl = open_trade["entry"] - tp
                    closed = True

            if closed:
                # Convert pnl (in price units) to USD approximately
                pnl_usd = pnl * open_trade["lots"] * 100000 * 0.00001 * 10
                balance += pnl_usd
                open_trade["exit_price"] = sl if (
                    (direction == 1 and low <= sl) or
                    (direction == -1 and high >= sl)
                ) else tp
                open_trade["pnl_usd"] = pnl_usd
                open_trade["exit_time"] = current_time
                open_trade["result"] = "WIN" if pnl_usd > 0 else "LOSS"
                trades.append(open_trade)
                open_trade = None

        # ── Look for new signal ───────────────────────────────
        if open_trade is None:
            direction, score = sig.score(slice_m15, slice_h1)

            if direction != 0:
                atr   = slice_m15["atr"].iloc[-1]
                if pd.isna(atr) or atr == 0:
                    continue

                sl_dist = atr * cfg.SL_ATR_MULTIPLIER
                tp_dist = sl_dist * cfg.TP_RR_RATIO
                lots    = round(
                    (balance * cfg.RISK_PER_TRADE) /
                    (sl_dist * 100000 * 0.00001 * 10),
                    2
                )
                lots = max(cfg.LOT_MIN, min(cfg.LOT_MAX, lots))

                if direction == 1:
                    sl = current_price - sl_dist
                    tp = current_price + tp_dist
                else:
                    sl = current_price + sl_dist
                    tp = current_price - tp_dist

                open_trade = {
                    "symbol":     symbol,
                    "direction":  direction,
                    "entry":      current_price,
                    "entry_time": current_time,
                    "sl":         sl,
                    "tp":         tp,
                    "lots":       lots,
                    "score":      score,
                }

    # ── Performance Report ────────────────────────────────────
    if not trades:
        print("No trades generated — check indicator settings or add more data")
        return

    df_trades = pd.DataFrame(trades)
    wins      = df_trades[df_trades["pnl_usd"] > 0]
    losses    = df_trades[df_trades["pnl_usd"] <= 0]

    win_rate    = len(wins) / len(df_trades) * 100
    total_pnl   = df_trades["pnl_usd"].sum()
    avg_win     = wins["pnl_usd"].mean() if len(wins) > 0 else 0
    avg_loss    = losses["pnl_usd"].mean() if len(losses) > 0 else 0
    profit_factor = (
        wins["pnl_usd"].sum() / abs(losses["pnl_usd"].sum())
        if len(losses) > 0 and losses["pnl_usd"].sum() != 0 else float("inf")
    )

    # Equity curve
    equity_curve = initial_balance + df_trades["pnl_usd"].cumsum()
    running_max  = equity_curve.cummax()
    drawdown     = (equity_curve - running_max) / running_max * 100
    max_dd       = drawdown.min()

    # Sharpe ratio (annualised, assuming ~252 trading days, ~96 candles/day on M15)
    returns = df_trades["pnl_usd"] / initial_balance
    sharpe  = (returns.mean() / returns.std() * np.sqrt(252)) if returns.std() > 0 else 0

    final_balance = initial_balance + total_pnl
    cagr = ((final_balance / initial_balance) ** (252 / len(df_trades)) - 1) * 100

    # Print report
    print(f"  Total trades:    {len(df_trades)}")
    print(f"  Wins / Losses:   {len(wins)} / {len(losses)}")
    print(f"  Win rate:        {win_rate:.1f}%")
    print(f"  Profit factor:   {profit_factor:.2f}")
    print(f"  Avg win:         ${avg_win:.2f}")
    print(f"  Avg loss:        ${avg_loss:.2f}")
    print(f"  Total P&L:       ${total_pnl:+,.2f}")
    print(f"  Final balance:   ${final_balance:,.2f}")
    print(f"  Max drawdown:    {max_dd:.1f}%")
    print(f"  Sharpe ratio:    {sharpe:.2f}")
    print(f"\n{'─'*55}")

    # Pass/fail check
    passed = win_rate >= 55 and sharpe >= 1.2 and abs(max_dd) <= 20
    if passed:
        print("  RESULT: ✅ STRATEGY PASSES — safe to enable paper trading")
    else:
        print("  RESULT: ❌ STRATEGY FAILS — do NOT go live yet")
        if win_rate < 55:
            print(f"    ✗ Win rate {win_rate:.1f}% < 55% minimum")
        if sharpe < 1.2:
            print(f"    ✗ Sharpe {sharpe:.2f} < 1.2 minimum")
        if abs(max_dd) > 20:
            print(f"    ✗ Max drawdown {max_dd:.1f}% exceeds 20% limit")

    print(f"{'='*55}\n")
    return df_trades
