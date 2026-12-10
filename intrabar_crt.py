"""
Intrabar CRT — Sweep & Return (no close required)
=================================================
Reference = previous *completed* candle [1] High / Low / EQ

SELL: live high ticks above Ref High, then live price ticks back below Ref High
      (same forming candle) → alert immediately
BUY:  live low ticks below Ref Low, then live price ticks back above Ref Low
      (same forming candle) → alert immediately

State machine is per (market, tf) and resets on each new forming bar.
"""
from __future__ import annotations
from typing import Dict, Optional, List, Any

# Per-key state: track whether the extreme was already swept this bar
# key = "EURUSD|H1"
_STATE: Dict[str, dict] = {}


def _digits(market: str) -> int:
    if market == "XAUUSD":
        return 2
    if "JPY" in market:
        return 3
    return 5


def evaluate(
    market: str,
    tf: str,
    ohlc: dict,
) -> List[dict]:
    """
    Evaluate one market/TF. Returns 0–2 alert dicts (buy and/or sell)
    when sweep+return completes intrabar. No close wait.
    """
    if ohlc is None:
        return []
    forming = ohlc.get("forming")
    if not forming:
        return []  # cannot do true intrabar without forming candle

    highs = ohlc["high"]
    lows = ohlc["low"]
    if len(highs) < 1:
        return []

    # Reference = last completed candle
    ref_high = float(highs[-1])
    ref_low = float(lows[-1])
    eq = (ref_high + ref_low) / 2.0
    ref_time = float(ohlc["time"][-1]) if len(ohlc["time"]) else 0.0

    live_high = float(forming["high"])
    live_low = float(forming["low"])
    live_close = float(forming["close"])  # last traded / mark price proxy
    form_time = float(forming["time"])

    key = f"{market}|{tf}"
    st = _STATE.get(key)
    if st is None or st.get("form_time") != form_time:
        # New candle → reset sweep flags
        st = {
            "form_time": form_time,
            "ref_high": ref_high,
            "ref_low": ref_low,
            "eq": eq,
            "ref_time": ref_time,
            "swept_high": False,
            "swept_low": False,
            "fired_sell": False,
            "fired_buy": False,
        }
        _STATE[key] = st
    else:
        # Keep same reference for the life of this forming bar
        ref_high = st["ref_high"]
        ref_low = st["ref_low"]
        eq = st["eq"]

    # Update sweep flags from live extremes (intrabar)
    if live_high > ref_high:
        st["swept_high"] = True
    if live_low < ref_low:
        st["swept_low"] = True

    d = _digits(market)
    alerts: List[dict] = []

    # SELL: swept high then price back below ref high (use live mark/close)
    if st["swept_high"] and not st["fired_sell"] and live_close < ref_high:
        st["fired_sell"] = True
        alerts.append({
            "strategy": "CRT_INTRA",
            "market": market,
            "tf": tf,
            "direction": "SELL",
            "ref_high": round(ref_high, d),
            "ref_low": round(ref_low, d),
            "eq": round(eq, d),
            "live_price": round(live_close, d),
            "live_high": round(live_high, d),
            "live_low": round(live_low, d),
            "invalidation": round(ref_high, d),
            "inval_dir": "ABOVE",
            "target_hint": round(eq, d),
            "target_full": round(ref_low, d),
            "key": f"CRT_INTRA|{market}|{tf}|SELL|{round(ref_high, d)}|{round(ref_low, d)}|{int(form_time)}",
        })

    # BUY: swept low then price back above ref low
    if st["swept_low"] and not st["fired_buy"] and live_close > ref_low:
        st["fired_buy"] = True
        alerts.append({
            "strategy": "CRT_INTRA",
            "market": market,
            "tf": tf,
            "direction": "BUY",
            "ref_high": round(ref_high, d),
            "ref_low": round(ref_low, d),
            "eq": round(eq, d),
            "live_price": round(live_close, d),
            "live_high": round(live_high, d),
            "live_low": round(live_low, d),
            "invalidation": round(ref_low, d),
            "inval_dir": "BELOW",
            "target_hint": round(eq, d),
            "target_full": round(ref_high, d),
            "key": f"CRT_INTRA|{market}|{tf}|BUY|{round(ref_high, d)}|{round(ref_low, d)}|{int(form_time)}",
        })

    return alerts


def reset_state():
    _STATE.clear()
