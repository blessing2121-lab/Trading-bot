# ScalpBot — MT5 Forex Scalping Bot

Automated 15-minute scalping bot for **EURUSD** and **XAUUSD** using MetaTrader 5.

- 8-indicator voting signal engine
- H1 trend filter (no counter-trend trades)
- ATR-based position sizing and stop loss
- Daily drawdown kill switch
- Session filter (London + NY hours only)
- Streamlit dashboard at localhost:8501
- Telegram trade alerts

---

## Requirements

- Windows PC (MetaTrader5 Python library is Windows only)
- Python 3.10 or newer — [python.org](https://python.org)
- MetaTrader 5 installed — [metatrader5.com](https://www.metatrader5.com)
- A free MT5 demo account (ICMarkets, Exness, XM, FP Markets)

---

## Setup (Step by Step)

### 1. Clone this repo

```
git clone https://github.com/YOUR_USERNAME/trading-bot.git
cd trading-bot
```

### 2. Create virtual environment

```
python -m venv .venv
.venv\Scripts\activate
```

### 3. Install packages

```
pip install -r requirements.txt
```

### 4. Configure your .env file

Copy `.env.example` to `.env`:

```
copy .env.example .env
```

Open `.env` in VS Code and fill in:

```
MT5_LOGIN=your_account_number
MT5_PASSWORD=your_password
MT5_SERVER=ICMarkets-Demo
TRADING_MODE=paper
```

To find your server name: open MT5 → File → Open Account → look at the server list.

### 5. Run the backtest first

```
python -c "from bot.backtester import run_backtest; run_backtest()"
```

Must pass before going live:
- Win rate >= 55%
- Sharpe >= 1.2
- Max drawdown <= 20%

### 6. Start the bot

```
python main.py
```

### 7. Open the dashboard (in a second terminal)

```
.venv\Scripts\activate
streamlit run bot/dashboard.py
```

Opens at http://localhost:8501

---

## Telegram Alerts (Optional)

1. Open Telegram → search **@BotFather** → send `/newbot`
2. Copy the token into `TELEGRAM_BOT_TOKEN` in `.env`
3. Open **@userinfobot** → copy your Chat ID into `TELEGRAM_CHAT_ID`

---

## File Structure

```
trading-bot/
├── main.py                 # Entry point — run this
├── requirements.txt        # Python dependencies
├── .env                    # Your API keys (never commit this)
├── .env.example            # Template for .env
├── .gitignore
└── bot/
    ├── config.py           # All settings
    ├── data_feed.py        # MT5 data fetching
    ├── indicators.py       # Technical indicators
    ├── signals.py          # 8-indicator voting engine
    ├── risk_manager.py     # Position sizing + kill switch
    ├── executor.py         # MT5 order execution
    ├── ml_model.py         # XGBoost ML filter
    ├── sentiment.py        # News sentiment
    ├── backtester.py       # Strategy validation
    ├── dashboard.py        # Streamlit UI
    └── scheduler.py        # 15-min scan loop
```

---

## Risk Warning

This bot trades real financial markets. Always:
- Run on a **demo account** for at least 2-4 weeks first
- Never risk money you cannot afford to lose
- Past backtest results do not guarantee future performance
- Set `TRADING_MODE=paper` in `.env` until you are confident
