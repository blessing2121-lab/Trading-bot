"""
ml_model.py — XGBoost ML model for trade direction prediction.
Trains on historical candle + indicator data, predicts next candle direction.
Requires confidence >= ML_CONFIDENCE_THRESHOLD to allow a trade.
"""

import logging
import os
import joblib
import numpy as np
import pandas as pd
from sklearn.model_selection import train_test_split
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score
from xgboost import XGBClassifier

import bot.config as cfg

log = logging.getLogger("ml_model")

MODEL_PATH  = "models/xgb_model.pkl"
SCALER_PATH = "models/scaler.pkl"


class MLModel:
    def __init__(self):
        os.makedirs("models", exist_ok=True)
        self.model  = None
        self.scaler = None
        self._load()

    # ── FEATURES ─────────────────────────────────────────────

    FEATURE_COLS = [
        "rsi", "macd", "macd_hist", "macd_signal",
        "bb_width", "stoch_k", "stoch_d", "atr",
        "ema_9", "ema_21", "ema_50", "ema_200",
        "close_vs_vwap", "close_vs_bb_mid",
        "candle_body_pct", "upper_wick_pct", "lower_wick_pct",
        "volume_ratio",
    ]

    def build_features(self, df: pd.DataFrame) -> pd.DataFrame:
        """Add ML feature columns to the DataFrame."""
        df = df.copy()

        # Price action features
        candle_range = df["high"] - df["low"]
        candle_range = candle_range.replace(0, np.nan)

        df["candle_body_pct"]  = abs(df["close"] - df["open"]) / candle_range
        df["upper_wick_pct"]   = (df["high"] - df[["open","close"]].max(axis=1)) / candle_range
        df["lower_wick_pct"]   = (df[["open","close"]].min(axis=1) - df["low"]) / candle_range
        df["close_vs_vwap"]    = (df["close"] - df["vwap"]) / df["close"]
        df["close_vs_bb_mid"]  = (df["close"] - df["bb_mid"]) / df["close"]
        df["volume_ratio"]     = df["volume"] / df["volume"].rolling(20).mean()

        # Rename EMA columns to match feature list
        for col in [f"ema_{cfg.EMA_FAST}", f"ema_{cfg.EMA_SLOW}",
                    f"ema_{cfg.EMA_TREND_FAST}", f"ema_{cfg.EMA_TREND_SLOW}"]:
            new = col.replace(f"ema_{cfg.EMA_FAST}", "ema_9") \
                     .replace(f"ema_{cfg.EMA_SLOW}", "ema_21") \
                     .replace(f"ema_{cfg.EMA_TREND_FAST}", "ema_50") \
                     .replace(f"ema_{cfg.EMA_TREND_SLOW}", "ema_200")
            if col in df.columns:
                df[new] = df[col]

        return df

    def build_target(self, df: pd.DataFrame) -> pd.Series:
        """Target: 1 if next candle closes higher, 0 if lower."""
        return (df["close"].shift(-1) > df["close"]).astype(int)

    # ── TRAINING ─────────────────────────────────────────────

    def train(self, df: pd.DataFrame):
        """Train XGBoost on historical data with walk-forward validation."""
        log.info("Training ML model...")

        df = self.build_features(df)
        df["target"] = self.build_target(df)
        df = df.dropna(subset=self.FEATURE_COLS + ["target"])

        if len(df) < 500:
            log.warning(f"Only {len(df)} samples — need more data for reliable training")
            return

        X = df[self.FEATURE_COLS].values
        y = df["target"].values

        # Walk-forward split: train on first 80%, validate on last 20%
        split = int(len(X) * 0.8)
        X_train, X_val = X[:split], X[split:]
        y_train, y_val = y[:split], y[split:]

        # Scale features
        self.scaler = StandardScaler()
        X_train = self.scaler.fit_transform(X_train)
        X_val   = self.scaler.transform(X_val)

        # Train XGBoost
        self.model = XGBClassifier(
            n_estimators=200,
            max_depth=4,
            learning_rate=0.05,
            subsample=0.8,
            colsample_bytree=0.8,
            use_label_encoder=False,
            eval_metric="logloss",
            random_state=42,
            n_jobs=-1,
        )
        self.model.fit(
            X_train, y_train,
            eval_set=[(X_val, y_val)],
            verbose=False,
        )

        # Evaluate
        preds = self.model.predict(X_val)
        acc   = accuracy_score(y_val, preds)
        log.info(f"ML model trained | Validation accuracy: {acc:.2%} | Samples: {len(df)}")

        # Save
        joblib.dump(self.model,  MODEL_PATH)
        joblib.dump(self.scaler, SCALER_PATH)
        log.info("Model saved to disk")

    # ── PREDICTION ────────────────────────────────────────────

    def predict(self, df: pd.DataFrame) -> tuple[int, float]:
        """
        Predict direction for the latest candle.
        Returns (direction, confidence): direction 1=UP, -1=DOWN, 0=NO SIGNAL
        """
        if self.model is None or self.scaler is None:
            log.debug("No ML model loaded yet — skipping ML filter")
            return 0, 0.0

        try:
            df = self.build_features(df)
            row = df[self.FEATURE_COLS].iloc[-1:].values

            if np.any(np.isnan(row)):
                return 0, 0.0

            row_scaled = self.scaler.transform(row)
            proba      = self.model.predict_proba(row_scaled)[0]
            confidence = float(max(proba))
            direction  = 1 if proba[1] > proba[0] else -1

            if confidence < cfg.ML_CONFIDENCE_THRESHOLD:
                return 0, confidence

            return direction, confidence

        except Exception as e:
            log.error(f"ML prediction error: {e}")
            return 0, 0.0

    def _load(self):
        """Load saved model from disk if it exists."""
        if os.path.exists(MODEL_PATH) and os.path.exists(SCALER_PATH):
            try:
                self.model  = joblib.load(MODEL_PATH)
                self.scaler = joblib.load(SCALER_PATH)
                log.info("ML model loaded from disk")
            except Exception as e:
                log.warning(f"Could not load saved model: {e}")
