"""
data_feed.py — Fetches OHLCV candle data from MetaTrader 5
Used by main.py scan loop and the backtester.
"""

import logging
import pandas as pd
from datetime import datetime, timezone
import MetaTrader5 as mt5

import bot.config as cfg

log = logging.getLogger("data_feed")

# Map config string → MT5 timeframe constant
TIMEFRAME_MAP = {
    "M1":  mt5.TIMEFRAME_M1,
    "M5":  mt5.TIMEFRAME_M5,
    "M15": mt5.TIMEFRAME_M15,
    "M30": mt5.TIMEFRAME_M30,
    "H1":  mt5.TIMEFRAME_H1,
    "H4":  mt5.TIMEFRAME_H4,
    "D1":  mt5.TIMEFRAME_D1,
}


class DataFeed:
    """Pulls OHLCV data from MT5 and returns clean DataFrames."""

    def get_candles(self, symbol: str, timeframe_str: str, count: int) -> pd.DataFrame | None:
        """
        Fetch the last `count` candles for `symbol` at `timeframe_str`.
        Returns a DataFrame with columns: time, open, high, low, close, volume
        Returns None on failure.
        """
        tf = TIMEFRAME_MAP.get(timeframe_str)
        if tf is None:
            log.error(f"Unknown timeframe: {timeframe_str}")
            return None

        # Resolve broker-specific symbol name
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)

        # Make sure the symbol is visible in Market Watch
        if not mt5.symbol_select(broker_symbol, True):
            log.error(f"Cannot select symbol {broker_symbol} in MT5")
            return None

        # Fetch rates
        rates = mt5.copy_rates_from_pos(broker_symbol, tf, 0, count)
        if rates is None or len(rates) == 0:
            log.error(f"No data returned for {broker_symbol} — {mt5.last_error()}")
            return None

        df = pd.DataFrame(rates)
        df["time"] = pd.to_datetime(df["time"], unit="s", utc=True)
        df.rename(columns={"tick_volume": "volume"}, inplace=True)
        df = df[["time", "open", "high", "low", "close", "volume"]].copy()
        df.set_index("time", inplace=True)
        df.sort_index(inplace=True)

        log.debug(f"Fetched {len(df)} candles for {broker_symbol} {timeframe_str}")
        return df

    def get_current_price(self, symbol: str) -> dict | None:
        """
        Get the current bid/ask price for a symbol.
        Returns dict with 'bid', 'ask', 'spread' or None on failure.
        """
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)
        tick = mt5.symbol_info_tick(broker_symbol)
        if tick is None:
            log.error(f"Cannot get tick for {broker_symbol}")
            return None
        return {
            "bid":    tick.bid,
            "ask":    tick.ask,
            "spread": round((tick.ask - tick.bid) / mt5.symbol_info(broker_symbol).point, 1),
            "time":   datetime.fromtimestamp(tick.time, tz=timezone.utc),
        }

    def get_account_info(self) -> dict | None:
        """Return current account balance, equity, margin."""
        info = mt5.account_info()
        if info is None:
            return None
        return {
            "balance":      info.balance,
            "equity":       info.equity,
            "margin":       info.margin,
            "free_margin":  info.margin_free,
            "profit":       info.profit,
            "currency":     info.currency,
            "leverage":     info.leverage,
        }

    def get_open_positions(self) -> list[dict]:
        """Return all currently open positions."""
        positions = mt5.positions_get()
        if positions is None:
            return []
        result = []
        for p in positions:
            result.append({
                "ticket":    p.ticket,
                "symbol":    p.symbol,
                "type":      "BUY" if p.type == 0 else "SELL",
                "volume":    p.volume,
                "open_price": p.price_open,
                "sl":        p.sl,
                "tp":        p.tp,
                "profit":    p.profit,
                "comment":   p.comment,
                "open_time": datetime.fromtimestamp(p.time, tz=timezone.utc),
            })
        return result

    def get_symbol_info(self, symbol: str) -> dict | None:
        """Get symbol specifications (pip value, min lot, digits etc.)"""
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)
        info = mt5.symbol_info(broker_symbol)
        if info is None:
            return None
        return {
            "digits":       info.digits,
            "point":        info.point,
            "trade_contract_size": info.trade_contract_size,
            "volume_min":   info.volume_min,
            "volume_max":   info.volume_max,
            "volume_step":  info.volume_step,
            "trade_tick_value": info.trade_tick_value,
            "trade_tick_size":  info.trade_tick_size,
        }
