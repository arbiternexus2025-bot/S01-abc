"""EDGE LAB — biquote.io OHLC(+proxy volume) for S56 CRT."""
from __future__ import annotations
import time
import requests
import numpy as np
from datetime import datetime

SYMBOL_MAP = {
    "EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "USDJPY": "USDJPY",
    "USDCHF": "USDCHF", "USDCAD": "USDCAD", "AUDUSD": "AUDUSD", "NZDUSD": "NZDUSD",
    "XAUUSD": "XAUUSD",
}

INTERVAL_MAP = {
    "M15": "15m",
    "M30": "30m",
    "H1": "1h",
    "H4": "4h",
    "D1": "1d",
}

_CACHE: dict = {}
_CACHE_TTL = 40.0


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
        print(f"[DATA] {market} {tf}: unsupported", flush=True)
        return None

    lim = {"D1": 300, "H4": 400, "H1": 400, "M30": 500, "M15": 600}.get(tf, limit)

    try:
        r = requests.get(
            f"https://biquote.io/api/{symbol}/ohlc",
            params={"interval": interval, "limit": lim},
            timeout=15,
        )
        data = r.json()
        if "bars" not in data:
            print(f"[DATA] {market} {tf}: {str(data)[:140]}", flush=True)
            return None
        bars = [b for b in data["bars"] if not b.get("isOpen", False)]
        bars = list(reversed(bars))
        need = {"D1": 50, "H4": 80, "H1": 100, "M30": 120, "M15": 120}.get(tf, 80)
        if len(bars) < need:
            print(f"[DATA] {market} {tf}: only {len(bars)} bars", flush=True)
            return None

        o = np.array([float(b["open"]) for b in bars])
        h = np.array([float(b["high"]) for b in bars])
        l = np.array([float(b["low"]) for b in bars])
        c = np.array([float(b["close"]) for b in bars])
        t = np.array([_parse_time(b.get("openTime", b.get("time", ""))) for b in bars])
        # tick-volume proxy for EQ_VOL filters (biquote has no real volume)
        vol = np.array([
            float(b["volume"]) if b.get("volume") not in (None, 0, "0")
            else max(abs(float(b["high"]) - float(b["low"])), 1e-8)
            * (1.0 + abs(float(b["close"]) - float(b["open"])) / max(abs(float(b["high"]) - float(b["low"])), 1e-8))
            for b in bars
        ])

        ohlc = {"open": o, "high": h, "low": l, "close": c, "time": t, "volume": vol}
        _CACHE[key] = (now, ohlc)
        return ohlc
    except Exception as e:
        print(f"[DATA] {market} {tf}: {e}", flush=True)
        return None


def clear_cache():
    _CACHE.clear()
