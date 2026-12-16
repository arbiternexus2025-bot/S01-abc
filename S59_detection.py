#!/usr/bin/env python3
"""
S59 — Intrabar CRT + LTF Unmitigated FVG Detection Module
=========================================================
Version: 2.0 (ROLL / Follow-on Reference)

Phase 1 — HTF Reference (ROLL logic default):
  - Start with a completed HTF candle as initial reference (High / Low / EQ).
  - If subsequent HTF candles do NOT sweep either side of the active reference,
    the reference ROLLS forward to the latest unswpt candle (follow-on).
  - When a later candle finally sweeps one side of the *active* reference
    and returns inside → setup is armed.

  Modes available:
    "roll"   = update reference to every new unswpt candle (default, recommended)
    "keep"   = keep original reference until it is finally swept
    "strict" = only the immediate next candle after reference can create setup

Phase 2 — LTF Unmitigated FVG:
  After the return, locate the first directional FVG on the confirmation TF that:
    - Forms after the sweep/return time
    - Remains unmitigated
    - Sits on the correct side of the active EQ (premium for sells, discount for buys)

Phase 3 — Entry / Management:
  Entry modes: "mid" (FVG midpoint touch — primary)
  SL: beyond the swept extreme + buffer (ATR fraction)
  Targets:
    "EQ"                  — fixed target at active EQ
    "FULL"                — opposite extreme of active reference
    "RR2.0" / "RR2.5"     — fixed risk-reward
    "BE_AT_EQ_THEN_FULL"  — at EQ take partial logic / move SL to BE, runner to FULL

Author: Edge Lab Research
Validated: 2026-12-11 → 2026-12-16
Champions: EURUSD / AUDCAD / EURGBP / GBPCAD / XAUUSD / USDJPY H4→M15 (ROLL)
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
    ref_time: pd.Timestamp              # original / active reference bar time
    form_start: pd.Timestamp            # HTF bar where the sweep occurred
    direction: int                      # +1 long, -1 short
    ref_high: float
    ref_low: float
    eq: float
    sweep_extreme: float
    sweep_time: pd.Timestamp
    return_time: pd.Timestamp
    look_forward: int = 1               # how many HTF bars after initial ref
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
    reason: str = ""                    # "TP", "SL", "BE", "TO"
    mfe_r: Optional[float] = None
    mae_r: Optional[float] = None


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
# Core Detection (ROLL / KEEP / STRICT)
# ---------------------------------------------------------------------------

def detect_s59_setups(
    htf: pd.DataFrame,
    ctf: pd.DataFrame,
    market: str = "",
    htf_name: str = "H4",
    ctf_name: str = "M15",
    mode: str = "roll",                 # "roll" | "keep" | "strict"
    max_look: int = 6,
    min_gap_atr: float = 0.0,
    max_fvg_age_bars: int = 48,
    require_eq_side: bool = True,
) -> List[S59Setup]:
    """
    Detect Intrabar CRT + unmitigated FVG setups with selectable reference logic.

    Parameters
    ----------
    mode : str
        "roll"   — follow-on: update active reference to every new unswpt candle
        "keep"   — classic: keep original reference until it is swept
        "strict" — original: only the immediate next HTF candle allowed
    max_look : int
        Maximum number of HTF bars to look forward for a sweep
    """
    if len(htf) < 30 or len(ctf) < 200:
        return []

    htf = htf.copy()
    ctf = ctf.copy()
    htf_atr = compute_atr(htf)
    ctf_atr = compute_atr(ctf)

    hh = htf["High"].values
    hl = htf["Low"].values
    ht = htf.index

    ch = ctf["High"].values
    cl = ctf["Low"].values
    ct = ctf.index

    # Pre-compute all FVGs on confirmation timeframe
    bull_fvgs = find_fvgs(ch, cl, ct.values, +1, min_gap=0.0)
    bear_fvgs = find_fvgs(ch, cl, ct.values, -1, min_gap=0.0)

    setups: List[S59Setup] = []
    i = 1

    while i < len(htf) - 2:
        # Initial reference
        ref_h = float(hh[i])
        ref_l = float(hl[i])
        eq = (ref_h + ref_l) / 2.0
        rng = ref_h - ref_l
        if rng <= 0 or np.isnan(htf_atr.iloc[i]):
            i += 1
            continue

        found = False
        active_ref_h = ref_h
        active_ref_l = ref_l
        active_eq = eq
        active_ref_time = ht[i]

        for k in range(1, max_look + 1):
            j = i + k
            if j >= len(htf) - 1:
                break

            bar_h = float(hh[j])
            bar_l = float(hl[j])

            swept_high = bar_h > active_ref_h
            swept_low = bar_l < active_ref_l

            if not swept_high and not swept_low:
                # No sweep on this bar
                if mode == "roll":
                    # Follow-on: update active reference to this candle
                    active_ref_h = bar_h
                    active_ref_l = bar_l
                    active_eq = (active_ref_h + active_ref_l) / 2.0
                    active_ref_time = ht[j]
                # mode == "keep" → do nothing, keep original
                if mode == "strict":
                    break
                continue

            # Sweep detected on this HTF bar → look for intrabar return on LTF
            form_start = ht[j]
            form_end = ht[j + 1] if j + 1 < len(ht) else ht[-1] + pd.Timedelta(days=2)
            left = ct.searchsorted(form_start)
            right = ct.searchsorted(form_end)
            if right - left < 3:
                if mode == "strict":
                    break
                continue

            sh = ch[left:right]
            sl = cl[left:right]

            # ---- SELL path ----
            if swept_high:
                swept = False
                ret = False
                ret_idx = None
                for m in range(len(sh)):
                    if not swept and sh[m] > active_ref_h:
                        swept = True
                    if swept and not ret and sl[m] < active_ref_h:
                        ret = True
                        ret_idx = left + m
                        break

                if swept and ret:
                    ret_time = ct[ret_idx]
                    # First unmitigated bearish FVG after return (premium side)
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
                        if require_eq_side and mid < active_eq:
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
                            ref_time=active_ref_time,
                            form_start=form_start,
                            direction=-1,
                            ref_high=active_ref_h,
                            ref_low=active_ref_l,
                            eq=active_eq,
                            sweep_extreme=active_ref_h,
                            sweep_time=ct[ret_idx],
                            return_time=ret_time,
                            look_forward=k,
                            fvg_time=pd.Timestamp(fvg["time"]),
                            fvg_bot=fvg["bot"],
                            fvg_top=fvg["top"],
                            fvg_mid=(fvg["bot"] + fvg["top"]) / 2.0,
                            label="SELL",
                        ))
                        found = True

            # ---- BUY path ----
            if not found and swept_low:
                swept = False
                ret = False
                ret_idx = None
                for m in range(len(sl)):
                    if not swept and sl[m] < active_ref_l:
                        swept = True
                    if swept and not ret and sh[m] > active_ref_l:
                        ret = True
                        ret_idx = left + m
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
                        if require_eq_side and mid > active_eq:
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
                            ref_time=active_ref_time,
                            form_start=form_start,
                            direction=+1,
                            ref_high=active_ref_h,
                            ref_low=active_ref_l,
                            eq=active_eq,
                            sweep_extreme=active_ref_l,
                            sweep_time=ct[ret_idx],
                            return_time=ret_time,
                            look_forward=k,
                            fvg_time=pd.Timestamp(fvg["time"]),
                            fvg_bot=fvg["bot"],
                            fvg_top=fvg["top"],
                            fvg_mid=(fvg["bot"] + fvg["top"]) / 2.0,
                            label="BUY",
                        ))
                        found = True

            if found:
                break
            if mode == "strict":
                break

        # Advance index
        if found:
            i = j + 1
        else:
            i += 1

    return setups


# ---------------------------------------------------------------------------
# Backtest / Simulation
# ---------------------------------------------------------------------------

def simulate_trade(
    setup: S59Setup,
    ctf: pd.DataFrame,
    entry_mode: str = "mid",
    target_mode: str = "BE_AT_EQ_THEN_FULL",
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
                            then continue targeting FULL.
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
    else:
        # fallback to mid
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
    be_price = entry_price

    # --- Target ---
    if target_mode == "EQ":
        target = setup.eq
    elif target_mode == "FULL":
        target = setup.ref_low if setup.direction < 0 else setup.ref_high
    elif target_mode.startswith("RR"):
        rr = float(target_mode[2:])
        target = entry_price - rr * risk if setup.direction < 0 else entry_price + rr * risk
    elif target_mode == "BE_AT_EQ_THEN_FULL":
        target = setup.ref_low if setup.direction < 0 else setup.ref_high
    else:
        target = setup.eq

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

        if setup.direction < 0:
            fav = (entry_price - bar_l) / risk
            adv = (bar_h - entry_price) / risk
        else:
            fav = (bar_h - entry_price) / risk
            adv = (entry_price - bar_l) / risk
        mfe = max(mfe, fav)
        mae = max(mae, adv)

        # BE logic
        if target_mode == "BE_AT_EQ_THEN_FULL" and not moved_to_be:
            if setup.direction < 0 and bar_l <= setup.eq:
                stop = be_price
                moved_to_be = True
            elif setup.direction > 0 and bar_h >= setup.eq:
                stop = be_price
                moved_to_be = True

        # Check stop / target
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
    htf_name: str = "H4",
    ctf_name: str = "M15",
    mode: str = "roll",
    target_mode: str = "BE_AT_EQ_THEN_FULL",
    entry_mode: str = "mid",
    cost_r: float = 0.05,
    sl_buffer_atr: float = 0.10,
    max_look: int = 6,
) -> List[TradeResult]:
    """Full detect + simulate pipeline."""
    setups = detect_s59_setups(
        htf_df, ctf_df,
        market=market,
        htf_name=htf_name,
        ctf_name=ctf_name,
        mode=mode,
        max_look=max_look,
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
    """Robust loader that handles both clean and messy source files."""
    path = DATA_DIR / f"{market}_{tf}.csv"
    if not path.exists():
        return pd.DataFrame()

    rows = []
    with open(path) as f:
        header = f.readline()
        for line in f:
            parts = line.strip().replace(",", "\t").split("\t")
            if len(parts) < 6:
                continue
            rows.append(parts[:6])

    if not rows:
        return pd.DataFrame()

    df = pd.DataFrame(rows, columns=["Time", "Open", "High", "Low", "Close", "Volume"])
    df["Time"] = pd.to_datetime(df["Time"], errors="coerce")
    for c in ["Open", "High", "Low", "Close", "Volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df = df.dropna(subset=["Time", "Open", "High", "Low", "Close"])
    df = df.sort_values("Time").reset_index(drop=True)
    return df.set_index("Time")


if __name__ == "__main__":
    print("S59 Detection Module v2.0 (ROLL default)")
    print("Modes: roll (default) | keep | strict")
    print("Targets: EQ | FULL | RR2.0 | RR2.5 | BE_AT_EQ_THEN_FULL")
    print("Ready. Use detect_s59_setups() / run_backtest() / load_ohlc()")
