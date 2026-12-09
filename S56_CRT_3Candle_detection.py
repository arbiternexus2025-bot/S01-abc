#!/usr/bin/env python3
"""
S56 — Pure 3-Candle CRT Detection Module
========================================
Candle Range Theory (3-Candle formalization from Strategy 2 screenshots)

Rules (no look-ahead):
1. HTF Candle 1 defines the reference range (High / Low / EQ midpoint)
2. HTF Candle 2 immediately after sweeps one extreme of Candle 1
   AND closes back inside the Candle 1 range → setup is locked
3. Direction:
     - Sweep of high + close inside → SHORT (target = Candle 1 Low or EQ)
     - Sweep of low  + close inside → LONG  (target = Candle 1 High or EQ)
4. LTF confirmation (after Candle 2 close):
     - Directional momentum candle (close in trade direction)
     - Optional: Volume expansion (Volume > SMA(Volume, 20) * vol_mult)
5. Entry at close of confirming LTF candle
6. SL beyond the sweep extreme
7. TP options:
     - "eq"   → 50% midpoint of Candle 1 (primary champion target)
     - "full" → opposite extreme of Candle 1

Author: Edge Lab Research
Validated: 2026-12-08 / 2026-12-09
Champions: D1→M15/M30/H1 EQ and H4→M15/M30 EQ across majors
"""

from __future__ import annotations
import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Tuple
from pathlib import Path

# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------

@dataclass
class CRTSetup:
    """A confirmed 3-Candle CRT setup."""
    ref_time: pd.Timestamp          # Candle 1 open time
    sweep_time: pd.Timestamp        # Candle 2 open time
    ref_high: float
    ref_low: float
    eq: float                       # 50% midpoint
    direction: int                  # +1 long, -1 short
    sweep_extreme: float            # the extreme that was swept
    # Filled after LTF confirmation
    entry_time: Optional[pd.Timestamp] = None
    entry_price: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None
    rr: Optional[float] = None
    vol_ratio: float = 0.0
    label: str = ""

@dataclass
class TradeResult:
    setup: CRTSetup
    exit_time: Optional[pd.Timestamp] = None
    exit_price: Optional[float] = None
    r_multiple: Optional[float] = None
    reason: str = ""

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def compute_atr(high: np.ndarray, low: np.ndarray, close: np.ndarray, length: int = 14) -> np.ndarray:
    n = len(close)
    tr = np.empty(n)
    tr[0] = high[0] - low[0]
    for i in range(1, n):
        tr[i] = max(high[i] - low[i], abs(high[i] - close[i-1]), abs(low[i] - close[i-1]))
    atr = np.full(n, np.nan)
    if n < length:
        return atr
    atr[length-1] = np.mean(tr[:length])
    for i in range(length, n):
        atr[i] = (atr[i-1] * (length-1) + tr[i]) / length
    return atr

# ---------------------------------------------------------------------------
# Core Detection
# ---------------------------------------------------------------------------

