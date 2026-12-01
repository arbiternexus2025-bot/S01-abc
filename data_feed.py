"""
CHAMPION BOT — biquote.io data feed
====================================
Fetches OHLC via https://biquote.io/api/{symbol}/ohlc
Returns numpy arrays keyed: open, high, low, close, time (unix seconds).

- 40s TTL cache (matches 45s scan cycle)
- Drops the still-forming bar (isOpen == True)
- Reverses to chronological order (biquote returns newest-first)
"""
from __future__ import annotations
import time
from datetime import datetime

import numpy as np
import requests

SYMBOL_MAP = {
    "XAUUSD": "XAUUSD",
    "USDJPY": "USDJPY",
    "EURUSD": "EURUSD",
    "GBPUSD": "GBPUSD",
    "USDCHF": "USDCHF",
    "USDCAD": "USDCAD",
    "AUDUSD": "AUDUSD",
    "NZDUSD": "NZDUSD",
}

INTERVAL_MAP = {
    "M1":  "1m",
    "M5":  "5m",
    "M15": "15m",
    "M30": "30m",
    "H1":  "1h",
    "H4":  "4h",
    "D1":  "1d",
}

_CACHE: dict = {}
_CACHE_TTL = 40.0
_MIN_BARS  = 50


def _parse_time(s) -> float:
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
        print(f"[DATA] {market} {tf}: unsupported timeframe", flush=True)
        return None

    try:
        r = requests.get(
            f"https://biquote.io/api/{symbol}/ohlc",
            params={"interval": interval, "limit": limit},
            timeout=12,
        )
        r.raise_for_status()
        data = r.json()

        if not isinstance(data, dict) or "bars" not in data:
            print(f"[DATA] {market} {tf}: unexpected response  {str(data)[:120]}", flush=True)
            return None

        bars = [b for b in data["bars"] if not b.get("isOpen", False)]
        bars = list(reversed(bars))

        if len(bars) < _MIN_BARS:
            print(f"[DATA] {market} {tf}: only {len(bars)} closed bars", flush=True)
            return None

        ohlc = {
            "open":  np.array([float(b["open"])  for b in bars], dtype=float),
            "high":  np.array([float(b["high"])  for b in bars], dtype=float),
            "low":   np.array([float(b["low"])   for b in bars], dtype=float),
            "close": np.array([float(b["close"]) for b in bars], dtype=float),
            "time":  np.array(
                [_parse_time(b.get("openTime", b.get("time", ""))) for b in bars],
                dtype=float,
            ),
        }

        _CACHE[key] = (now, ohlc)
        return ohlc

    except requests.HTTPError as e:
        print(f"[DATA] {market} {tf}: HTTP {r.status_code}  {e}", flush=True)
        return None
    except Exception as e:
        print(f"[DATA] {market} {tf}: {e}", flush=True)
        return None


def clear_cache():
    _CACHE.clear()
