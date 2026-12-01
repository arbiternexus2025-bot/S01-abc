"""
CHAMPION ENGINE — 0.50 Fib L-Structure
======================================
Structure (confirmed pivots) → Fib leg H1/L1 → L2/H2

SELL: H1 → L1 → Lower High (H2) → Lower Low (L2)
BUY : L1 → H1 → Higher Low (L2) → Higher High (H2)

Fib on the impulse leg (extreme start → extreme end):
  SELL leg: H1 (0.0 side high) → L2 (1.0 low)
  BUY  leg: L1 (0.0 side low)  → H2 (1.0 high)

  Entry  = 0.50 retracement
  SL     = 0.607 retracement (beyond entry, against trade)
  TP1    = 0.27  (toward continuation — close 100% here)

No look-ahead: pivot at i is confirmed only after `right` bars close.
"""
from __future__ import annotations
import numpy as np
from typing import List, Optional, Dict, Any

FIB_ENTRY = 0.50
FIB_SL = 0.607
FIB_TP1 = 0.27

# Minimum impulse size (price units)
MIN_LEG = {
    "XAUUSD": 3.0,    # $3
    "USDJPY": 0.15,   # ~15 pips
    "EURUSD": 0.0015, # 15 pips
}

# How many bars after pivot confirmation still count as "fresh"
MAX_AGE = {
    "M1": 3,
    "M5": 2,
    "H1": 1,
}


def find_pivots(high: np.ndarray, low: np.ndarray, left: int, right: int):
    """Confirmed pivots only (no look-ahead)."""
    n = len(high)
    pivots = []
    for i in range(left, n - right):
        window_h = high[i - left: i + right + 1]
        window_l = low[i - left: i + right + 1]
        if high[i] >= np.max(window_h) and high[i] > high[i - 1] and high[i] > high[i + 1]:
            # strict: highest in full window
            if high[i] == np.max(window_h):
                pivots.append({"idx": i, "price": float(high[i]), "type": "H"})
                continue
        if low[i] <= np.min(window_l) and low[i] < low[i - 1] and low[i] < low[i + 1]:
            if low[i] == np.min(window_l):
                pivots.append({"idx": i, "price": float(low[i]), "type": "L"})
    return pivots


def _clean_alternating(pivots: List[dict]) -> List[dict]:
    clean = []
    for p in pivots:
        if not clean or clean[-1]["type"] != p["type"]:
            clean.append(p)
        else:
            if p["type"] == "H" and p["price"] > clean[-1]["price"]:
                clean[-1] = p
            elif p["type"] == "L" and p["price"] < clean[-1]["price"]:
                clean[-1] = p
    return clean


def _fib_sell(h1: float, l2: float) -> Dict[str, float]:
    """Impulse high→low. Retrace up for sell entry."""
    span = h1 - l2
    return {
        "entry": l2 + FIB_ENTRY * span,
        "sl": l2 + FIB_SL * span,
        "tp1": l2 + FIB_TP1 * span,
        "inval": l2,
        "inval_name": "L2",
        "leg": span,
    }


def _fib_buy(l1: float, h2: float) -> Dict[str, float]:
    """Impulse low→high. Retrace down for buy entry."""
    span = h2 - l1
    return {
        "entry": h2 - FIB_ENTRY * span,  # = l1 + 0.50*span
        "sl": h2 - FIB_SL * span,        # below entry
        "tp1": h2 - FIB_TP1 * span,      # above entry toward H2
        "inval": h2,
        "inval_name": "H2",
        "leg": span,
    }


def detect_setup(
    ohlc: dict,
    market: str,
    tf: str,
    pivot: int,
) -> Optional[Dict[str, Any]]:
    """
    Return one fresh setup dict or None.
    Fresh = 4th pivot confirmed within MAX_AGE bars of last closed bar.
    """
    h = np.asarray(ohlc["high"], dtype=float)
    l = np.asarray(ohlc["low"], dtype=float)
    c = np.asarray(ohlc["close"], dtype=float)
    n = len(c)
    if n < pivot * 2 + 30:
        return None

    pivots = _clean_alternating(find_pivots(h, l, pivot, pivot))
    if len(pivots) < 4:
        return None

    a, b, c4, d = pivots[-4:]
    # Confirmation bar of 4th pivot
    confirm_idx = d["idx"] + pivot
    if confirm_idx >= n:
        return None
    age = (n - 1) - confirm_idx
    max_age = MAX_AGE.get(tf, 2)
    if age < 0 or age > max_age:
        return None

    digits = 2 if market == "XAUUSD" else (3 if "JPY" in market else 5)
    min_leg = MIN_LEG.get(market, 0.0015)

    setup = None
    # SELL: H L H L with LH + LL
    if (
        a["type"] == "H" and b["type"] == "L" and c4["type"] == "H" and d["type"] == "L"
        and c4["price"] < a["price"] and d["price"] < b["price"]
    ):
        fib = _fib_sell(a["price"], d["price"])
        if fib["leg"] < min_leg:
            return None
        # SL must be above entry for sell
        if not (fib["sl"] > fib["entry"] > fib["tp1"]):
            return None
        setup = {
            "type": "SELL",
            "H1": round(a["price"], digits),
            "L1": round(b["price"], digits),
            "H2": round(c4["price"], digits),
            "L2": round(d["price"], digits),
            "entry": round(fib["entry"], digits),
            "sl": round(fib["sl"], digits),
            "tp1": round(fib["tp1"], digits),
            "inval": round(fib["inval"], digits),
            "inval_name": "L2",
            "inval_dir": "BELOW",  # cancel if close beyond L2 (past 0.0 extreme)
            "leg": round(fib["leg"], digits),
        }

    # BUY: L H L H with HL + HH
    elif (
        a["type"] == "L" and b["type"] == "H" and c4["type"] == "L" and d["type"] == "H"
        and c4["price"] > a["price"] and d["price"] > b["price"]
    ):
        fib = _fib_buy(a["price"], d["price"])
        if fib["leg"] < min_leg:
            return None
        if not (fib["sl"] < fib["entry"] < fib["tp1"]):
            return None
        setup = {
            "type": "BUY",
            "L1": round(a["price"], digits),
            "H1": round(b["price"], digits),
            "L2": round(c4["price"], digits),
            "H2": round(d["price"], digits),
            "entry": round(fib["entry"], digits),
            "sl": round(fib["sl"], digits),
            "tp1": round(fib["tp1"], digits),
            "inval": round(fib["inval"], digits),
            "inval_name": "H2",
            "inval_dir": "ABOVE",
            "leg": round(fib["leg"], digits),
        }

    if setup is None:
        return None

    setup.update({
        "market": market,
        "tf": tf,
        "pivot": pivot,
        "age_bars": age,
        "last_close": round(float(c[-1]), digits),
        "key": f"{market}|{tf}|{setup['type']}|{setup['entry']}|{setup['inval']}",
    })
    return setup


# 5 champions from the playbook
CHAMPIONS = [
    {"market": "XAUUSD", "tf": "M5", "piv": 5},
    {"market": "XAUUSD", "tf": "H1", "piv": 5},
    {"market": "XAUUSD", "tf": "M1", "piv": 5},
    {"market": "USDJPY", "tf": "H1", "piv": 4},
    {"market": "EURUSD", "tf": "H1", "piv": 4},
]
