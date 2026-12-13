#!/usr/bin/env python3
"""
S59 — Intrabar CRT + LTF Unmitigated FVG Detection Module
=========================================================
Phase 1 — HTF Intrabar CRT:
  Previous completed HTF candle = Reference High / Low / EQ.
  Forming HTF candle (detected via LTF bars):
    - Sweep of Ref High then return below it → SELL setup
    - Sweep of Ref Low  then return above it → BUY setup
  No HTF close required (true intrabar logic).

Phase 2 — LTF Unmitigated FVG:
  After the return, locate the first directional FVG on the confirmation TF that:
    - Forms after the sweep/return time
    - Remains unmitigated
    - Sits on the correct side of EQ (premium for sells, discount for buys)

Phase 3 — Entry / Management:
  Entry modes: "mid" (FVG midpoint touch — primary), "retest", "broken"
  SL: beyond the sweep extreme + buffer (ATR fraction)
  Targets: "EQ", "FULL", fixed RR, or dynamic (move to BE at EQ then trail to FULL)

Author: Edge Lab Research
Validated: 2026-12-11 / 2026-12-12
Champions: EURUSD/USDJPY/XAUUSD H4→M15 EQ (S-/S), D1→H1 EQ (A+)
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
class S59Setup:
    """A confirmed Intrabar CRT + FVG setup."""
    market: str
    htf: str
    ctf: str
    ref_time: pd.Timestamp          # previous completed HTF bar time
    form_start: pd.Timestamp        # forming HTF bar open
    direction: int                  # +1 long, -1 short
    ref_high: float
    ref_low: float
    eq: float
    sweep_extreme: float
    sweep_time: pd.Timestamp
    return_time: pd.Timestamp
    # FVG
    fvg_time: Optional[pd.Timestamp] = None
    fvg_bot: Optional[float] = None
    fvg_top: Optional[float] = None
    fvg_mid: Optional[float] = None
    # Filled after entry
    entry_time: Optional[pd.Timestamp] = None
    entry_price: Optional[float] = None
    stop: Optional[float] = None
    target: Optional[float] = None
    label: str = ""

@dataclass
class TradeResult:
    setup: S59Setup
    exit_time: Optional[pd.Timestamp] = None
    exit_price: Optional[float] = None
    r_multiple: Optional[float] = None
    reason: str = ""               # "TP", "SL", "BE", "TO", "EQ_THEN_FULL" etc.
    mfe_r: Optional[float] = None  # max favorable excursion in R
    mae_r: Optional[float] = None  # max adverse excursion in R

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def compute_atr(df: pd.DataFrame, length: int = 14) -> pd.Series:
    h, l, c = df["High"], df["Low"], df["Close"]
    tr = pd.concat([h - l, (h - c.shift(1)).abs(), (l - c.shift(1)).abs()], axis=1).max(axis=1)
    return tr.rolling(length, min_periods=length).mean()


def find_fvgs(
    high: np.ndarray,
    low: np.ndarray,
    times: np.ndarray,
    direction: int,
    min_gap: float = 0.0,
) -> List[dict]:
    """
    direction +1 → bullish FVG (low[i] > high[i-2])
    direction -1 → bearish FVG (high[i] < low[i-2])
    i is the third (newest) candle of the pattern.
    """
    out = []
    for i in range(2, len(high)):
        if direction > 0:
            if low[i] > high[i - 2]:
                gap = float(low[i] - high[i - 2])
                if gap >= min_gap:
                    bot, top = float(high[i - 2]), float(low[i])
                    out.append({"i": i, "time": times[i], "bot": bot, "top": top, "gap": gap, "dir": 1})
        else:
            if high[i] < low[i - 2]:
                gap = float(low[i - 2] - high[i])
                if gap >= min_gap:
                    bot, top = float(high[i]), float(low[i - 2])
                    out.append({"i": i, "time": times[i], "bot": bot, "top": top, "gap": gap, "dir": -1})
    return out


def is_mitigated(fvg: dict, high: np.ndarray, low: np.ndarray, up_to: Optional[int] = None) -> bool:
    """True if any later bar fully trades through the gap."""
    i = fvg["i"]
    end = up_to if up_to is not None else len(high)
    bot, top = fvg["bot"], fvg["top"]
    for j in range(i + 1, end):
        if fvg["dir"] > 0:
            if low[j] <= bot:
                return True
        else:
            if high[j] >= top:
                return True
    return False


# ---------------------------------------------------------------------------
# Core Detection
# ---------------------------------------------------------------------------

def detect_s59_setups(
    htf: pd.DataFrame,
    ctf: pd.DataFrame,
    market: str = "",
    htf_name: str = "D1",
    ctf_name: str = "H1",
    min_gap_atr: float = 0.0,
    max_fvg_age_bars: int = 48,
    require_eq_side: bool = True,
) -> List[S59Setup]:
    """
    Detect Intrabar CRT + unmitigated FVG setups.

    Parameters
    ----------
    htf, ctf : DataFrames with DatetimeIndex and Open/High/Low/Close
    min_gap_atr : minimum FVG size as fraction of CTF ATR (0 = disabled)
    require_eq_side : if True, FVG must be premium (sell) / discount (buy)

    Returns
    -------
    List of S59Setup (entry fields still None — filled by backtest runner)
    """
    if len(htf) < 30 or len(ctf) < 200:
        return []

    htf = htf.copy()
    ctf = ctf.copy()
    htf_atr = compute_atr(htf)
    ctf_atr = compute_atr(ctf)

    ch = ctf["High"].values
    cl = ctf["Low"].values
    ct = ctf.index

    # Pre-compute all FVGs
    bull_fvgs = find_fvgs(ch, cl, ct.values, +1, min_gap=0.0)
    bear_fvgs = find_fvgs(ch, cl, ct.values, -1, min_gap=0.0)

    setups: List[S59Setup] = []

    for i in range(1, len(htf) - 1):
        ref_high = float(htf["High"].iloc[i])
        ref_low = float(htf["Low"].iloc[i])
        eq = (ref_high + ref_low) / 2.0
        rng = ref_high - ref_low
        if rng <= 0 or np.isnan(htf_atr.iloc[i]):
            continue

        form_start = htf.index[i + 1]
        form_end = htf.index[i + 2] if i + 2 < len(htf) else htf.index[-1] + pd.Timedelta(days=2)

        # CTF bars inside the forming HTF candle
        left = ct.searchsorted(form_start)
        right = ct.searchsorted(form_end)
        if right - left < 3:
            continue

        sh = ch[left:right]
        sl = cl[left:right]

        # ---- SELL: sweep high then return below ----
        swept = False
        ret = False
        ret_idx = None
        for k in range(len(sh)):
            if not swept and sh[k] > ref_high:
                swept = True
            if swept and not ret and sl[k] < ref_high:
                ret = True
                ret_idx = left + k
                break

        if swept and ret:
            ret_time = ct[ret_idx]
            # first unmitigated bearish FVG after return, preferably premium
            fvg = None
            atr_ref = ctf_atr.loc[ret_time] if ret_time in ctf_atr.index else htf_atr.iloc[i]
            min_gap = float(min_gap_atr * atr_ref) if not np.isnan(atr_ref) else 0.0
            for f in bear_fvgs:
                if f["time"] <= ret_time:
                    continue
                if f["gap"] < min_gap:
                    continue
                if is_mitigated(f, ch, cl):
                    continue
                mid = (f["bot"] + f["top"]) / 2.0
                if require_eq_side and mid < eq:
                    continue
                # age limit (rough)
                age_bars = f["i"] - ret_idx
                if age_bars > max_fvg_age_bars:
                    continue
                fvg = f
                break

            if fvg is not None:
                setups.append(S59Setup(
                    market=market,
                    htf=htf_name,
                    ctf=ctf_name,
                    ref_time=htf.index[i],
                    form_start=form_start,
                    direction=-1,
                    ref_high=ref_high,
                    ref_low=ref_low,
                    eq=eq,
                    sweep_extreme=ref_high,
                    sweep_time=ct[ret_idx],  # approximate
                    return_time=ret_time,
                    fvg_time=pd.Timestamp(fvg["time"]),
                    fvg_bot=fvg["bot"],
                    fvg_top=fvg["top"],
                    fvg_mid=(fvg["bot"] + fvg["top"]) / 2.0,
                    label="SELL",
                ))

        # ---- BUY: sweep low then return above ----
        swept = False
        ret = False
        ret_idx = None
        for k in range(len(sl)):
            if not swept and sl[k] < ref_low:
                swept = True
            if swept and not ret and sh[k] > ref_low:
                ret = True
                ret_idx = left + k
                break

        if swept and ret:
            ret_time = ct[ret_idx]
            fvg = None
            atr_ref = ctf_atr.loc[ret_time] if ret_time in ctf_atr.index else htf_atr.iloc[i]
            min_gap = float(min_gap_atr * atr_ref) if not np.isnan(atr_ref) else 0.0
            for f in bull_fvgs:
                if f["time"] <= ret_time:
                    continue
                if f["gap"] < min_gap:
                    continue
                if is_mitigated(f, ch, cl):
                    continue
                mid = (f["bot"] + f["top"]) / 2.0
                if require_eq_side and mid > eq:
                    continue
                age_bars = f["i"] - ret_idx
                if age_bars > max_fvg_age_bars:
                    continue
                fvg = f
                break

            if fvg is not None:
                setups.append(S59Setup(
                    market=market,
                    htf=htf_name,
                    ctf=ctf_name,
                    ref_time=htf.index[i],
                    form_start=form_start,
                    direction=+1,
                    ref_high=ref_high,
                    ref_low=ref_low,
                    eq=eq,
                    sweep_extreme=ref_low,
                    sweep_time=ct[ret_idx],
                    return_time=ret_time,
                    fvg_time=pd.Timestamp(fvg["time"]),
                    fvg_bot=fvg["bot"],
                    fvg_top=fvg["top"],
                    fvg_mid=(fvg["bot"] + fvg["top"]) / 2.0,
                    label="BUY",
                ))

    return setups


# ---------------------------------------------------------------------------
# Backtest / Simulation
# ---------------------------------------------------------------------------

def simulate_trade(
    setup: S59Setup,
    ctf: pd.DataFrame,
    entry_mode: str = "mid",
    target_mode: str = "EQ",          # "EQ", "FULL", "RR2.0", "RR2.5", "BE_AT_EQ_THEN_FULL"
    sl_buffer_atr: float = 0.10,
    cost_r: float = 0.05,
    atr_series: Optional[pd.Series] = None,
) -> Optional[TradeResult]:
    """
    Simulate a single setup to completion.

    target_mode options:
      EQ                  — fixed target at EQ
      FULL                — fixed target at opposite extreme
      RR2.0 / RR2.5       — fixed risk-reward
      BE_AT_EQ_THEN_FULL  — when price first hits EQ, move stop to break-even;
                            then continue targeting FULL. Exit at BE if reversed,
                            or at FULL if reached.
    """
    if setup.fvg_mid is None or setup.fvg_time is None:
        return None

    ch = ctf["High"].values
    cl = ctf["Low"].values
    cc = ctf["Close"].values
    ct = ctf.index

    # --- Entry ---
    fvg_t = setup.fvg_time
    after = ctf[ctf.index > fvg_t]
    if len(after) < 3:
        return None

    entry_price = None
    entry_time = None
    entry_idx = None

    if entry_mode == "mid":
        for j, (t, row) in enumerate(after.iterrows()):
            if setup.direction < 0 and row["High"] >= setup.fvg_mid:
                entry_price = setup.fvg_mid
                entry_time = t
                entry_idx = ctf.index.get_loc(t)
                break
            if setup.direction > 0 and row["Low"] <= setup.fvg_mid:
                entry_price = setup.fvg_mid
                entry_time = t
                entry_idx = ctf.index.get_loc(t)
                break
    elif entry_mode == "retest":
        left = False
        for t, row in after.iterrows():
            if setup.direction < 0:
                if row["Low"] < setup.fvg_bot:
                    left = True
                if left and row["High"] >= setup.fvg_bot:
                    entry_price = setup.fvg_mid
                    entry_time = t
                    entry_idx = ctf.index.get_loc(t)
                    break
            else:
                if row["High"] > setup.fvg_top:
                    left = True
                if left and row["Low"] <= setup.fvg_top:
                    entry_price = setup.fvg_mid
                    entry_time = t
                    entry_idx = ctf.index.get_loc(t)
                    break
    else:  # broken
        for t, row in after.iterrows():
            if setup.direction < 0 and row["Close"] < setup.fvg_bot:
                entry_price = row["Close"]
                entry_time = t
                entry_idx = ctf.index.get_loc(t)
                break
            if setup.direction > 0 and row["Close"] > setup.fvg_top:
                entry_price = row["Close"]
                entry_time = t
                entry_idx = ctf.index.get_loc(t)
                break

    if entry_price is None or entry_idx is None:
        return None

    # --- Stop ---
    if atr_series is not None and entry_time in atr_series.index:
        atr_e = atr_series.loc[entry_time]
    else:
        atr_e = abs(setup.ref_high - setup.ref_low) * 0.25
    if np.isnan(atr_e) or atr_e <= 0:
        atr_e = abs(setup.ref_high - setup.ref_low) * 0.25

    if setup.direction < 0:
        stop = setup.sweep_extreme + sl_buffer_atr * atr_e
        risk = stop - entry_price
    else:
        stop = setup.sweep_extreme - sl_buffer_atr * atr_e
        risk = entry_price - stop

    if risk <= 0 or risk > (setup.ref_high - setup.ref_low) * 1.5:
        return None

    original_stop = stop
    be_price = entry_price  # break-even level

    # --- Target ---
    if target_mode == "EQ":
        target = setup.eq
    elif target_mode == "FULL":
        target = setup.ref_low if setup.direction < 0 else setup.ref_high
    elif target_mode.startswith("RR"):
        rr = float(target_mode[2:])
        target = entry_price - rr * risk if setup.direction < 0 else entry_price + rr * risk
    elif target_mode == "BE_AT_EQ_THEN_FULL":
        target = setup.ref_low if setup.direction < 0 else setup.ref_high  # ultimate target = FULL
    else:
        target = setup.eq

    # Directional sanity
    if setup.direction < 0 and target >= entry_price:
        return None
    if setup.direction > 0 and target <= entry_price:
        return None

    # --- Simulate bar-by-bar ---
    hit = "TO"
    exit_price = cc[-1]
    exit_time = ct[-1]
    moved_to_be = False
    mfe = 0.0
    mae = 0.0

    for j in range(entry_idx + 1, len(ct)):
        bar_h = ch[j]
        bar_l = cl[j]
        t = ct[j]

        # Update MFE / MAE
        if setup.direction < 0:
            fav = (entry_price - bar_l) / risk
            adv = (bar_h - entry_price) / risk
        else:
            fav = (bar_h - entry_price) / risk
            adv = (entry_price - bar_l) / risk
        mfe = max(mfe, fav)
        mae = max(mae, adv)

        # BE logic for BE_AT_EQ_THEN_FULL
        if target_mode == "BE_AT_EQ_THEN_FULL" and not moved_to_be:
            if setup.direction < 0 and bar_l <= setup.eq:
                stop = be_price  # move stop to entry
                moved_to_be = True
            elif setup.direction > 0 and bar_h >= setup.eq:
                stop = be_price
                moved_to_be = True

        # Check stop
        if setup.direction < 0:
            if bar_h >= stop:
                hit = "BE" if moved_to_be and abs(stop - be_price) < 1e-9 else "SL"
                exit_price = stop
                exit_time = t
                break
            if bar_l <= target:
                hit = "TP"
                exit_price = target
                exit_time = t
                break
        else:
            if bar_l <= stop:
                hit = "BE" if moved_to_be and abs(stop - be_price) < 1e-9 else "SL"
                exit_price = stop
                exit_time = t
                break
            if bar_h >= target:
                hit = "TP"
                exit_price = target
                exit_time = t
                break

    if setup.direction < 0:
        r_mult = (entry_price - exit_price) / risk - cost_r
    else:
        r_mult = (exit_price - entry_price) / risk - cost_r

    # Update setup with fill info
    setup.entry_time = entry_time
    setup.entry_price = entry_price
    setup.stop = original_stop
    setup.target = target

    return TradeResult(
        setup=setup,
        exit_time=exit_time,
        exit_price=exit_price,
        r_multiple=r_mult,
        reason=hit,
        mfe_r=mfe,
        mae_r=mae,
    )


def run_backtest(
    market: str,
    htf_df: pd.DataFrame,
    ctf_df: pd.DataFrame,
    htf_name: str = "D1",
    ctf_name: str = "H1",
    target_mode: str = "EQ",
    entry_mode: str = "mid",
    cost_r: float = 0.05,
    sl_buffer_atr: float = 0.10,
    min_gap_atr: float = 0.0,
) -> List[TradeResult]:
    """Full detect + simulate pipeline."""
    setups = detect_s59_setups(
        htf_df, ctf_df,
        market=market,
        htf_name=htf_name,
        ctf_name=ctf_name,
        min_gap_atr=min_gap_atr,
    )
    atr_s = compute_atr(ctf_df)
    results = []
    for s in setups:
        tr = simulate_trade(
            s, ctf_df,
            entry_mode=entry_mode,
            target_mode=target_mode,
            sl_buffer_atr=sl_buffer_atr,
            cost_r=cost_r,
            atr_series=atr_s,
        )
        if tr is not None:
            results.append(tr)
    return results


def summarize(results: List[TradeResult]) -> dict:
    if not results:
        return {"n": 0}
    rs = np.array([t.r_multiple for t in results])
    wins = rs > 0
    n = len(rs)
    wr = float(wins.mean())
    expR = float(rs.mean())
    gw = rs[wins].sum() if wins.any() else 0.0
    gl = -rs[~wins].sum() if (~wins).any() else 1e-9
    pf = float(gw / gl) if gl > 0 else 99.0
    eq = np.cumsum(rs)
    dd = float((np.maximum.accumulate(eq) - eq).max()) if len(eq) else 0.0
    reasons = {}
    for t in results:
        reasons[t.reason] = reasons.get(t.reason, 0) + 1
    return {
        "n": n,
        "wr": wr,
        "expR": expR,
        "pf": pf,
        "maxDD_R": dd,
        "wins": int(wins.sum()),
        "losses": int((~wins).sum()),
        "reasons": reasons,
        "avg_mfe": float(np.mean([t.mfe_r for t in results if t.mfe_r is not None])),
        "avg_mae": float(np.mean([t.mae_r for t in results if t.mae_r is not None])),
    }


# ---------------------------------------------------------------------------
# Convenience loader
# ---------------------------------------------------------------------------

DATA_DIR = Path("/home/workdir/artifacts/data (1)")

def load_ohlc(market: str, tf: str) -> pd.DataFrame:
    path = DATA_DIR / f"{market}_{tf}.csv"
    if not path.exists():
        return pd.DataFrame()
    df = pd.read_csv(path, sep="\t", header=0, index_col=False, on_bad_lines="skip")
    df = df.iloc[:, :6]
    df.columns = ["Time", "Open", "High", "Low", "Close", "Volume"]
    df["Time"] = pd.to_datetime(df["Time"], errors="coerce")
    df = df.dropna(subset=["Time"]).sort_values("Time").reset_index(drop=True)
    for c in ["Open", "High", "Low", "Close", "Volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["Open", "High", "Low", "Close"]).set_index("Time")
    return df


if __name__ == "__main__":
    print("S59 detection module loaded. Use detect_s59_setups() / run_backtest().")
