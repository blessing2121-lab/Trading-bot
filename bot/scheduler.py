"""
scheduler.py — Runs the scan every 15 minutes and handles daily jobs.
Uses APScheduler (no external service needed — runs locally).
"""

import logging
from datetime import datetime, timezone

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

import bot.config as cfg

log = logging.getLogger("scheduler")


class Scheduler:
    def __init__(self, scan_fn, risk_manager, executor):
        self.scan_fn      = scan_fn
        self.risk_manager = risk_manager
        self.executor     = executor
        self._scheduler   = BackgroundScheduler(timezone="UTC")

    def start(self):
        """Register all jobs and start the scheduler."""

        # Main scan — every 15 minutes, aligned to clock
        # Fires at :00, :15, :30, :45 past each hour
        self._scheduler.add_job(
            self.scan_fn,
            trigger=CronTrigger(minute="0,15,30,45", timezone="UTC"),
            id="main_scan",
            name="15-min market scan",
            max_instances=1,      # Don't overlap if scan takes too long
            misfire_grace_time=60,
        )

        # Daily summary Telegram message
        if cfg.TELEGRAM_ENABLED and cfg.ALERT_DAILY_SUMMARY:
            h, m = cfg.ALERT_DAILY_SUMMARY_TIME.split(":")
            self._scheduler.add_job(
                self._daily_summary,
                trigger=CronTrigger(hour=int(h), minute=int(m), timezone="UTC"),
                id="daily_summary",
                name="Daily P&L summary",
            )

        self._scheduler.start()
        log.info("Scheduler started — scanning every 15 minutes (aligned to clock)")

    def stop(self):
        """Shut down the scheduler cleanly."""
        self._scheduler.shutdown(wait=False)
        log.info("Scheduler stopped")

    def _daily_summary(self):
        """Send end-of-day P&L summary via Telegram."""
        try:
            from bot.data_feed import DataFeed
            import requests

            df = DataFeed()
            account = df.get_account_info()
            positions = df.get_open_positions()

            if account is None:
                return

            start = self.risk_manager._daily_start_balance or account["balance"]
            daily_pnl  = account["equity"] - start
            daily_pct  = (daily_pnl / start * 100) if start > 0 else 0
            emoji      = "✅" if daily_pnl >= 0 else "❌"

            msg = (
                f"{emoji} <b>Daily Summary</b>\n"
                f"Balance: ${account['balance']:.2f}\n"
                f"Equity:  ${account['equity']:.2f}\n"
                f"Daily P&L: ${daily_pnl:+.2f} ({daily_pct:+.2f}%)\n"
                f"Open positions: {len(positions)}\n"
                f"Time: {datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')} UTC"
            )

            url = f"https://api.telegram.org/bot{cfg.TELEGRAM_BOT_TOKEN}/sendMessage"
            requests.post(url, json={
                "chat_id":    cfg.TELEGRAM_CHAT_ID,
                "text":       msg,
                "parse_mode": "HTML",
            }, timeout=5)

        except Exception as e:
            log.error(f"Daily summary failed: {e}")
