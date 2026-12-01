"""
CHAMPION BOT — 0.50 Fib L-Structure engine
==========================================
Input : ohlc dict {open, high, low, close, time}, market, tf, piv
Output: list of setup dicts, ready to be formatted and sent.

Pivot detection uses per-target strength (L5R5 or L4R4).
A setup fires only when the 4th pivot is on the last or penultimate closed bar.

Golden Rules enforced here:
  - Rule 1 (invalidation) is embedded in the setup dict (inval level + name)
  - Rule 2 (min leg size) → caller filters by min_leg
  - Rule 3 (TP1 at 0.27)    → baked into setup.tp1
"""
from __future__ import annotations
from typing import List, Optional

import numpy as np
import pandas as pd

FIB_ENTRY = 0.50
FIB_SL    = 0.607
FIB_TP1   = 0.27


def _ohlc_to_df(ohlc: dict) -> pd.DataFrame:
    return pd.DataFrame({
        "time":  pd.to_datetime(ohlc["time"], unit="s"),
        "open":  np.asarray(ohlc["open"],  dtype=float),
        "high":  np.asarray(ohlc["high"],  dtype=float),
        "low":   np.asarray(ohlc["low"],   dtype=float),
        "close": np.asarray(ohlc["close"], dtype=float),
    })


def _find_pivots(df: pd.DataFrame, left: int, right: int) -> pd.DataFrame:
    """Vectorized pivot detection. Confirmed pivots only (no look-ahead on right side)."""
    highs = df["high"].values.astype(float)
    lows  = df["low"].values.astype(float)
    times = df["time"].values
    n = len(df)
    if n < left + right + 1:
        return pd.DataFrame()

    h = pd.Series(highs)
    l = pd.Series(lows)

    l_max_h = h.rolling(left, min_periods=left).max().shift(1).values
    l_min_l = l.rolling(left, min_periods=left).min().shift(1).values

    r_max_h = h[::-1].rolling(right, min_periods=right).max()[::-1].shift(-1).values
    r_min_l = l[::-1].rolling(right, min_periods=right).min()[::-1].shift(-1).values

    is_ph = (highs > l_max_h) & (highs > r_max_h)
    is_pl = (lows  < l_min_l) & (lows  < r_min_l)

    is_ph[:left] = False
    is_ph[n - right:] = False
    is_pl[:left] = False
    is_pl[n - right:] = False

    pivots = []
    for i in np.where(is_ph)[0]:
        pivots.append({"time": times[i], "idx": int(i),
                       "price": float(highs[i]), "type": "H"})
    for i in np.where(is_pl)[0]:
        pivots.append({"time": times[i], "idx": int(i),
                       "price": float(lows[i]),  "type": "L"})

    if not pivots:
        return pd.DataFrame()
    return pd.DataFrame(pivots).sort_values("idx").reset_index(drop=True)


def _check_setup(df: pd.DataFrame, pivots: pd.DataFrame, min_leg: float) -> Optional[dict]:
    if pivots.empty or len(pivots) < 4:
        return None

    pv = pivots.reset_index(drop=True)
    types  = pv["type"].values
    prices = pv["price"].values
    idxs   = pv["idx"].values

    i = len(pv) - 4
    t = (types[i], types[i+1], types[i+2], types[i+3])
    p = [float(prices[i + j]) for j in range(4)]
    idx = int(idxs[i + 3])

    # Freshness: 4th pivot must be on last or penultimate closed bar
    latest_idx = len(df) - 1
    if idx < latest_idx - 1:
        return None

    leg_size = abs(p[0] - p[3])
    if leg_size < min_leg:
        return None

    # SELL: H → L → LH → LL
    if t == ("H", "L", "H", "L") and p[2] < p[0] and p[3] < p[1]:
        entry = p[0] + FIB_ENTRY * (p[3] - p[0])
        sl    = p[0] + FIB_SL    * (p[3] - p[0])
        tp1   = p[0] + FIB_TP1   * (p[3] - p[0])
        return {
            "type": "SELL",
            "entry": entry, "sl": sl, "tp1": tp1,
            "inval": p[3], "inval_name": "L2",
            "leg_size": leg_size,
            "time": df["time"].iloc[idx],
            "H1": p[0], "L1": p[1], "H2": p[2], "L2": p[3],
        }

    # BUY: L → H → HL → HH
    if t == ("L", "H", "L", "H") and p[2] > p[0] and p[3] > p[1]:
        entry = p[0] + FIB_ENTRY * (p[3] - p[0])
        sl    = p[0] + FIB_SL    * (p[3] - p[0])
        tp1   = p[0] + FIB_TP1   * (p[3] - p[0])
        return {
            "type": "BUY",
            "entry": entry, "sl": sl, "tp1": tp1,
            "inval": p[3], "inval_name": "H2",
            "leg_size": leg_size,
            "time": df["time"].iloc[idx],
            "L1": p[0], "H1": p[1], "L2": p[2], "H2": p[3],
        }

    return None


def scan_structure(ohlc: dict, market: str, tf: str, piv: int, min_leg: float) -> List[dict]:
    """
    Return a list of setup dicts (0 or 1) for one (market, tf) pair.
    Each dict contains everything needed to build the alert + dedup key.
    """
    if ohlc is None or len(ohlc.get("close", [])) < (piv * 2 + 5):
        return []

    df = _ohlc_to_df(ohlc)
    pivots = _find_pivots(df, piv, piv)
    setup = _check_setup(df, pivots, min_leg)
    if setup is None:
        return []

    digits = 2 if market == "XAUUSD" else (3 if "JPY" in market else 5)
    last_close = float(df["close"].iloc[-1])

    setup.update({
        "market": market,
        "tf": tf,
        "piv": piv,
        "digits": digits,
        "last_close": round(last_close, digits),
        "pivot_label": f"L{piv}R{piv}",
        "key": (
            f"{market}|{tf}|{setup['type']}|"
            f"{setup['entry']:.{digits}f}|"
            f"{setup['inval']:.{digits}f}"
        ),
    })
    return [setup]
