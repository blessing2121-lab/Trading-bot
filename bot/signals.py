"""
signals.py — The 8-indicator voting engine.

Each indicator votes: +1 (bullish), -1 (bearish), 0 (neutral).
A trade fires only when total score >= MIN_SIGNAL_SCORE (default: 5).
Also applies an H1 trend filter — no counter-trend scalps.
"""

import logging
import pandas as pd
import numpy as np

import bot.config as cfg
from bot.indicators import Indicators

log = logging.getLogger("signals")

ind = Indicators()


class SignalEngine:
    """Score signals across all 8 indicators and return a trade direction."""

    def score(self, df_m15: pd.DataFrame, df_h1: pd.DataFrame) -> tuple[int, int]:
        """
        Evaluate all indicators on the latest M15 candle.
        Uses H1 as a trend filter — only take trades aligned with H1 trend.

        Returns:
            (direction, score)
            direction: 1=BUY, -1=SELL, 0=NO TRADE
            score: number of indicators that agreed (0-8)
        """
        v = ind.get_latest(df_m15)     # M15 indicator values
        h = ind.get_latest(df_h1)      # H1 indicator values

        # ── TREND FILTER ─────────────────────────────────────
        # H1 trend direction (based on EMA 50/200 on H1)
        h1_trend = 0
        if h["ema_trend_fast"] and h["ema_trend_slow"]:
            if h["ema_trend_fast"] > h["ema_trend_slow"]:
                h1_trend = 1   # Uptrend on H1
            elif h["ema_trend_fast"] < h["ema_trend_slow"]:
                h1_trend = -1  # Downtrend on H1

        # ── 8 INDICATOR VOTES ────────────────────────────────
        votes = {}

        # 1. EMA Crossover (9/21 on M15)
        votes["ema_cross"] = self._ema_cross(v)

        # 2. RSI
        votes["rsi"] = self._rsi(v)

        # 3. MACD
        votes["macd"] = self._macd(v)

        # 4. Bollinger Bands
        votes["bollinger"] = self._bollinger(v)

        # 5. VWAP
        votes["vwap"] = self._vwap(v)

        # 6. Stochastic RSI
        votes["stoch_rsi"] = self._stoch_rsi(v)

        # 7. RSI Divergence
        votes["rsi_divergence"] = self._rsi_divergence(v)

        # 8. Pivot Support/Resistance
        votes["pivot_sr"] = self._pivot_sr(v)

        # ── COUNT VOTES ──────────────────────────────────────
        bull_score = sum(1 for v in votes.values() if v == 1)
        bear_score = sum(1 for v in votes.values() if v == -1)

        log.debug(f"Votes: {votes} | Bull={bull_score} Bear={bear_score} H1_trend={h1_trend}")

        # ── APPLY H1 TREND FILTER ────────────────────────────
        # Only allow trades that agree with H1 trend direction
        # (Neutral H1 = allow both directions)
        if h1_trend == 1 and bull_score >= cfg.MIN_SIGNAL_SCORE:
            return 1, bull_score   # BUY confirmed by H1

        if h1_trend == -1 and bear_score >= cfg.MIN_SIGNAL_SCORE:
            return -1, bear_score  # SELL confirmed by H1

        # H1 is neutral — allow either direction if strong enough
        if h1_trend == 0:
            if bull_score >= cfg.MIN_SIGNAL_SCORE and bull_score > bear_score:
                return 1, bull_score
            if bear_score >= cfg.MIN_SIGNAL_SCORE and bear_score > bull_score:
                return -1, bear_score

        return 0, max(bull_score, bear_score)  # No trade

    # ── INDIVIDUAL INDICATOR VOTE FUNCTIONS ──────────────────

    def _ema_cross(self, v: dict) -> int:
        """
        EMA 9 / 21 crossover on M15.
        +1 if fast > slow (bullish cross), -1 if fast < slow.
        """
        fast = v.get("ema_fast")
        slow = v.get("ema_slow")
        if fast is None or slow is None or pd.isna(fast) or pd.isna(slow):
            return 0
        if fast > slow:
            return 1
        elif fast < slow:
            return -1
        return 0

    def _rsi(self, v: dict) -> int:
        """
        RSI: buy zone = below 40 (coming out of oversold)
             sell zone = above 60 (coming out of overbought)
        Tighter than classic 30/70 — better for scalping.
        """
        rsi = v.get("rsi")
        if rsi is None or pd.isna(rsi):
            return 0
        if rsi < 40:
            return 1   # Oversold → bullish bias
        elif rsi > 60:
            return -1  # Overbought → bearish bias
        return 0

    def _macd(self, v: dict) -> int:
        """
        MACD line above signal line = bullish.
        Also check histogram direction for confirmation.
        """
        macd   = v.get("macd")
        signal = v.get("macd_signal")
        hist   = v.get("macd_hist")
        if any(x is None or pd.isna(x) for x in [macd, signal, hist]):
            return 0
        if macd > signal and hist > 0:
            return 1
        elif macd < signal and hist < 0:
            return -1
        return 0

    def _bollinger(self, v: dict) -> int:
        """
        Price near lower band + squeeze ending = buy signal.
        Price near upper band + squeeze ending = sell signal.
        """
        close   = v.get("close")
        upper   = v.get("bb_upper")
        lower   = v.get("bb_lower")
        squeeze = v.get("bb_squeeze", False)
        if any(x is None or (isinstance(x, float) and pd.isna(x))
               for x in [close, upper, lower]):
            return 0

        band_range = upper - lower
        if band_range == 0:
            return 0

        # Position within band (0 = at lower, 1 = at upper)
        position = (close - lower) / band_range

        if position < 0.25 and not squeeze:
            return 1   # Near lower band, breakout likely upward
        elif position > 0.75 and not squeeze:
            return -1  # Near upper band, breakout likely downward
        return 0

    def _vwap(self, v: dict) -> int:
        """
        Price above VWAP = institutional buying pressure (bullish).
        Price below VWAP = institutional selling pressure (bearish).
        """
        close = v.get("close")
        vwap  = v.get("vwap")
        if close is None or vwap is None or pd.isna(vwap):
            return 0
        if close > vwap:
            return 1
        elif close < vwap:
            return -1
        return 0

    def _stoch_rsi(self, v: dict) -> int:
        """
        Stochastic RSI K > D in oversold = buy.
        Stochastic RSI K < D in overbought = sell.
        """
        k = v.get("stoch_k")
        d = v.get("stoch_d")
        if any(x is None or pd.isna(x) for x in [k, d]):
            return 0
        if k > d and k < cfg.STOCH_OB:
            return 1   # Bullish cross, not yet overbought
        elif k < d and k > cfg.STOCH_OS:
            return -1  # Bearish cross, not yet oversold
        return 0

    def _rsi_divergence(self, v: dict) -> int:
        """
        RSI divergence = high-probability reversal signal.
        Bullish div (+1), bearish div (-1).
        """
        if v.get("rsi_bull_div"):
            return 1
        if v.get("rsi_bear_div"):
            return -1
        return 0

    def _pivot_sr(self, v: dict) -> int:
        """
        Price bouncing off S1 support = buy.
        Price rejected at R1 resistance = sell.
        Uses a small tolerance band (0.05% of price).
        """
        close = v.get("close")
        s1    = v.get("s1")
        r1    = v.get("r1")
        if close is None or s1 is None or r1 is None:
            return 0
        if any(pd.isna(x) for x in [close, s1, r1]):
            return 0

        tolerance = close * 0.0005  # 0.05% band

        if abs(close - s1) <= tolerance:
            return 1   # At support → potential bounce up
        elif abs(close - r1) <= tolerance:
            return -1  # At resistance → potential rejection down
        return 0

    def get_vote_breakdown(self, df_m15: pd.DataFrame, df_h1: pd.DataFrame) -> dict:
        """
        Returns a full breakdown of each indicator's vote.
        Used by the dashboard to display signal strength.
        """
        v = ind.get_latest(df_m15)
        return {
            "EMA Cross":        self._ema_cross(v),
            "RSI":              self._rsi(v),
            "MACD":             self._macd(v),
            "Bollinger Bands":  self._bollinger(v),
            "VWAP":             self._vwap(v),
            "Stoch RSI":        self._stoch_rsi(v),
            "RSI Divergence":   self._rsi_divergence(v),
            "Pivot S/R":        self._pivot_sr(v),
        }
