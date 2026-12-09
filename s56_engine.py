"""
S56 LIVE — Pure 3-Candle CRT
============================
HTF Candle1 range → Candle2 sweep+close inside → LTF momentum (+ optional vol)
TP = EQ mid-line (champion) · SL beyond sweep extreme

Ranked champions from research (user shortlist).
Freshness: only alert if LTF confirmation is on the latest closed bars.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from typing import List, Optional, Dict, Any

from S56_CRT_3Candle_detection import detect_crt_setups, confirm_on_ltf, CRTSetup

# User ranked champions (c15 = same setup as parent; keep highest rank only)
# Rank | Market | HTF | LTF | Label
CHAMPIONS = [
    {"rank": 1,  "market": "GBPUSD", "htf": "D1", "ltf": "H1",  "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 3,  "market": "EURUSD", "htf": "D1", "ltf": "H1",  "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 5,  "market": "EURUSD", "htf": "D1", "ltf": "M15", "label": "EQ_PURE",  "require_volume": False, "vol_mult": 1.2},
    {"rank": 6,  "market": "EURUSD", "htf": "D1", "ltf": "M15", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 7,  "market": "GBPUSD", "htf": "H4", "ltf": "M15", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 8,  "market": "EURUSD", "htf": "D1", "ltf": "M30", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 9,  "market": "USDJPY", "htf": "H4", "ltf": "M15", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 11, "market": "EURUSD", "htf": "H4", "ltf": "M15", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 12, "market": "USDCHF", "htf": "H4", "ltf": "M15", "label": "EQ_VOL12", "require_volume": True,  "vol_mult": 1.2},
    {"rank": 13, "market": "EURUSD", "htf": "D1", "ltf": "M30", "label": "EQ_PURE",  "require_volume": False, "vol_mult": 1.2},
    {"rank": 14, "market": "EURUSD", "htf": "D1", "ltf": "H1",  "label": "EQ_PURE",  "require_volume": False, "vol_mult": 1.2},
    {"rank": 15, "market": "EURUSD", "htf": "H4", "ltf": "M15", "label": "EQ_PURE",  "require_volume": False, "vol_mult": 1.2},
]

# Max LTF bars after confirmation still considered "on time"
MAX_AGE = {"M15": 2, "M30": 2, "H1": 1}

# Max bars after HTF sweep to wait for LTF confirm
MAX_LTF_WAIT = {"M15": 48, "M30": 32, "H1": 24}


def ohlc_to_df(ohlc: dict) -> pd.DataFrame:
    n = len(ohlc["close"])
    times = []
    for x in ohlc["time"]:
        try:
            if isinstance(x, (int, float)) and float(x) > 1e9:
                ts = pd.Timestamp(datetime.fromtimestamp(float(x), tz=timezone.utc))
            else:
                ts = pd.Timestamp(x)
            if ts.tzinfo is not None:
                ts = ts.tz_convert("UTC").tz_localize(None)
            times.append(ts)
        except Exception:
            times.append(pd.Timestamp(datetime.utcnow()))
    vol = ohlc.get("volume")
    if vol is None:
        vol = np.maximum(ohlc["high"] - ohlc["low"], 1e-8)
    return pd.DataFrame({
        "Open": np.asarray(ohlc["open"], dtype=float),
        "High": np.asarray(ohlc["high"], dtype=float),
        "Low": np.asarray(ohlc["low"], dtype=float),
        "Close": np.asarray(ohlc["close"], dtype=float),
        "Volume": np.asarray(vol, dtype=float),
    }, index=pd.DatetimeIndex(times))


def scan_champion(
    ohlc_htf: dict,
    ohlc_ltf: dict,
    ch: dict,
) -> List[dict]:
    """Detect + confirm; emit only *fresh* LTF confirmations."""
    if ohlc_htf is None or ohlc_ltf is None:
        return []

    htf = ohlc_to_df(ohlc_htf)
    ltf = ohlc_to_df(ohlc_ltf)
    if len(htf) < 30 or len(ltf) < 40:
        return []

    market = ch["market"]
    digits = 2 if market == "XAUUSD" else (3 if "JPY" in market else 5)
    max_wait = MAX_LTF_WAIT.get(ch["ltf"], 48)
    max_age = MAX_AGE.get(ch["ltf"], 2)

    try:
        raw = detect_crt_setups(htf, min_range_atr=0.5)
    except Exception as e:
        print(f"  [S56] detect error {market} {ch['htf']}: {e}", flush=True)
        return []

    # Only the most recent HTF setups (anti-spam + latency)
    candidates = raw[-6:] if len(raw) > 6 else raw
    out: List[dict] = []

    for s in candidates:
        try:
            c = confirm_on_ltf(
                ltf, s,
                max_bars=max_wait,
                require_volume=ch["require_volume"],
                vol_mult=ch["vol_mult"],
                require_momentum=True,
            )
        except Exception as e:
            print(f"  [S56] confirm error: {e}", flush=True)
            continue
        if c is None or c.entry_time is None:
            continue

        # Freshness: entry must be among last max_age LTF bars
        try:
            # index position of entry_time
            if c.entry_time not in ltf.index:
                # nearest
                pos = int(ltf.index.get_indexer([c.entry_time], method="nearest")[0])
            else:
                pos = int(ltf.index.get_loc(c.entry_time))
                if isinstance(pos, slice):
                    pos = pos.start
                elif not isinstance(pos, (int, np.integer)):
                    pos = int(np.asarray(pos).ravel()[0])
        except Exception:
            continue

        age = (len(ltf) - 1) - pos
        if age < 0 or age > max_age:
            continue

        side = "LONG" if c.direction > 0 else "SHORT"
        if side == "LONG":
            inval_dir = "ABOVE"  # cancel if close back above sweep extreme for long? 
            # SL is beyond sweep extreme (below for long). Invalidation = SL break
            inval_dir = "BELOW"
            invalidation = c.stop
        else:
            inval_dir = "ABOVE"
            invalidation = c.stop

        out.append({
            "strategy": "S56",
            "rank": ch["rank"],
            "market": market,
            "htf": ch["htf"],
            "ltf": ch["ltf"],
            "pair": f"{ch['htf']}→{ch['ltf']}",
            "label": ch["label"],
            "direction": side,
            "ref_high": round(c.ref_high, digits),
            "ref_low": round(c.ref_low, digits),
            "eq": round(c.eq, digits),
            "sweep_extreme": round(c.sweep_extreme, digits),
            "entry": round(float(c.entry_price), digits),
            "stop": round(float(c.stop), digits),
            "target": round(float(c.target), digits),
            "rr": round(float(c.rr), 2) if c.rr else None,
            "vol_ratio": round(float(c.vol_ratio), 2),
            "invalidation": round(float(invalidation), digits),
            "inval_dir": inval_dir,
            "age_bars": age,
            "priority": 1000 - ch["rank"],  # rank 1 highest
            "key": (
                f"S56|{market}|{ch['htf']}|{ch['ltf']}|{ch['label']}|"
                f"{side}|{round(c.ref_high, digits)}|{round(c.ref_low, digits)}"
            ),
        })
    return out
