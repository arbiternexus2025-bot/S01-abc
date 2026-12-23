"""
VERTEX VICTOR — Intrabar CRT + LTF FVG
=====================================
HTF reference = previous completed candle (CRH / CRL / EQ)
HTF follow-up = forming candle:
  As soon as price sweeps then re-enters [CRL, CRH], setup is armed
  (NO HTF close required)

LTF: unmitigated directional FVG → pre-retest LIMIT alert

Routes:
  H4→M15  — EURUSD, AUDCAD, EURJPY, GBPUSD, EURGBP, GBPCAD
  H1→M5   — EURUSD, GBPUSD, USDJPY
"""
from __future__ import annotations
import numpy as np
import pandas as pd
from datetime import datetime, timezone
from typing import List, Optional, Dict

from S59_detection import find_fvgs, is_mitigated, compute_atr

ROUTES = [
    # H4 → M15
    {"rank": 1, "market": "EURUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 2, "market": "AUDCAD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 3, "market": "EURJPY", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 4, "market": "GBPUSD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 5, "market": "EURGBP", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    {"rank": 6, "market": "GBPCAD", "htf": "H4", "ltf": "M15", "label": "H4→M15"},
    # H1 → M5
    {"rank": 7, "market": "EURUSD", "htf": "H1", "ltf": "M5",  "label": "H1→M5"},
    {"rank": 8, "market": "GBPUSD", "htf": "H1", "ltf": "M5",  "label": "H1→M5"},
    {"rank": 9, "market": "USDJPY", "htf": "H1", "ltf": "M5",  "label": "H1→M5"},
]

# FVG freshness (LTF bars)
MAX_FVG_AGE = {"M15": 8, "M5": 12}
SL_BUFFER_ATR = 0.10
REQUIRE_EQ_SIDE = True

# State per market|HTF forming bar
_STATE: Dict[str, dict] = {}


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
    return 3 if "JPY" in market else 5


def _pick_fvg(
    ltf: pd.DataFrame,
    after_ts: float,
    direction: int,
    eq: float,
    max_age: int,
) -> Optional[dict]:
    ch = ltf["High"].values
    cl = ltf["Low"].values
    ct = ltf.index
    fvgs = find_fvgs(ch, cl, ct.values, direction, min_gap=0.0)

    for f in fvgs:
        try:
            ft = pd.Timestamp(f["time"])
            if ft.tzinfo is not None:
                ft = ft.tz_convert("UTC").tz_localize(None)
            ft_epoch = ft.timestamp()
        except Exception:
            continue
        if after_ts > 0 and ft_epoch < after_ts - 1800:
            continue
        if is_mitigated(f, ch, cl):
            continue
        mid = (f["bot"] + f["top"]) / 2.0
        if REQUIRE_EQ_SIDE:
            if direction < 0 and mid < eq:
                continue
            if direction > 0 and mid > eq:
                continue
        try:
            if ft in ltf.index:
                pos = ltf.index.get_loc(ft)
                if not isinstance(pos, (int, np.integer)):
                    pos = int(np.asarray(pos).ravel()[0])
            else:
                pos = int(ltf.index.get_indexer([ft], method="nearest")[0])
        except Exception:
            continue
        age = (len(ltf) - 1) - int(pos)
        if age < 0 or age > max_age:
            continue
        f["age"] = age
        f["pos"] = int(pos)
        f["mid"] = mid
        return f
    return None


def scan_route(ohlc_htf: dict, ohlc_ltf: dict, route: dict) -> List[dict]:
    if ohlc_htf is None or ohlc_ltf is None:
        return []
    forming = ohlc_htf.get("forming")
    if not forming:
        return []
    if len(ohlc_htf["high"]) < 2:
        return []
    need_ltf = 80 if route["ltf"] == "M5" else 100
    if len(ohlc_ltf.get("close", [])) < need_ltf:
        return []

    market = route["market"]
    htf_name = route["htf"]
    ltf_name = route["ltf"]

    crh = float(ohlc_htf["high"][-1])
    crl = float(ohlc_htf["low"][-1])
    if crh <= crl:
        return []
    eq = (crh + crl) / 2.0
    ref_time = float(ohlc_htf["time"][-1])

    live_h = float(forming["high"])
    live_l = float(forming["low"])
    live_px = float(forming["close"])
    form_time = float(forming["time"])

    sk = f"{market}|{htf_name}"
    st = _STATE.get(sk)
    if st is None or st.get("form_time") != form_time:
        st = {
            "form_time": form_time,
            "crh": crh,
            "crl": crl,
            "eq": eq,
            "ref_time": ref_time,
            "swept_high": False,
            "swept_low": False,
            "sweep_high_ext": crh,
            "sweep_low_ext": crl,
            "returned_sell": False,
            "returned_buy": False,
            "fired_sell": False,
            "fired_buy": False,
        }
        _STATE[sk] = st
    else:
        crh, crl, eq = st["crh"], st["crl"], st["eq"]

    # Sweep tracking
    if live_h > crh:
        st["swept_high"] = True
        st["sweep_high_ext"] = max(st["sweep_high_ext"], live_h)
    if live_l < crl:
        st["swept_low"] = True
        st["sweep_low_ext"] = min(st["sweep_low_ext"], live_l)

    # Re-enter [CRL, CRH] — arm (no HTF close)
    if st["swept_high"] and crl <= live_px <= crh:
        st["returned_sell"] = True
    if st["swept_low"] and crl <= live_px <= crh:
        st["returned_buy"] = True

    ltf = ohlc_to_df(ohlc_ltf)
    atr = compute_atr(ltf)
    d = _digits(market)
    max_age = MAX_FVG_AGE.get(ltf_name, 8)
    out: List[dict] = []

    def pack(side: str, sweep_ext: float, fvg: dict) -> Optional[dict]:
        limit = float(fvg["mid"])
        fvg_bot, fvg_top = float(fvg["bot"]), float(fvg["top"])
        pos = fvg["pos"]
        atr_v = float(atr.iloc[pos]) if pos < len(atr) and not np.isnan(atr.iloc[pos]) else abs(crh - crl) * 0.1
        buf = SL_BUFFER_ATR * atr_v
        if side == "SELL":
            stop = sweep_ext + buf
            risk = stop - limit
        else:
            stop = sweep_ext - buf
            risk = limit - stop
        if risk <= 0:
            return None
        last_h = float(ltf["High"].iloc[-1])
        last_l = float(ltf["Low"].iloc[-1])
        if side == "SELL" and last_l < fvg_bot:
            return None
        if side == "BUY" and last_h > fvg_top:
            return None
        tp_eq = eq
        tp_full = crl if side == "SELL" else crh
        return {
            "strategy": "VERTEX_VICTOR",
            "rank": route["rank"],
            "market": market,
            "htf": htf_name,
            "ltf": ltf_name,
            "pair": route["label"],
            "direction": side,
            "crh": round(crh, d),
            "crl": round(crl, d),
            "eq": round(eq, d),
            "sweep_extreme": round(sweep_ext, d),
            "fvg_bot": round(fvg_bot, d),
            "fvg_top": round(fvg_top, d),
            "limit": round(limit, d),
            "stop": round(stop, d),
            "tp_eq": round(tp_eq, d),
            "tp_full": round(tp_full, d),
            "rr_eq": round(abs(tp_eq - limit) / risk, 2),
            "age_bars": fvg["age"],
            "last": round(live_px, d),
            "priority": 1000 - route["rank"],
            "key": (
                f"VV|{market}|{htf_name}|{ltf_name}|{side}|"
                f"{round(crh, d)}|{round(crl, d)}|{int(form_time)}|"
                f"{round(fvg_bot, d)}|{round(fvg_top, d)}"
            ),
        }

    if st["returned_sell"] and not st["fired_sell"]:
        fvg = _pick_fvg(ltf, ref_time, -1, eq, max_age)
        if fvg is not None:
            a = pack("SELL", float(st["sweep_high_ext"]), fvg)
            if a:
                st["fired_sell"] = True
                out.append(a)

    if st["returned_buy"] and not st["fired_buy"]:
        fvg = _pick_fvg(ltf, ref_time, +1, eq, max_age)
        if fvg is not None:
            a = pack("BUY", float(st["sweep_low_ext"]), fvg)
            if a:
                st["fired_buy"] = True
                out.append(a)

    return out


def reset_state():
    _STATE.clear()
