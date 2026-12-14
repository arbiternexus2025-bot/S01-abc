"""
VERTEX VICTOR — S59 Pre-Retest Alert Engine
==========================================
When CRT + LTF FVG locks (BEFORE price retests the FVG):
  alert CRH / CRL / EQ / FVG zone / LIMIT / SL

Limit = FVG midpoint (champion "mid" entry)
SL    = beyond sweep extreme + 0.10 ATR (CTF)
TP    = EQ (primary)

Freshness: FVG must be on one of the last few LTF bars → not late.
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from typing import List, Dict, Any, Optional

from S59_detection import detect_s59_setups, compute_atr

# Ranked live routes (research champions)
ROUTES = [
    # EURUSD dual
    {"rank": 1,  "market": "EURUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 2,  "market": "EURUSD", "htf": "D1", "ltf": "H1",  "label": "D1→H1"},
    # H4→M15 majors + minors
    {"rank": 3,  "market": "GBPUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 4,  "market": "USDJPY", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 5,  "market": "AUDUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 6,  "market": "USDCAD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 7,  "market": "USDCHF", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 8,  "market": "GBPJPY", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 9,  "market": "EURJPY", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 10, "market": "EURGBP", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 11, "market": "AUDJPY", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 12, "market": "GBPAUD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 13, "market": "GBPCAD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 14, "market": "EURAUD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 15, "market": "AUDNZD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 16, "market": "EURCAD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 17, "market": "XAUUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    # optional metal kept if previously strong — user list did not include XAU; omit to match list
]

# FVG age (LTF bars) — only pre-retest window
MAX_FVG_AGE = {"M15": 3, "H1": 2}
SL_BUFFER_ATR = 0.10


def ohlc_to_df(ohlc: dict) -> pd.DataFrame:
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
    return pd.DataFrame({
        "Open": np.asarray(ohlc["open"], dtype=float),
        "High": np.asarray(ohlc["high"], dtype=float),
        "Low": np.asarray(ohlc["low"], dtype=float),
        "Close": np.asarray(ohlc["close"], dtype=float),
    }, index=pd.DatetimeIndex(times))


def _digits(market: str) -> int:
    if market == "XAUUSD":
        return 2
    if "JPY" in market:
        return 3
    return 5


def scan_route(ohlc_htf: dict, ohlc_ltf: dict, route: dict) -> List[dict]:
    if ohlc_htf is None or ohlc_ltf is None:
        return []
    htf = ohlc_to_df(ohlc_htf)
    ltf = ohlc_to_df(ohlc_ltf)
    if len(htf) < 30 or len(ltf) < 200:
        return []

    market = route["market"]
    try:
        setups = detect_s59_setups(
            htf, ltf,
            market=market,
            htf_name=route["htf"],
            ctf_name=route["ltf"],
            min_gap_atr=0.0,
            max_fvg_age_bars=48,
            require_eq_side=True,
        )
    except Exception as e:
        print(f"  [VV] detect error {market} {route['label']}: {e}", flush=True)
        return []

    if not setups:
        return []

    atr = compute_atr(ltf)
    max_age = MAX_FVG_AGE.get(route["ltf"], 2)
    d = _digits(market)
    out: List[dict] = []

    # Only the most recent setups
    for s in setups[-8:]:
        if s.fvg_time is None or s.fvg_mid is None:
            continue
        # Freshness: FVG on last max_age LTF bars
        try:
            if s.fvg_time in ltf.index:
                pos = ltf.index.get_loc(s.fvg_time)
                if not isinstance(pos, (int, np.integer)):
                    pos = int(np.asarray(pos).ravel()[0])
            else:
                pos = int(ltf.index.get_indexer([s.fvg_time], method="nearest")[0])
        except Exception:
            continue
        age = (len(ltf) - 1) - int(pos)
        if age < 0 or age > max_age:
            continue

        # Limit = FVG mid (pre-retest placement)
        limit = float(s.fvg_mid)
        fvg_bot = float(s.fvg_bot)
        fvg_top = float(s.fvg_top)

        # SL beyond sweep extreme + ATR buffer
        atr_v = float(atr.iloc[pos]) if pos < len(atr) and not np.isnan(atr.iloc[pos]) else abs(s.ref_high - s.ref_low) * 0.1
        buf = SL_BUFFER_ATR * atr_v
        if s.direction < 0:  # SELL
            stop = float(s.sweep_extreme) + buf
            side = "SELL"
            # risk for RR display
            risk = stop - limit
            if risk <= 0:
                continue
        else:
            stop = float(s.sweep_extreme) - buf
            side = "BUY"
            risk = limit - stop
            if risk <= 0:
                continue

        tp_eq = float(s.eq)
        tp_full = float(s.ref_low if s.direction < 0 else s.ref_high)
        rr_eq = abs(tp_eq - limit) / risk if risk > 0 else 0.0

        # Skip if limit already traded through aggressively (late)
        last = float(ltf["Close"].iloc[-1])
        last_h = float(ltf["High"].iloc[-1])
        last_l = float(ltf["Low"].iloc[-1])
        if side == "SELL" and last_l < fvg_bot:
            # already cut through whole FVG — too late for clean limit
            continue
        if side == "BUY" and last_h > fvg_top:
            continue

        out.append({
            "strategy": "VERTEX_VICTOR",
            "rank": route["rank"],
            "market": market,
            "htf": route["htf"],
            "ltf": route["ltf"],
            "pair": route["label"],
            "direction": side,
            "crh": round(float(s.ref_high), d),   # Candle Range High
            "crl": round(float(s.ref_low), d),    # Candle Range Low
            "eq": round(float(s.eq), d),
            "sweep_extreme": round(float(s.sweep_extreme), d),
            "fvg_bot": round(fvg_bot, d),
            "fvg_top": round(fvg_top, d),
            "limit": round(limit, d),
            "stop": round(stop, d),
            "tp_eq": round(tp_eq, d),
            "tp_full": round(tp_full, d),
            "rr_eq": round(rr_eq, 2),
            "age_bars": age,
            "last": round(last, d),
            "priority": 1000 - route["rank"],
            "key": (
                f"VV|{market}|{route['htf']}|{route['ltf']}|{side}|"
                f"{round(float(s.ref_high), d)}|{round(float(s.ref_low), d)}|"
                f"{round(fvg_bot, d)}|{round(fvg_top, d)}"
            ),
        })
    return out