def detect_crt_setups(
    htf: pd.DataFrame,
    min_range_atr: float = 0.5,
    atr_length: int = 14,
) -> List[CRTSetup]:
    """
    Detect pure 3-Candle CRT setups on HTF.
    
    Parameters
    ----------
    htf : DataFrame with columns Open, High, Low, Close (DatetimeIndex)
    min_range_atr : minimum Candle 1 range as multiple of ATR (0 = disabled)
    
    Returns
    -------
    List of CRTSetup (direction locked, no entry yet)
    """
    required = {"Open", "High", "Low", "Close"}
    if not required.issubset(htf.columns):
        raise ValueError(f"htf must contain {required}")

    highs = htf["High"].values
    lows  = htf["Low"].values
    closes = htf["Close"].values
    times = htf.index
    atr = compute_atr(highs, lows, closes, atr_length)
    n = len(htf)
    setups: List[CRTSetup] = []

    for i in range(1, n - 1):
        c1_h, c1_l = highs[i-1], lows[i-1]
        c1_range = c1_h - c1_l
        if c1_range <= 0:
            continue
        if min_range_atr > 0 and not np.isnan(atr[i-1]):
            if c1_range < min_range_atr * atr[i-1]:
                continue

        c2_h, c2_l, c2_c = highs[i], lows[i], closes[i]

        # Sweep high of Candle 1 + close back inside → SHORT
        if c2_h > c1_h and c1_l <= c2_c <= c1_h:
            setups.append(CRTSetup(
                ref_time=times[i-1],
                sweep_time=times[i],
                ref_high=float(c1_h),
                ref_low=float(c1_l),
                eq=(float(c1_h) + float(c1_l)) / 2.0,
                direction=-1,
                sweep_extreme=float(c2_h),
            ))
        # Sweep low of Candle 1 + close back inside → LONG
        elif c2_l < c1_l and c1_l <= c2_c <= c1_h:
            setups.append(CRTSetup(
                ref_time=times[i-1],
                sweep_time=times[i],
                ref_high=float(c1_h),
                ref_low=float(c1_l),
                eq=(float(c1_h) + float(c1_l)) / 2.0,
                direction=+1,
                sweep_extreme=float(c2_l),
            ))
    return setups


def confirm_on_ltf(
    ltf: pd.DataFrame,
    setup: CRTSetup,
    max_bars: int = 64,
    require_volume: bool = True,
    vol_mult: float = 1.2,
    require_momentum: bool = True,
) -> Optional[CRTSetup]:
    """
    Look for LTF confirmation after the HTF sweep candle.
    Returns a new CRTSetup with entry fields filled, or None.
    """
    after = ltf[ltf.index > setup.sweep_time].head(max_bars)
    if len(after) < 1:
        return None

    vol_sma = ltf["Volume"].rolling(20, min_periods=5).mean() if "Volume" in ltf.columns else None

    for t, bar in after.iterrows():
        # Momentum close filter
        if require_momentum:
            if setup.direction > 0 and bar["Close"] <= bar["Open"]:
                continue
            if setup.direction < 0 and bar["Close"] >= bar["Open"]:
                continue

        vol_ratio = 1.0
        if require_volume and vol_sma is not None:
            sma = vol_sma.loc[t] if t in vol_sma.index else np.nan
            if np.isnan(sma) or sma <= 0:
                continue
            vol_ratio = float(bar["Volume"] / sma)
            if vol_ratio < vol_mult:
                continue

        # Confirmation found
        entry = float(bar["Close"])
        sl = setup.sweep_extreme - 1e-5 if setup.direction > 0 else setup.sweep_extreme + 1e-5
        risk = abs(entry - sl)
        if risk <= 1e-8:
            return None

        # Default to EQ target (champion)
        tp = setup.eq
        if (setup.direction > 0 and tp <= entry) or (setup.direction < 0 and tp >= entry):
            # Fall back to full range if EQ already passed
            tp = setup.ref_high if setup.direction > 0 else setup.ref_low
            if (setup.direction > 0 and tp <= entry) or (setup.direction < 0 and tp >= entry):
                return None

        rr = abs(tp - entry) / risk
        if rr < 0.6:
            return None

        confirmed = CRTSetup(
            ref_time=setup.ref_time,
            sweep_time=setup.sweep_time,
            ref_high=setup.ref_high,
            ref_low=setup.ref_low,
            eq=setup.eq,
            direction=setup.direction,
            sweep_extreme=setup.sweep_extreme,
            entry_time=t,
            entry_price=entry,
            stop=sl,
            target=tp,
            rr=rr,
            vol_ratio=vol_ratio,
        )
        return confirmed
    return None


