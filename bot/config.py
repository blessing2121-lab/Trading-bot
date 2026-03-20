"""
config.py — Central configuration for the MT5 Forex Scalping Bot
All settings live here. Never hardcode values in other modules.
Load API keys from .env using python-dotenv.
"""

import os
from dotenv import load_dotenv

# Load .env file from project root
load_dotenv()

# ─────────────────────────────────────────────
# TRADING MODE
# ─────────────────────────────────────────────
# "paper" = demo account on MT5 (no real money)
# "live"  = real account (only enable after testing)
TRADING_MODE = os.getenv("TRADING_MODE", "paper")

# ─────────────────────────────────────────────
# MT5 CONNECTION
# ─────────────────────────────────────────────
MT5_LOGIN    = int(os.getenv("MT5_LOGIN", "0"))       # Your MT5 account number
MT5_PASSWORD = os.getenv("MT5_PASSWORD", "")          # Your MT5 password
MT5_SERVER   = os.getenv("MT5_SERVER", "")            # e.g. "ICMarkets-Demo"
MT5_PATH     = os.getenv(                             # Path to terminal64.exe
    "MT5_PATH",
    "C:/Program Files/MetaTrader 5/terminal64.exe"
)

# ─────────────────────────────────────────────
# SYMBOLS TO TRADE
# ─────────────────────────────────────────────
SYMBOLS = [
    "EURUSD",   # Euro / US Dollar
    "XAUUSD",   # Gold / US Dollar
]

# Some brokers use different naming — adjust if needed
# e.g. "GOLD" instead of "XAUUSD", "EURUSDm" on micro accounts
SYMBOL_MAP = {
    "EURUSD": "EURUSD",
    "XAUUSD": "XAUUSD",
}

# ─────────────────────────────────────────────
# TIMEFRAME
# ─────────────────────────────────────────────
# MT5 timeframe constants (imported from MetaTrader5 library)
# We set a string here and resolve to MT5 constant in data_feed.py
TIMEFRAME       = "M15"    # 15-minute candles (primary)
TIMEFRAME_TREND = "H1"     # 1-hour candles (trend filter)
CANDLES_BACK    = 500      # How many candles to pull for analysis

# ─────────────────────────────────────────────
# SIGNAL ENGINE
# ─────────────────────────────────────────────
# Minimum number of indicators that must agree before a trade fires
# Out of 8 indicators: need at least 5 in the same direction
MIN_SIGNAL_SCORE = 5
TOTAL_INDICATORS = 8

# Individual indicator parameters
EMA_FAST        = 9
EMA_SLOW        = 21
EMA_TREND_FAST  = 50
EMA_TREND_SLOW  = 200

RSI_PERIOD      = 14
RSI_OVERBOUGHT  = 70
RSI_OVERSOLD    = 30

MACD_FAST       = 12
MACD_SLOW       = 26
MACD_SIGNAL     = 9

BB_PERIOD       = 20
BB_STD          = 2.0

ATR_PERIOD      = 14

STOCH_K         = 5
STOCH_D         = 3
STOCH_SMOOTH    = 3
STOCH_OB        = 80    # Overbought level
STOCH_OS        = 20    # Oversold level

VWAP_PERIOD     = 14    # Rolling VWAP window (MT5 has no native daily reset)

# ─────────────────────────────────────────────
# RISK MANAGEMENT
# ─────────────────────────────────────────────
RISK_PER_TRADE      = 0.01    # 1% of account equity per trade
MAX_RISK_PER_TRADE  = 0.02    # Hard cap at 2%
MAX_OPEN_POSITIONS  = 3       # Max simultaneous trades (keep low for scalping)
DAILY_DRAWDOWN_KILL = 0.05    # Halt all trading if daily loss hits 5%
MIN_ACCOUNT_EQUITY  = 100     # Stop trading below this (USD)

# Stop loss & take profit (ATR-based)
SL_ATR_MULTIPLIER   = 1.5     # Stop = 1.5x ATR from entry
TP_RR_RATIO         = 2.5     # Take profit = 2.5x the stop loss distance

# Trailing stop
TRAIL_ACTIVATE_PCT  = 0.0015  # Activate trail when trade is +0.15% profit
TRAIL_DISTANCE_PCT  = 0.0008  # Trail by 0.08%

# Max slippage allowed on entry (in points)
MAX_SLIPPAGE        = 10

