"""
sentiment.py — News sentiment analysis using NewsAPI + keyword scoring.
Flags high-impact news windows and returns a sentiment vote.
FinBERT is optional — falls back to simple keyword scoring if not available.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

import requests

import bot.config as cfg

log = logging.getLogger("sentiment")

# Keywords that suggest bullish USD (bearish for Gold/EURUSD from USD side)
BULLISH_USD_KEYWORDS = [
    "rate hike", "hawkish", "strong jobs", "beat expectations",
    "nfp beat", "cpi beat", "fed tightening", "dollar rally"
]
BEARISH_USD_KEYWORDS = [
    "rate cut", "dovish", "weak jobs", "miss expectations",
    "recession", "inflation easing", "fed pause", "dollar fall"
]

# High impact events — pause trading during these
HIGH_IMPACT_EVENTS = [
    "federal reserve", "fomc", "nfp", "non-farm payroll",
    "cpi", "inflation report", "ecb decision", "interest rate decision",
    "gdp", "powell", "lagarde"
]


class SentimentAnalyzer:
    def __init__(self):
        self._last_headlines: list[dict] = []
        self._last_fetch: Optional[datetime] = None
        self._fetch_interval_minutes = 30

    def get_sentiment_vote(self, symbol: str) -> int:
        """
        Returns sentiment vote: +1 bullish, -1 bearish, 0 neutral.
        For EURUSD: bullish = EUR strength or USD weakness.
        For XAUUSD: bullish = risk-off / USD weakness.
        """
        if not cfg.NEWS_ENABLED:
            return 0

        headlines = self._fetch_headlines()
        if not headlines:
            return 0

        score = 0
        for item in headlines:
            text = (item.get("title", "") + " " + item.get("description", "")).lower()

            bull_hits = sum(1 for kw in BULLISH_USD_KEYWORDS if kw in text)
            bear_hits = sum(1 for kw in BEARISH_USD_KEYWORDS if kw in text)

            # For Gold (XAUUSD): USD weakness = Gold bullish
            # For EURUSD: USD weakness = EUR/USD bullish
            score += bear_hits  # USD bearish = pair bullish
            score -= bull_hits  # USD bullish = pair bearish

        if score > 1:
            return 1
        elif score < -1:
            return -1
        return 0

    def is_news_blackout(self) -> bool:
        """
        Returns True if a high-impact event is happening within
        the next NEWS_BLACKOUT_MINUTES or just happened.
        When True, the bot should pause opening new trades.
        """
        if not cfg.NEWS_ENABLED:
            return False

        headlines = self._fetch_headlines()
        now = datetime.now(timezone.utc)

        for item in headlines:
            text = (item.get("title", "") + " " + item.get("description", "")).lower()

            if any(kw in text for kw in HIGH_IMPACT_EVENTS):
                # Parse publish time
                published = item.get("publishedAt", "")
                if published:
                    try:
                        pub_dt = datetime.fromisoformat(
                            published.replace("Z", "+00:00")
                        )
                        age_minutes = abs((now - pub_dt).total_seconds() / 60)
                        if age_minutes <= cfg.NEWS_BLACKOUT_MINUTES:
                            log.warning(
                                f"News blackout active — high impact event detected: "
                                f"{item.get('title','')[:80]}"
                            )
                            return True
                    except Exception:
                        pass

        return False

    def _fetch_headlines(self) -> list[dict]:
        """Fetch latest forex/gold headlines from NewsAPI. Cached for 30 min."""
        now = datetime.now(timezone.utc)

        # Return cached results if recent enough
        if (self._last_fetch and
                (now - self._last_fetch).total_seconds() < self._fetch_interval_minutes * 60):
            return self._last_headlines

        if not cfg.NEWS_API_KEY:
            return []

        try:
            query = " OR ".join(cfg.NEWS_KEYWORDS[:5])  # API limit
            url   = "https://newsapi.org/v2/everything"
            resp  = requests.get(url, params={
                "q":        query,
                "language": "en",
                "sortBy":   "publishedAt",
                "pageSize": 20,
                "from":     (now - timedelta(hours=2)).isoformat(),
                "apiKey":   cfg.NEWS_API_KEY,
            }, timeout=10)

            if resp.status_code == 200:
                data = resp.json()
                self._last_headlines = data.get("articles", [])
                self._last_fetch     = now
                log.debug(f"Fetched {len(self._last_headlines)} headlines")
            else:
                log.warning(f"NewsAPI returned {resp.status_code}")

        except Exception as e:
            log.warning(f"News fetch failed (non-critical): {e}")

        return self._last_headlines
