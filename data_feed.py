"""VERTEX VICTOR — biquote OHLC with forming bar (intrabar HTF)."""
from __future__ import annotations
import time
import requests
import numpy as np
from datetime import datetime

SYMBOL_MAP = {
    "EURUSD": "EURUSD", "GBPUSD": "GBPUSD", "USDJPY": "USDJPY",
    "EURJPY": "EURJPY", "EURGBP": "EURGBP", "GBPCAD": "GBPCAD", "AUDCAD": "AUDCAD",
}

INTERVAL_MAP = {
    "M5": "5m",
    "M15": "15m",
    "H1": "1h",
    "H4": "4h",
}

_CACHE: dict = {}
_CACHE_TTL = 20.0

_TF_SECS = {"M5": 300, "M15": 900, "H1": 3600, "H4": 14400}


def _parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def get_ohlc(market: str, tf: str, limit: int = 400, use_cache: bool = True):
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

    lim = {"H4": 300, "H1": 400, "M15": 500, "M5": 600}.get(tf, limit)
    try:
        r = requests.get(
            f"https://biquote.io/api/{symbol}/ohlc",
            params={"interval": interval, "limit": lim},
            timeout=14,
        )
        data = r.json()
        if "bars" not in data:
            print(f"[DATA] {market} {tf}: {str(data)[:140]}", flush=True)
            return None

        bars = list(reversed(data["bars"]))
        closed = [b for b in bars if not b.get("isOpen", False)]
        forming_raw = next((b for b in bars if b.get("isOpen", False)), None)

        if forming_raw is None and bars:
            last = bars[-1]
            t = _parse_time(last.get("openTime", last.get("time", "")))
            secs = _TF_SECS.get(tf, 3600)
            if t > 0 and (now - t) < secs * 1.12:
                forming_raw = last
                closed = [b for b in closed if b is not last]

        need = {"H4": 40, "H1": 60, "M15": 120, "M5": 150}.get(tf, 80)
        if len(closed) < need:
            print(f"[DATA] {market} {tf}: only {len(closed)} closed", flush=True)
            return None

        def col(name, src):
            return np.array([float(b[name]) for b in src])

        payload = {
            "open": col("open", closed),
            "high": col("high", closed),
            "low": col("low", closed),
            "close": col("close", closed),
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