# ─────────────────────────────────────────────
# SCALPING SESSION FILTER
# ─────────────────────────────────────────────
# Only trade during high-liquidity sessions (UTC times)
# London + New York overlap = best for EUR/USD and Gold
TRADING_SESSIONS = [
    {"name": "London",        "start": "07:00", "end": "12:00"},
    {"name": "NY-London",     "start": "12:00", "end": "16:00"},
    {"name": "New York",      "start": "16:00", "end": "20:00"},
]

# Don't open new trades in final X minutes before session close
BLACKOUT_BEFORE_CLOSE_MIN = 30

# Avoid trading 30 min before/after major news events
NEWS_BLACKOUT_MINUTES = 30

# ─────────────────────────────────────────────
# ML MODEL
# ─────────────────────────────────────────────
ML_CONFIDENCE_THRESHOLD = 0.65   # Minimum ML prediction confidence to allow trade
ML_RETRAIN_DAYS         = 7      # Retrain model every 7 days
ML_TRAIN_CANDLES        = 5000   # Candles used for training

# ─────────────────────────────────────────────
# LOT SIZE SETTINGS
# ─────────────────────────────────────────────
# These are used by risk_manager.py to calculate position size
# Min/max lots your broker allows
LOT_MIN  = 0.01
LOT_MAX  = 10.0
LOT_STEP = 0.01

# Point values per symbol (approximate — risk_manager fetches live values)
POINT_VALUES = {
    "EURUSD": 10.0,   # $10 per pip per standard lot
    "XAUUSD": 10.0,   # $10 per pip per standard lot (100 oz)
}

# ─────────────────────────────────────────────
# TELEGRAM ALERTS
# ─────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID   = os.getenv("TELEGRAM_CHAT_ID", "")
TELEGRAM_ENABLED   = bool(TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID)

# Which events trigger a Telegram message
ALERT_ON_TRADE_OPEN    = True
ALERT_ON_TRADE_CLOSE   = True
ALERT_ON_KILL_SWITCH   = True
ALERT_DAILY_SUMMARY    = True   # Sent at end of trading session
ALERT_DAILY_SUMMARY_TIME = "20:30"  # UTC

# ─────────────────────────────────────────────
# NEWS API (for sentiment filter)
# ─────────────────────────────────────────────
NEWS_API_KEY     = os.getenv("NEWS_API_KEY", "")
NEWS_ENABLED     = bool(NEWS_API_KEY)
NEWS_KEYWORDS    = ["EUR", "USD", "gold", "Federal Reserve", "ECB", "inflation", "NFP", "CPI"]

# ─────────────────────────────────────────────
# LOGGING
# ─────────────────────────────────────────────
LOG_LEVEL   = "INFO"        # DEBUG, INFO, WARNING, ERROR
LOG_TO_FILE = True
LOG_FILE    = "logs/bot.log"
LOG_ROTATE  = True          # Rotate logs daily

# ─────────────────────────────────────────────
# DASHBOARD
# ─────────────────────────────────────────────
DASHBOARD_REFRESH_SECONDS = 30    # How often Streamlit auto-refreshes
DASHBOARD_PORT            = 8501

# ─────────────────────────────────────────────
# SAFETY CHECKS
# ─────────────────────────────────────────────
def validate():
    """Run at startup to catch misconfiguration early."""
    errors = []

    if MT5_LOGIN == 0:
        errors.append("MT5_LOGIN not set in .env")
    if not MT5_PASSWORD:
        errors.append("MT5_PASSWORD not set in .env")
    if not MT5_SERVER:
        errors.append("MT5_SERVER not set in .env")
    if TRADING_MODE not in ("paper", "live"):
        errors.append(f"TRADING_MODE must be 'paper' or 'live', got: {TRADING_MODE}")
    if RISK_PER_TRADE > 0.05:
        errors.append("RISK_PER_TRADE is above 5% — too dangerous")
    if MAX_OPEN_POSITIONS > 10:
        errors.append("MAX_OPEN_POSITIONS above 10 — reduce this")

    if errors:
        print("\n[CONFIG ERROR] Fix these issues before starting the bot:")
        for e in errors:
            print(f"  ✗ {e}")
        raise SystemExit(1)
    else:
        print(f"[CONFIG] Loaded OK — Mode: {TRADING_MODE.upper()} | Symbols: {SYMBOLS}")


if __name__ == "__main__":
    validate()
