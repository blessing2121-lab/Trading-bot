"""
executor.py — Places, modifies, and closes trades on MT5.
All order requests go through here. Handles retries and errors.
"""

import logging
import time
from datetime import datetime, timezone

import MetaTrader5 as mt5

import bot.config as cfg
from bot.data_feed import DataFeed

log = logging.getLogger("executor")


class Executor:
    def __init__(self):
        self.data_feed = DataFeed()

    def open_trade(
        self,
        symbol: str,
        direction: int,
        lot_size: float,
        sl: float,
        tp: float,
        comment: str = "ScalpBot",
        retries: int = 3,
    ) -> bool:
        """
        Open a new market order on MT5.

        direction: 1 = BUY, -1 = SELL
        Returns True on success, False on failure.
        """
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)
        order_type    = mt5.ORDER_TYPE_BUY if direction == 1 else mt5.ORDER_TYPE_SELL

        for attempt in range(1, retries + 1):
            # Get fresh price
            tick = mt5.symbol_info_tick(broker_symbol)
            if tick is None:
                log.error(f"{symbol}: Cannot get tick price")
                return False

            price = tick.ask if direction == 1 else tick.bid

            request = {
                "action":       mt5.TRADE_ACTION_DEAL,
                "symbol":       broker_symbol,
                "volume":       lot_size,
                "type":         order_type,
                "price":        price,
                "sl":           sl,
                "tp":           tp,
                "deviation":    cfg.MAX_SLIPPAGE,
                "magic":        20250101,       # Bot's magic number (identifies its orders)
                "comment":      comment,
                "type_time":    mt5.ORDER_TIME_GTC,
                "type_filling": mt5.ORDER_FILLING_IOC,
            }

            result = mt5.order_send(request)

            if result is None:
                log.error(f"{symbol}: order_send returned None — {mt5.last_error()}")
                time.sleep(1)
                continue

            if result.retcode == mt5.TRADE_RETCODE_DONE:
                log.info(
                    f"Order opened | {symbol} {'BUY' if direction==1 else 'SELL'} "
                    f"{lot_size} lots @ {result.price:.5f} | "
                    f"Ticket: {result.order} | SL: {sl} TP: {tp}"
                )
                self._send_telegram_alert(
                    f"TRADE OPENED\n"
                    f"{'BUY' if direction==1 else 'SELL'} {symbol}\n"
                    f"Lots: {lot_size} | Price: {result.price:.5f}\n"
                    f"SL: {sl} | TP: {tp}\n"
                    f"Comment: {comment}"
                )
                return True

            # Handle requote — retry with new price
            if result.retcode == mt5.TRADE_RETCODE_REQUOTE:
                log.warning(f"{symbol}: Requote on attempt {attempt} — retrying")
                time.sleep(0.5)
                continue

            # All other errors — log and abort
            log.error(
                f"{symbol}: Order failed | retcode={result.retcode} | "
                f"comment={result.comment}"
            )
            return False

        log.error(f"{symbol}: Order failed after {retries} attempts")
        return False

    def close_trade(self, ticket: int, symbol: str, volume: float, direction: int) -> bool:
        """
        Close an open position by ticket number.
        direction here is the direction of the OPEN position (we send opposite).
        """
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)
        close_type    = mt5.ORDER_TYPE_SELL if direction == 1 else mt5.ORDER_TYPE_BUY

        tick = mt5.symbol_info_tick(broker_symbol)
        if tick is None:
            return False

        price = tick.bid if direction == 1 else tick.ask

        request = {
            "action":       mt5.TRADE_ACTION_DEAL,
            "symbol":       broker_symbol,
            "volume":       volume,
            "type":         close_type,
            "position":     ticket,
            "price":        price,
            "deviation":    cfg.MAX_SLIPPAGE,
            "magic":        20250101,
            "comment":      "ScalpBot-Close",
            "type_time":    mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_IOC,
        }

        result = mt5.order_send(request)

        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            log.info(f"Position {ticket} closed | {symbol}")
            return True

        log.error(f"Failed to close {ticket}: {result.retcode if result else 'None'}")
        return False

    def close_all_positions(self, reason: str = "Manual close"):
        """Close all open positions. Used by kill switch."""
        positions = self.data_feed.get_open_positions()
        for p in positions:
            direction = 1 if p["type"] == "BUY" else -1
            self.close_trade(p["ticket"], p["symbol"], p["volume"], direction)
        if positions:
            log.warning(f"Closed {len(positions)} positions — Reason: {reason}")
            self._send_telegram_alert(
                f"ALL POSITIONS CLOSED\nReason: {reason}\n"
                f"Positions closed: {len(positions)}"
            )

    def update_trailing_stop(self, ticket: int, symbol: str, direction: int, new_sl: float) -> bool:
        """Move stop loss to new_sl (trailing stop update)."""
        broker_symbol = cfg.SYMBOL_MAP.get(symbol, symbol)
        info = mt5.symbol_info(broker_symbol)
        if info is None:
            return False

        request = {
            "action":   mt5.TRADE_ACTION_SLTP,
            "position": ticket,
            "sl":       round(new_sl, info.digits),
        }

        result = mt5.order_send(request)
        if result and result.retcode == mt5.TRADE_RETCODE_DONE:
            log.debug(f"Trailing stop updated | Ticket {ticket} | New SL: {new_sl:.5f}")
            return True
        return False

    def _send_telegram_alert(self, message: str):
        """Send a Telegram message (non-blocking, best effort)."""
        if not cfg.TELEGRAM_ENABLED:
            return
        try:
            import requests
            url = f"https://api.telegram.org/bot{cfg.TELEGRAM_BOT_TOKEN}/sendMessage"
            requests.post(url, json={
                "chat_id": cfg.TELEGRAM_CHAT_ID,
                "text":    message,
                "parse_mode": "HTML",
            }, timeout=5)
        except Exception as e:
            log.debug(f"Telegram alert failed (non-critical): {e}")
