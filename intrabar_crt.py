"""
D1 Intrabar CRT + H1 Unmitigated FVG
===================================
Phase 1 — D1: prev completed day = reference High/Low/EQ
  SELL: forming day ticks above Ref High, then live price back below Ref High
  BUY:  forming day ticks below Ref Low,  then live price back above Ref Low
  (no D1 close required)

Phase 2 — H1 FVG after the D1 sweep, still unmitigated:
  Bullish FVG (for BUY):  low[i]  > high[i-2]
  Bearish FVG (for SELL): high[i] < low[i-2]
  Must form after sweep time; not yet filled by later H1 bars.
  Prefer FVGs on the correct side of EQ (sell → premium / buy → discount).

Phase 3 — Alert only when Phase 1 is true AND matching unmitigated H1 FVG exists.
"""
from __future__ import annotations
import numpy as np
from typing import Dict, List, Optional, Any

_STATE: Dict[str, dict] = {}


def _digits(market: str) -> int:
    if market == "XAUUSD":
        return 2
    if "JPY" in market:
        return 3
    return 5


def _find_fvgs(
    high: np.ndarray,
    low: np.ndarray,
    times: np.ndarray,
    after_time: float,
    direction: int,
    min_gap: float = 0.0,
) -> List[dict]:
    """
    direction +1 → bullish FVG, -1 → bearish FVG.
    i is the third candle of the pattern (newest of the three closed bars).
    """
    n = len(high)
    out = []
    for i in range(2, n):
        t = float(times[i])
        if after_time > 0 and t < after_time:
            continue
        if direction > 0:
            # Bullish: gap between high[i-2] and low[i]
            if low[i] > high[i - 2]:
                gap = float(low[i] - high[i - 2])
                if gap < min_gap:
                    continue
                bot, top = float(high[i - 2]), float(low[i])
                out.append({"i": i, "time": t, "bot": bot, "top": top, "dir": 1, "gap": gap})
        else:
            if high[i] < low[i - 2]:
                gap = float(low[i - 2] - high[i])
                if gap < min_gap:
                    continue
                bot, top = float(high[i]), float(low[i - 2])
                out.append({"i": i, "time": t, "bot": bot, "top": top, "dir": -1, "gap": gap})
    return out


def _is_mitigated(fvg: dict, high: np.ndarray, low: np.ndarray) -> bool:
    """Filled if any later bar fully trades through the gap."""
    i = fvg["i"]
    bot, top = fvg["bot"], fvg["top"]
    for j in range(i + 1, len(high)):
        if fvg["dir"] > 0:
            # bullish gap filled if price trades down through bot
            if low[j] <= bot:
                return True
        else:
            if high[j] >= top:
                return True
    return False


def _pick_fvg(
    fvgs: List[dict],
    high: np.ndarray,
    low: np.ndarray,
    eq: float,
    direction: int,
    ref_high: float,
    ref_low: float,
) -> Optional[dict]:
    """Prefer unmitigated FVG on correct side of EQ, inside CRT range band."""
    good = []
    for f in fvgs:
        if _is_mitigated(f, high, low):
            continue
        mid = (f["bot"] + f["top"]) / 2.0
        # side of EQ
        if direction > 0 and mid > eq:
            continue  # buy wants discount
        if direction < 0 and mid < eq:
            continue  # sell wants premium
        # loosely inside / near CRT range
        if mid < ref_low - (ref_high - ref_low) or mid > ref_high + (ref_high - ref_low):
            continue
        good.append(f)
    if not good:
        # fallback: any unmitigated directional FVG after sweep
        good = [f for f in fvgs if not _is_mitigated(f, high, low)]
    if not good:
        return None
    # newest FVG
    return max(good, key=lambda x: x["i"])


