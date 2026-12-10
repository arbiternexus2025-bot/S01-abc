"""EDGE LAB — biquote OHLC including the *forming* (open) candle for intrabar CRT."""
from __future__ import annotations
import time
import requests
import numpy as np
from datetime import datetime

SYMBOL_MAP = {
    # Majors
    "EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "USDJPY": "USDJPY",
    "USDCHF": "USDCHF", "USDCAD": "USDCAD", "AUDUSD": "AUDUSD", "NZDUSD": "NZDUSD",
    # Minors / crosses
    "EURGBP": "EURGBP", "EURJPY": "EURJPY", "GBPJPY": "GBPJPY",
    "AUDJPY": "AUDJPY", "EURAUD": "EURAUD", "EURCHF": "EURCHF",
    "GBPCHF": "GBPCHF", "AUDNZD": "AUDNZD", "CADJPY": "CADJPY",
    "CHFJPY": "CHFJPY", "EURNZD": "EURNZD", "GBPAUD": "GBPAUD",
    "GBPCAD": "GBPCAD", "NZDJPY": "NZDJPY",
    # Metal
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
_CACHE_TTL = 12.0  # short — need fresh forming bar


def _parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def get_ohlc(market: str, tf: str, limit: int = 30, use_cache: bool = True):
    """
    Returns closed bars + optional forming bar.
    Keys: open/high/low/close/time arrays for CLOSED bars only,
          and forming dict or None: {open, high, low, close, time, is_open}
    """
    key = (market, tf)
    now = time.time()
    if use_cache and key in _CACHE:
        ts, payload = _CACHE[key]
        if now - ts < _CACHE_TTL:
            return payload

    symbol = SYMBOL_MAP.get(market, market)
    interval = INTERVAL_MAP.get(tf)
    if not interval:
        return None

    try:
        r = requests.get(
            f"https://biquote.io/api/{symbol}/ohlc",
            params={"interval": interval, "limit": max(limit, 40)},
            timeout=12,
        )
        data = r.json()
        if "bars" not in data:
            print(f"[DATA] {market} {tf}: {str(data)[:120]}", flush=True)
            return None

        # API often returns newest first
        bars = list(reversed(data["bars"]))
        closed = [b for b in bars if not b.get("isOpen", False)]
        forming_raw = None
        for b in bars:
            if b.get("isOpen", False):
                forming_raw = b
                break
        # If API never marks isOpen, treat last bar as forming when very recent
        if forming_raw is None and bars:
            last = bars[-1]
            t = _parse_time(last.get("openTime", last.get("time", "")))
            # heuristic: if last open is within 1.2x bar duration of now, treat as forming
            secs = {"M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}.get(tf, 3600)
            if t > 0 and (now - t) < secs * 1.15:
                forming_raw = last
                closed = closed[:-1] if closed and closed[-1] is last else [
                    b for b in closed if b is not last
                ]

        if len(closed) < 3:
            print(f"[DATA] {market} {tf}: only {len(closed)} closed bars", flush=True)
            return None

        def arr(key_name, bars_list):
            return np.array([float(b[key_name]) for b in bars_list])

        payload = {
            "open": arr("open", closed),
            "high": arr("high", closed),
            "low": arr("low", closed),
            "close": arr("close", closed),
            "time": np.array([_parse_time(b.get("openTime", b.get("time", ""))) for b in closed]),
            "forming": None,
        }
        if forming_raw is not None:
            payload["forming"] = {
                "open": float(forming_raw["open"]),
                "high": float(forming_raw["high"]),
                "low": float(forming_raw["low"]),
                "close": float(forming_raw["close"]),
                "time": _parse_time(forming_raw.get("openTime", forming_raw.get("time", ""))),
            }
        _CACHE[key] = (now, payload)
        return payload
    except Exception as e:
        print(f"[DATA] {market} {tf}: {e}", flush=True)
        return None


def clear_cache():
    _CACHE.clear()
