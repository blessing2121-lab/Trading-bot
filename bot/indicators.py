"""
indicators.py — Calculates all technical indicators on a candle DataFrame.
Uses pandas-ta (no C compiler needed — pure Python).
Returns the same DataFrame with new indicator columns added.
"""

import logging
import pandas as pd
import pandas_ta as ta
import numpy as np

import bot.config as cfg

log = logging.getLogger("indicators")


class Indicators:
    """Add all indicator columns to a candle DataFrame."""

    def calculate_all(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Run all indicators on the DataFrame.
        Expects columns: open, high, low, close, volume
        Returns DataFrame with added indicator columns.
        """
        df = df.copy()

        try:
            df = self._ema(df)
            df = self._rsi(df)
            df = self._macd(df)
            df = self._bollinger(df)
            df = self._atr(df)
            df = self._stoch_rsi(df)
            df = self._vwap(df)
            df = self._support_resistance(df)
        except Exception as e:
            log.error(f"Indicator calculation error: {e}", exc_info=True)

        return df

    def _ema(self, df: pd.DataFrame) -> pd.DataFrame:
        """EMA crossovers — fast/slow for signal, trend for filter."""
        df[f"ema_{cfg.EMA_FAST}"]        = ta.ema(df["close"], length=cfg.EMA_FAST)
        df[f"ema_{cfg.EMA_SLOW}"]        = ta.ema(df["close"], length=cfg.EMA_SLOW)
        df[f"ema_{cfg.EMA_TREND_FAST}"]  = ta.ema(df["close"], length=cfg.EMA_TREND_FAST)
        df[f"ema_{cfg.EMA_TREND_SLOW}"]  = ta.ema(df["close"], length=cfg.EMA_TREND_SLOW)
        return df

    def _rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        """RSI with divergence detection."""
        df["rsi"] = ta.rsi(df["close"], length=cfg.RSI_PERIOD)

        # Bullish divergence: price lower low, RSI higher low
        df["rsi_bull_div"] = (
            (df["close"] < df["close"].shift(5)) &
            (df["rsi"]   > df["rsi"].shift(5))   &
            (df["rsi"]   < cfg.RSI_OVERSOLD + 10)
        )
        # Bearish divergence: price higher high, RSI lower high
        df["rsi_bear_div"] = (
            (df["close"] > df["close"].shift(5)) &
            (df["rsi"]   < df["rsi"].shift(5))   &
            (df["rsi"]   > cfg.RSI_OVERBOUGHT - 10)
        )
        return df

    def _macd(self, df: pd.DataFrame) -> pd.DataFrame:
        """MACD with signal line and histogram."""
        macd = ta.macd(
            df["close"],
            fast=cfg.MACD_FAST,
            slow=cfg.MACD_SLOW,
            signal=cfg.MACD_SIGNAL,
        )
        df["macd"]        = macd[f"MACD_{cfg.MACD_FAST}_{cfg.MACD_SLOW}_{cfg.MACD_SIGNAL}"]
        df["macd_signal"] = macd[f"MACDs_{cfg.MACD_FAST}_{cfg.MACD_SLOW}_{cfg.MACD_SIGNAL}"]
        df["macd_hist"]   = macd[f"MACDh_{cfg.MACD_FAST}_{cfg.MACD_SLOW}_{cfg.MACD_SIGNAL}"]
        return df

    def _bollinger(self, df: pd.DataFrame) -> pd.DataFrame:
        """Bollinger Bands — squeeze breakout detection."""
        bb = ta.bbands(df["close"], length=cfg.BB_PERIOD, std=cfg.BB_STD)
        df["bb_upper"] = bb[f"BBU_{cfg.BB_PERIOD}_{cfg.BB_STD}"]
        df["bb_mid"]   = bb[f"BBM_{cfg.BB_PERIOD}_{cfg.BB_STD}"]
        df["bb_lower"] = bb[f"BBL_{cfg.BB_PERIOD}_{cfg.BB_STD}"]
        df["bb_width"] = (df["bb_upper"] - df["bb_lower"]) / df["bb_mid"]

        # Squeeze: band width below its 20-period rolling min
        df["bb_squeeze"] = df["bb_width"] < df["bb_width"].rolling(20).min() * 1.05
        return df

    def _atr(self, df: pd.DataFrame) -> pd.DataFrame:
        """ATR — used for stop loss sizing."""
        df["atr"] = ta.atr(df["high"], df["low"], df["close"], length=cfg.ATR_PERIOD)
        return df

    def _stoch_rsi(self, df: pd.DataFrame) -> pd.DataFrame:
        """Stochastic RSI — high-probability reversal zones."""
        stoch = ta.stochrsi(
            df["close"],
            length=cfg.RSI_PERIOD,
            rsi_length=cfg.RSI_PERIOD,
            k=cfg.STOCH_K,
            d=cfg.STOCH_D,
        )
        # pandas-ta column naming can vary — grab first two columns
        cols = stoch.columns.tolist()
        if len(cols) >= 2:
            df["stoch_k"] = stoch[cols[0]]
            df["stoch_d"] = stoch[cols[1]]
        return df

    def _vwap(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Rolling VWAP (MT5 doesn't have daily session resets via API).
        Standard VWAP = sum(typical_price * volume) / sum(volume) over window.
        """
        typical = (df["high"] + df["low"] + df["close"]) / 3
        window  = cfg.VWAP_PERIOD

        cum_vol  = df["volume"].rolling(window).sum()
        cum_tp_v = (typical * df["volume"]).rolling(window).sum()
        df["vwap"] = cum_tp_v / cum_vol
        return df

    def _support_resistance(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Simple pivot-based support/resistance levels.
        Classic pivot point formula based on previous candle.
        """
        prev_high  = df["high"].shift(1)
        prev_low   = df["low"].shift(1)
        prev_close = df["close"].shift(1)

        df["pivot"] = (prev_high + prev_low + prev_close) / 3
        df["r1"]    = 2 * df["pivot"] - prev_low
        df["s1"]    = 2 * df["pivot"] - prev_high
        df["r2"]    = df["pivot"] + (prev_high - prev_low)
        df["s2"]    = df["pivot"] - (prev_high - prev_low)
        return df

    def get_latest(self, df: pd.DataFrame) -> dict:
        """
        Extract the most recent indicator values as a clean dict.
        Useful for signal scoring and dashboard display.
        """
        row = df.iloc[-1]
        return {
            "close":         row["close"],
            "ema_fast":      row.get(f"ema_{cfg.EMA_FAST}"),
            "ema_slow":      row.get(f"ema_{cfg.EMA_SLOW}"),
            "ema_trend_fast":row.get(f"ema_{cfg.EMA_TREND_FAST}"),
            "ema_trend_slow":row.get(f"ema_{cfg.EMA_TREND_SLOW}"),
            "rsi":           row.get("rsi"),
            "rsi_bull_div":  row.get("rsi_bull_div", False),
            "rsi_bear_div":  row.get("rsi_bear_div", False),
            "macd":          row.get("macd"),
            "macd_signal":   row.get("macd_signal"),
            "macd_hist":     row.get("macd_hist"),
            "bb_upper":      row.get("bb_upper"),
            "bb_lower":      row.get("bb_lower"),
            "bb_squeeze":    row.get("bb_squeeze", False),
            "atr":           row.get("atr"),
            "stoch_k":       row.get("stoch_k"),
            "stoch_d":       row.get("stoch_d"),
            "vwap":          row.get("vwap"),
            "pivot":         row.get("pivot"),
            "r1":            row.get("r1"),
            "s1":            row.get("s1"),
        }
