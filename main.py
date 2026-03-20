"""
main.py — Entry point for the MT5 Forex Scalping Bot
Run this file to start the bot: python main.py

Flow:
  1. Validate config
  2. Connect to MT5
  3. Start the scheduler (scans every 15 minutes)
  4. Keep running until you press Ctrl+C
"""

import sys
import time
import logging
import os
from datetime import datetime

# ── Setup logging before importing anything else ──────────────
os.makedirs("logs", exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("logs/bot.log", encoding="utf-8"),
    ]
)
log = logging.getLogger("main")

# ── Now import bot modules ────────────────────────────────────
try:
    import MetaTrader5 as mt5
except ImportError:
    log.error("MetaTrader5 library not installed. Run: pip install MetaTrader5")
    sys.exit(1)

import bot.config as cfg
from bot.data_feed   import DataFeed
from bot.indicators  import Indicators
from bot.signals     import SignalEngine
from bot.risk_manager import RiskManager
from bot.executor    import Executor
from bot.scheduler   import Scheduler


def connect_mt5() -> bool:
    """Initialize and log in to MT5."""
    log.info("Connecting to MetaTrader 5...")

    if not mt5.initialize(
        path=cfg.MT5_PATH,
        login=cfg.MT5_LOGIN,
        password=cfg.MT5_PASSWORD,
        server=cfg.MT5_SERVER,
    ):
        log.error(f"MT5 initialization failed: {mt5.last_error()}")
        return False

    account = mt5.account_info()
    if account is None:
        log.error("Could not retrieve account info from MT5")
        return False

    log.info(f"Connected to MT5 | Account: {account.login} | "
             f"Balance: ${account.balance:.2f} | "
             f"Server: {account.server} | "
             f"Mode: {'DEMO' if account.trade_mode == 0 else 'LIVE'}")

    # Safety check: if config says paper but account is live, abort
    if cfg.TRADING_MODE == "paper" and account.trade_mode != 0:
        log.warning("Config says 'paper' but MT5 account is LIVE. "
                    "Switch to a demo account or set TRADING_MODE=live in .env")

    return True


def run_scan(data_feed, indicators, signal_engine, risk_manager, executor):
    """
    One full scan cycle — called every 15 minutes by the scheduler.
    For each symbol: fetch data → calculate indicators → score signals
    → check risk rules → execute if all conditions met.
    """
    log.info(f"─── Scan started at {datetime.utcnow().strftime('%H:%M:%S')} UTC ───")

    # Check daily drawdown kill switch
    if risk_manager.daily_kill_switch_triggered():
        log.warning("Daily drawdown kill switch ACTIVE — skipping all trades today")
        return

    # Check if we are inside a valid trading session
    if not risk_manager.in_trading_session():
        log.info("Outside trading session hours — skipping scan")
        return

    for symbol in cfg.SYMBOLS:
        try:
            log.info(f"Scanning {symbol}...")

            # 1. Fetch latest 15-min candles from MT5
            df = data_feed.get_candles(symbol, cfg.TIMEFRAME, cfg.CANDLES_BACK)
            if df is None or len(df) < 200:
                log.warning(f"{symbol}: Not enough candle data — skipping")
                continue

            # 2. Also fetch H1 candles for trend filter
            df_h1 = data_feed.get_candles(symbol, cfg.TIMEFRAME_TREND, 200)

            # 3. Calculate all indicators
            df = indicators.calculate_all(df)
            df_h1 = indicators.calculate_all(df_h1)

            # 4. Score the signal (returns: 1=BUY, -1=SELL, 0=NO TRADE, score)
            direction, score = signal_engine.score(df, df_h1)

            if direction == 0:
                log.info(f"{symbol}: No signal (score={score}) — skipping")
                continue

            log.info(f"{symbol}: Signal {'BUY' if direction == 1 else 'SELL'} "
                     f"(score={score}/{cfg.TOTAL_INDICATORS})")

            # 5. Check risk rules (position limits, correlation, etc.)
            if not risk_manager.can_open_trade(symbol, direction):
                log.info(f"{symbol}: Risk rules blocked the trade")
                continue

            # 6. Calculate position size and levels
            last_close = df["close"].iloc[-1]
            atr        = df["atr"].iloc[-1]
            lot_size   = risk_manager.calculate_lot_size(symbol, atr)
            sl_price, tp_price = risk_manager.calculate_sl_tp(
                symbol, direction, last_close, atr
            )

            if lot_size <= 0:
                log.warning(f"{symbol}: Lot size calculation returned 0 — skipping")
                continue

            # 7. Execute the trade
            result = executor.open_trade(
                symbol    = symbol,
                direction = direction,
                lot_size  = lot_size,
                sl        = sl_price,
                tp        = tp_price,
                comment   = f"ScalpBot|score={score}",
            )

            if result:
                log.info(f"{symbol}: Trade opened ✓ | "
                         f"{'BUY' if direction==1 else 'SELL'} {lot_size} lots | "
                         f"SL={sl_price:.5f} TP={tp_price:.5f}")
            else:
                log.error(f"{symbol}: Trade execution failed")

        except Exception as e:
            log.error(f"{symbol}: Unexpected error during scan — {e}", exc_info=True)

    log.info("─── Scan complete ───")


def main():
    # Step 1: Validate all config values
    cfg.validate()

    # Step 2: Connect to MT5
    if not connect_mt5():
        sys.exit(1)

    # Step 3: Initialise all components
    data_feed     = DataFeed()
    indicators    = Indicators()
    signal_engine = SignalEngine()
    risk_manager  = RiskManager()
    executor      = Executor()

    log.info(f"Bot started | Mode: {cfg.TRADING_MODE.upper()} | "
             f"Symbols: {cfg.SYMBOLS} | Timeframe: {cfg.TIMEFRAME}")
    log.info("Press Ctrl+C to stop the bot safely.")

    # Step 4: Start the scheduler — scans every 15 minutes
    # Also registers daily summary and model retrain jobs
    scheduler = Scheduler(
        scan_fn=lambda: run_scan(
            data_feed, indicators, signal_engine, risk_manager, executor
        ),
        risk_manager=risk_manager,
        executor=executor,
    )

    # Run one immediate scan on startup
    run_scan(data_feed, indicators, signal_engine, risk_manager, executor)

    # Then start the scheduled loop
    scheduler.start()

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        log.info("Shutdown signal received — stopping bot...")
        scheduler.stop()
        mt5.shutdown()
        log.info("MT5 disconnected. Bot stopped cleanly.")
        sys.exit(0)


if __name__ == "__main__":
    main()
