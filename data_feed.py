"""VERTEX VICTOR — biquote OHLC feed."""
from __future__ import annotations
import time
import requests
import numpy as np
from datetime import datetime

SYMBOL_MAP = {
    "EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "USDJPY": "USDJPY", "AUDUSD": "AUDUSD",
    "USDCAD": "USDCAD", "USDCHF": "USDCHF", "GBPJPY": "GBPJPY", "EURJPY": "EURJPY",
    "EURGBP": "EURGBP", "AUDJPY": "AUDJPY", "GBPAUD": "GBPAUD", "GBPCAD": "GBPCAD",
    "EURAUD": "EURAUD", "AUDNZD": "AUDNZD", "EURCAD": "EURCAD", "XAUUSD": "XAUUSD",
}

INTERVAL_MAP = {
    "M15": "15m", "H1": "1h", "H4": "4h", "D1": "1d",
}

_CACHE: dict = {}
_CACHE_TTL = 35.0


def _parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def get_ohlc(market: str, tf: str, limit: int = 400, use_cache: bool = True):
    key = (market, tf)
    now = time.time()
    if use_cache and key in _CACHE:
        ts, ohlc = _CACHE[key]
        if now - ts < _CACHE_TTL:
            return ohlc

    symbol = SYMBOL_MAP.get(market, market)
    interval = INTERVAL_MAP.get(tf)
    if not interval:
        return None

    lim = {"D1": 250, "H4": 400, "H1": 400, "M15": 600}.get(tf, limit)

    try:
        r = requests.get(
            f"https://biquote.io/api/{symbol}/ohlc",
            params={"interval": interval, "limit": lim},
            timeout=14,
        )
        data = r.json()
        if "bars" not in data:
            print(f"[DATA] {market} {tf}: {str(data)[:120]}", flush=True)
            return None
        bars = [b for b in data["bars"] if not b.get("isOpen", False)]
        bars = list(reversed(bars))
        need = {"D1": 40, "H4": 80, "H1": 100, "M15": 150}.get(tf, 80)
        if len(bars) < need:
            print(f"[DATA] {market} {tf}: only {len(bars)} bars", flush=True)
            return None
        ohlc = {
            "open": np.array([float(b["open"]) for b in bars]),
            "high": np.array([float(b["high"]) for b in bars]),
            "low": np.array([float(b["low"]) for b in bars]),
            "close": np.array([float(b["close"]) for b in bars]),
            "time": np.array([_parse_time(b.get("openTime", b.get("time", ""))) for b in bars]),
        }
        _CACHE[key] = (now, ohlc)
        return ohlc
    except Exception as e:
        print(f"[DATA] {market} {tf}: {e}", flush=True)
        return None


def clear_cache():
    _CACHE.clear()
