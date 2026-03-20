"""
risk_manager.py — Position sizing, risk rules, and kill switch logic.
This module protects your account. Never bypass these checks.
"""

import logging
from datetime import datetime, timezone, date
from zoneinfo import ZoneInfo

import MetaTrader5 as mt5

import bot.config as cfg
from bot.data_feed import DataFeed

log = logging.getLogger("risk_manager")

UTC = timezone.utc


class RiskManager:
    def __init__(self):
        self.data_feed        = DataFeed()
        self._daily_start_balance: float | None = None
        self._today: date | None = None
        self.kill_switch_active = False

    # ── DAILY KILL SWITCH ─────────────────────────────────────

    def daily_kill_switch_triggered(self) -> bool:
        """
        Returns True (and halts trading) if daily drawdown >= DAILY_DRAWDOWN_KILL.
        Resets automatically at midnight UTC.
        """
        today = datetime.now(UTC).date()

        # Reset at start of new trading day
        if self._today != today:
            account = self.data_feed.get_account_info()
            if account:
                self._daily_start_balance = account["balance"]
                self._today = today
                self.kill_switch_active   = False
                log.info(f"New trading day — start balance: ${self._daily_start_balance:.2f}")

        if self.kill_switch_active:
            return True

        account = self.data_feed.get_account_info()
        if account is None or self._daily_start_balance is None:
            return False

        drawdown = (self._daily_start_balance - account["equity"]) / self._daily_start_balance

        if drawdown >= cfg.DAILY_DRAWDOWN_KILL:
            self.kill_switch_active = True
            log.warning(
                f"KILL SWITCH TRIGGERED — Daily drawdown {drawdown:.1%} "
                f"exceeds {cfg.DAILY_DRAWDOWN_KILL:.1%} | "
                f"Start: ${self._daily_start_balance:.2f} | "
                f"Now: ${account['equity']:.2f}"
            )
            return True

        return False

    # ── SESSION FILTER ────────────────────────────────────────

    def in_trading_session(self) -> bool:
        """
        Returns True only during configured trading sessions (UTC).
        Also applies blackout period before session close.
        """
        now_utc = datetime.now(UTC)
        now_str = now_utc.strftime("%H:%M")

        for session in cfg.TRADING_SESSIONS:
            start = session["start"]
            end   = session["end"]

            if start <= now_str < end:
                # Check blackout — don't open near session close
                close_dt  = datetime.strptime(end, "%H:%M").replace(
                    year=now_utc.year, month=now_utc.month, day=now_utc.day,
                    tzinfo=UTC
                )
                mins_to_close = (close_dt - now_utc).seconds / 60

                if mins_to_close <= cfg.BLACKOUT_BEFORE_CLOSE_MIN:
                    log.info(f"Blackout — {mins_to_close:.0f} min before {session['name']} close")
                    return False

                return True

        return False

    # ── POSITION CHECKS ───────────────────────────────────────

    def can_open_trade(self, symbol: str, direction: int) -> bool:
        """
        Run all risk checks before allowing a new trade.
        Returns True only if ALL checks pass.
        """
        account = self.data_feed.get_account_info()
        if account is None:
            log.error("Cannot get account info — blocking trade")
            return False

        # Minimum equity guard
        if account["equity"] < cfg.MIN_ACCOUNT_EQUITY:
            log.warning(f"Equity ${account['equity']:.2f} below minimum ${cfg.MIN_ACCOUNT_EQUITY}")
            return False

        positions = self.data_feed.get_open_positions()

        # Max open positions
        if len(positions) >= cfg.MAX_OPEN_POSITIONS:
            log.info(f"Max open positions reached ({len(positions)}/{cfg.MAX_OPEN_POSITIONS})")
            return False

        # No duplicate position on same symbol + direction
        for p in positions:
            if p["symbol"] == cfg.SYMBOL_MAP.get(symbol, symbol):
                if (direction == 1 and p["type"] == "BUY") or \
                   (direction == -1 and p["type"] == "SELL"):
                    log.info(f"Already have a {'BUY' if direction==1 else 'SELL'} on {symbol}")
                    return False

        # Free margin must be sufficient (basic check)
        if account["free_margin"] < 100:
            log.warning(f"Free margin too low: ${account['free_margin']:.2f}")
            return False

        return True

    # ── LOT SIZE CALCULATION ──────────────────────────────────

    def calculate_lot_size(self, symbol: str, atr: float) -> float:
        """
        Risk-based lot sizing using ATR for stop distance.
        Formula: lots = (equity * risk%) / (stop_distance * pip_value)

        Returns lot size rounded to broker's volume_step.
        Returns 0.0 if calculation fails.
        """
        account = self.data_feed.get_account_info()
        if account is None:
            return 0.0

        equity = account["equity"]
        risk_amount = equity * cfg.RISK_PER_TRADE  # e.g. 1% of equity

        # Cap risk at MAX_RISK_PER_TRADE
        risk_amount = min(risk_amount, equity * cfg.MAX_RISK_PER_TRADE)

        # Stop distance in price units
        stop_distance = atr * cfg.SL_ATR_MULTIPLIER

        if stop_distance <= 0:
            log.warning(f"{symbol}: ATR stop distance is 0 — cannot size position")
            return 0.0

        # Get symbol info for pip value
        info = self.data_feed.get_symbol_info(symbol)
        if info is None:
            # Fallback to config values
            tick_value = cfg.POINT_VALUES.get(symbol, 10.0)
            point      = 0.00001 if "JPY" not in symbol else 0.001
        else:
            tick_value = info["trade_tick_value"]
            point      = info["trade_tick_size"]

        if tick_value <= 0 or point <= 0:
            return 0.0

        # Convert stop distance to ticks
        stop_in_ticks = stop_distance / point

        # Monetary risk per lot = stop_in_ticks * tick_value
        risk_per_lot = stop_in_ticks * tick_value

        if risk_per_lot <= 0:
            return 0.0

        raw_lots = risk_amount / risk_per_lot

        # Round to broker's volume step
        step = cfg.LOT_STEP if info is None else info["volume_step"]
        lots = round(raw_lots / step) * step

        # Clamp to min/max
        vol_min = cfg.LOT_MIN if info is None else info["volume_min"]
        vol_max = cfg.LOT_MAX if info is None else info["volume_max"]
        lots = max(vol_min, min(vol_max, lots))

        log.debug(
            f"{symbol}: Equity=${equity:.2f} Risk=${risk_amount:.2f} "
            f"StopDist={stop_distance:.5f} Lots={lots}"
        )
        return lots

    # ── STOP LOSS / TAKE PROFIT ───────────────────────────────

    def calculate_sl_tp(
        self,
        symbol: str,
        direction: int,
        entry_price: float,
        atr: float,
    ) -> tuple[float, float]:
        """
        Calculate SL and TP prices based on ATR and R:R ratio.

        Returns (sl_price, tp_price).
        """
        info  = self.data_feed.get_symbol_info(symbol)
        digits = info["digits"] if info else 5

        stop_distance = atr * cfg.SL_ATR_MULTIPLIER
        tp_distance   = stop_distance * cfg.TP_RR_RATIO

        if direction == 1:  # BUY
            sl = entry_price - stop_distance
            tp = entry_price + tp_distance
        else:               # SELL
            sl = entry_price + stop_distance
            tp = entry_price - tp_distance

        sl = round(sl, digits)
        tp = round(tp, digits)

        log.debug(
            f"{symbol} {'BUY' if direction==1 else 'SELL'}: "
            f"Entry={entry_price:.{digits}f} SL={sl:.{digits}f} TP={tp:.{digits}f} "
            f"ATR={atr:.{digits}f}"
        )
        return sl, tp