def evaluate(market: str, ohlc_d1: dict, ohlc_h1: dict) -> List[dict]:
    if ohlc_d1 is None or ohlc_h1 is None:
        return []
    forming = ohlc_d1.get("forming")
    if not forming:
        return []
    if len(ohlc_d1["high"]) < 1 or len(ohlc_h1["close"]) < 10:
        return []

    ref_high = float(ohlc_d1["high"][-1])
    ref_low = float(ohlc_d1["low"][-1])
    eq = (ref_high + ref_low) / 2.0
    form_time = float(forming["time"])
    live_high = float(forming["high"])
    live_low = float(forming["low"])
    live_px = float(forming["close"])

    key = f"{market}|D1"
    st = _STATE.get(key)
    if st is None or st.get("form_time") != form_time:
        st = {
            "form_time": form_time,
            "ref_high": ref_high,
            "ref_low": ref_low,
            "eq": eq,
            "swept_high": False,
            "swept_low": False,
            "sweep_high_time": 0.0,
            "sweep_low_time": 0.0,
            "fired_sell": False,
            "fired_buy": False,
        }
        _STATE[key] = st
    else:
        ref_high = st["ref_high"]
        ref_low = st["ref_low"]
        eq = st["eq"]

    now_ts = form_time  # proxy
    # Phase 1 — track sweeps (intrabar)
    if live_high > ref_high:
        if not st["swept_high"]:
            st["sweep_high_time"] = now_ts
        st["swept_high"] = True
    if live_low < ref_low:
        if not st["swept_low"]:
            st["sweep_low_time"] = now_ts
        st["swept_low"] = True

    d1_sell = st["swept_high"] and live_px < ref_high
    d1_buy = st["swept_low"] and live_px > ref_low

    if not d1_sell and not d1_buy:
        return []

    h = np.asarray(ohlc_h1["high"], dtype=float)
    l = np.asarray(ohlc_h1["low"], dtype=float)
    t = np.asarray(ohlc_h1["time"], dtype=float)
    # include forming H1 extremes for mitigation freshness only on closed FVGs
    min_gap = (ref_high - ref_low) * 0.02  # tiny filter vs daily range

    d = _digits(market)
    alerts: List[dict] = []

    def pack(direction: str, fvg: dict) -> dict:
        side = direction
        return {
            "strategy": "CRT_D1_H1FVG",
            "market": market,
            "tf": "D1→H1",
            "direction": side,
            "ref_high": round(ref_high, d),
            "ref_low": round(ref_low, d),
            "eq": round(eq, d),
            "live_price": round(live_px, d),
            "live_high": round(live_high, d),
            "live_low": round(live_low, d),
            "fvg_bot": round(fvg["bot"], d),
            "fvg_top": round(fvg["top"], d),
            "fvg_gap": round(fvg["gap"], d),
            "invalidation": round(ref_high if side == "SELL" else ref_low, d),
            "inval_dir": "ABOVE" if side == "SELL" else "BELOW",
            "target_eq": round(eq, d),
            "target_full": round(ref_low if side == "SELL" else ref_high, d),
            "key": (
                f"CRT_D1_H1FVG|{market}|{side}|"
                f"{round(ref_high, d)}|{round(ref_low, d)}|{int(form_time)}|"
                f"{round(fvg['bot'], d)}|{round(fvg['top'], d)}"
            ),
        }

    # Phase 2+3 SELL
    if d1_sell and not st["fired_sell"]:
        after = st["sweep_high_time"] or form_time
        fvgs = _find_fvgs(h, l, t, after_time=after - 3600, direction=-1, min_gap=min_gap)
        # allow FVG slightly before exact poll moment (sweep may be mid-hour)
        fvg = _pick_fvg(fvgs, h, l, eq, -1, ref_high, ref_low)
        if fvg is not None:
            st["fired_sell"] = True
            alerts.append(pack("SELL", fvg))

    # Phase 2+3 BUY
    if d1_buy and not st["fired_buy"]:
        after = st["sweep_low_time"] or form_time
        fvgs = _find_fvgs(h, l, t, after_time=after - 3600, direction=1, min_gap=min_gap)
        fvg = _pick_fvg(fvgs, h, l, eq, 1, ref_high, ref_low)
        if fvg is not None:
            st["fired_buy"] = True
            alerts.append(pack("BUY", fvg))

    return alerts


def reset_state():
    _STATE.clear()