def run_detection(
    htf: pd.DataFrame,
    ltf: pd.DataFrame,
    min_range_atr: float = 0.5,
    require_volume: bool = True,
    vol_mult: float = 1.2,
    max_ltf_bars: int = 64,
    tp_mode: str = "eq",          # "eq" or "full"
) -> List[CRTSetup]:
    """
    Full pipeline: detect HTF 3-Candle setups → confirm on LTF → return ready trades.
    
    Parameters
    ----------
    htf, ltf : OHLCV DataFrames with DatetimeIndex
    min_range_atr : filter weak HTF ranges
    require_volume : use volume expansion filter on LTF
    vol_mult : volume multiple of SMA(20)
    max_ltf_bars : maximum bars to wait for confirmation
    tp_mode : "eq" (50% midpoint — recommended) or "full"
    
    Returns
    -------
    List of confirmed CRTSetup with entry/stop/target filled
    """
    raw = detect_crt_setups(htf, min_range_atr=min_range_atr)
    confirmed = []
    for s in raw:
        c = confirm_on_ltf(
            ltf, s,
            max_bars=max_ltf_bars,
            require_volume=require_volume,
            vol_mult=vol_mult,
            require_momentum=True,
        )
        if c is None:
            continue
        # Override target if user wants full range
        if tp_mode == "full":
            c.target = c.ref_high if c.direction > 0 else c.ref_low
            risk = abs(c.entry_price - c.stop)
            c.rr = abs(c.target - c.entry_price) / risk if risk > 0 else 0
        confirmed.append(c)
    return confirmed


# ---------------------------------------------------------------------------
# Convenience: load + detect for a pair/TF combo
# ---------------------------------------------------------------------------

def load_ohlcv(path: str | Path) -> pd.DataFrame:
    """Load Edge Lab style CSV (Time Open High Low Close Volume [Extra])."""
    path = Path(path)
    df = pd.read_csv(path, sep="\t", header=0,
                     names=["Time","Open","High","Low","Close","Volume","Extra"],
                     index_col=False)
    df["Time"] = pd.to_datetime(df["Time"])
    df = df.set_index("Time").sort_index()
    df = df[~df.index.duplicated(keep="first")]
    return df[["Open","High","Low","Close","Volume"]].astype(float)


# ---------------------------------------------------------------------------
# Champion configurations (from full research)
# ---------------------------------------------------------------------------

CHAMPIONS = [
    # Rank, Pair, HTF, LTF, Label, typical ExpR range
    {"rank": 1, "pair": "EURUSD", "htf": "D1", "ltf": "M15", "label": "EQ_PURE",   "note": "Highest ExpR"},
    {"rank": 2, "pair": "EURUSD", "htf": "D1", "ltf": "M15", "label": "EQ_VOL12",  "note": "High WR + volume"},
    {"rank": 3, "pair": "EURUSD", "htf": "D1", "ltf": "M30", "label": "EQ_VOL12",  "note": "Balanced frequency"},
    {"rank": 4, "pair": "EURUSD", "htf": "D1", "ltf": "H1",  "label": "EQ_PURE",   "note": "Very stable"},
    {"rank": 5, "pair": "EURUSD", "htf": "H4", "ltf": "M15", "label": "EQ_PURE",   "note": "High frequency quality"},
    # Additional strong from prior focused runs
    {"rank": 6, "pair": "GBPUSD", "htf": "D1", "ltf": "H1",  "label": "EQ_VOL12",  "note": "Prior S56 top"},
    {"rank": 7, "pair": "GBPUSD", "htf": "H4", "ltf": "M15", "label": "EQ_VOL12",  "note": "Prior S56 top"},
]

if __name__ == "__main__":
    print("S56 Pure 3-Candle CRT Detection Module")
    print("Champions (see CHAMPIONS list):")
    for c in CHAMPIONS:
        print(f"  #{c['rank']} {c['pair']} {c['htf']}→{c['ltf']} {c['label']} — {c['note']}")
    print("\nUsage:")
    print("  from S56_CRT_3Candle_detection import run_detection, load_ohlcv")
    print("  htf = load_ohlcv('EURUSD_D1.csv')")
    print("  ltf = load_ohlcv('EURUSD_M15.csv')")
    print("  trades = run_detection(htf, ltf, tp_mode='eq', require_volume=False)")
