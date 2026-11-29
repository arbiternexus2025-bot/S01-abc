"""
EDGE LAB — L5R5 Market Structure Engine
=======================================
Sell = LH + LL sequence (H1 > H2, L1 > L2)
Buy  = HL + HH sequence (L2 > L1, H2 > H1)

Pivots: 5 left + 5 right (confirmed, no look-ahead).
Only *newly confirmed* structures are emitted (anti-late + anti-spam).
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from typing import List, Optional

from Structure_L5R5_detection import StructureDetector, StructureSignal

# After the 4th pivot forms, right=5 bars must close before it is confirmed.
# Age = bars since confirmation. Keep tight so alerts are actionable.
MAX_AGE_AFTER_CONFIRM = {
    "M15": 2,
    "M30": 2,
    "H1": 1,
    "H4": 1,
}

TF_PRIORITY = {"H4": 400, "H1": 300, "M30": 200, "M15": 100}


def _naive_ts(t) -> pd.Timestamp:
    try:
        if isinstance(t, (int, float)) and float(t) > 1e9:
            ts = pd.Timestamp(datetime.fromtimestamp(float(t), tz=timezone.utc))
        else:
            ts = pd.Timestamp(t)
        if ts.tzinfo is not None:
            ts = ts.tz_convert("UTC").tz_localize(None)
        return ts
    except Exception:
        return pd.Timestamp(datetime.utcnow())


def ohlc_to_df(ohlc: dict) -> pd.DataFrame:
    n = len(ohlc["close"])
    times = ohlc.get("time")
    if times is None:
        now = datetime.now(timezone.utc).timestamp()
        times = np.array([now - (n - 1 - i) * 3600 for i in range(n)])
    return pd.DataFrame({
        "Time": [_naive_ts(t) for t in times],
        "Open": np.asarray(ohlc.get("open", ohlc["close"]), dtype=float),
        "High": np.asarray(ohlc["high"], dtype=float),
        "Low": np.asarray(ohlc["low"], dtype=float),
        "Close": np.asarray(ohlc["close"], dtype=float),
    })


def _structure_key(market: str, tf: str, sig: StructureSignal, digits: int) -> str:
    """Fingerprint one completed structure (prevents duplicate Telegram spam)."""
    parts = [
        market,
        tf,
        sig.type,
        f"{sig.H1:.{digits}f}" if sig.H1 is not None else "",
        f"{sig.L1:.{digits}f}" if sig.L1 is not None else "",
        f"{sig.H2:.{digits}f}" if sig.H2 is not None else "",
        f"{sig.L2:.{digits}f}" if sig.L2 is not None else "",
    ]
    return "|".join(parts)


def scan_structure(ohlc: dict, market: str, tf: str, left: int = 5, right: int = 5) -> List[dict]:
    """
    Full re-scan of the series; emit only structures whose *confirmation*
    is still within MAX_AGE_AFTER_CONFIRM bars of the last closed bar.
    """
    if ohlc is None or len(ohlc["close"]) < (left + right + 30):
        return []

    df = ohlc_to_df(ohlc)
    n = len(df)
    det = StructureDetector(left=left, right=right, max_history=max(500, n + 50))
    # Feed entire history once — detector only returns signals as pivots confirm
    sigs = det.update(df)
    if not sigs:
        # Detector only returns *new* vs internal state during one update pass;
        # on a full feed it still emits each structure when the 4th pivot confirms.
        # If empty, try current_bias path via last pivots — already handled in update.
        return []

    digits = 2 if market == "XAUUSD" else (3 if "JPY" in market else 5)
    max_age = MAX_AGE_AFTER_CONFIRM.get(tf, 2)
    out: List[dict] = []

    # Map end_time → approximate bar index for age check
    time_to_i = {pd.Timestamp(df["Time"].iloc[i]): i for i in range(n)}

    for s in sigs:
        # Confirmation bar ≈ pivot end index + right
        end_ts = pd.Timestamp(s.end_time) if s.end_time is not None else None
        if end_ts is None:
            continue
        # find nearest index for end pivot time
        end_idx = time_to_i.get(end_ts)
        if end_idx is None:
            # nearest
            diffs = [(abs((pd.Timestamp(df["Time"].iloc[i]) - end_ts).total_seconds()), i) for i in range(n)]
            end_idx = min(diffs)[1]
        confirm_idx = end_idx + right
        if confirm_idx >= n:
            # not fully confirmed yet on closed bars
            continue
        age = (n - 1) - confirm_idx
        if age < 0 or age > max_age:
            continue

        direction = "SELL" if s.type == "SELL" else "BUY"
        side = "SHORT" if direction == "SELL" else "LONG"
        last = float(df["Close"].iloc[-1])

        # Practical levels for the trader
        if direction == "SELL":
            # Structure points down — invalidation above last HH of structure (H1)
            invalidation = s.H1
            focus_low = s.L2  # last lower low
        else:
            invalidation = s.L1
            focus_low = s.H2

        out.append({
            "strategy": "L5R5",
            "market": market,
            "tf": tf,
            "type": direction,
            "direction": side,
            "H1": round(s.H1, digits) if s.H1 is not None else None,
            "L1": round(s.L1, digits) if s.L1 is not None else None,
            "H2": round(s.H2, digits) if s.H2 is not None else None,
            "L2": round(s.L2, digits) if s.L2 is not None else None,
            "invalidation": round(invalidation, digits) if invalidation is not None else None,
            "last_close": round(last, digits),
            "start": str(s.start_time)[:16] if s.start_time else None,
            "end": str(s.end_time)[:16] if s.end_time else None,
            "pivot": f"L{left}R{right}",
            "age_bars": age,
            "priority": TF_PRIORITY.get(tf, 100),
            "key": _structure_key(market, tf, s, digits),
        })
    return out
