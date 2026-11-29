"""
XAUUSD Market Structure Detector (L5R5)
=======================================
Sell Structure = Lower High + Lower Low sequence
Buy  Structure = Higher Low + Higher High sequence

Pivot strength: 5 bars left + 5 bars right (confirmed, no look-ahead).

Two modes:
1. Live / incremental (StructureDetector class) – feed new bars one-by-one or in small batches
2. Fast historical scan (scan_full_history) – optimised for full CSV backtests

Usage (live alert style):
    from Structure_L5R5_detection import StructureDetector
    det = StructureDetector(left=5, right=5)
    for bar in live_feed:
        signals = det.update(pd.DataFrame([bar]))
        for s in signals:
            send_alert(s.to_dict())

Usage (historical):
    from Structure_L5R5_detection import scan_full_history
    df = scan_full_history("XAUUSD_M15.csv")
"""

from __future__ import annotations
import pandas as pd
import numpy as np
from dataclasses import dataclass, field
from typing import List, Optional, Dict, Any
from collections import deque


@dataclass
class Pivot:
    idx: int
    kind: str          # "H" or "L"
    price: float
    time: pd.Timestamp


@dataclass
class StructureSignal:
    type: str          # "SELL" or "BUY"
    H1: Optional[float] = None
    L1: Optional[float] = None
    H2: Optional[float] = None
    L2: Optional[float] = None
    start_time: Optional[pd.Timestamp] = None
    end_time: Optional[pd.Timestamp] = None
    pivot_strength: int = 5

    def to_dict(self) -> Dict[str, Any]:
        return {
            "type": self.type,
            "H1": self.H1, "L1": self.L1,
            "H2": self.H2, "L2": self.L2,
            "start": str(self.start_time)[:16] if self.start_time else None,
            "end": str(self.end_time)[:16] if self.end_time else None,
            "pivot": f"L{self.pivot_strength}R{self.pivot_strength}",
        }


class StructureDetector:
    """
    Incremental market-structure detector.
    Feed it bars sequentially or in batches; it returns only *new* completed structures.
    """

    def __init__(self, left: int = 5, right: int = 5, max_history: int = 500):
        self.left = left
        self.right = right
        self.max_history = max_history

        self._bars: List[dict] = []          # {"time", "high", "low", "close"}
        self._pivots: List[Pivot] = []
        self._clean: List[Pivot] = []        # alternating cleaned pivots
        self._last_signal_end_idx: int = -1  # prevent duplicate signals

    # ------------------------------------------------------------------
    def reset(self):
        self._bars.clear()
        self._pivots.clear()
        self._clean.clear()
        self._last_signal_end_idx = -1

    # ------------------------------------------------------------------
    def update(self, df: pd.DataFrame) -> List[StructureSignal]:
        """
        Feed a DataFrame with columns: Time (or index), High, Low, Close.
        Returns list of newly completed structure signals since last call.
        """
        if df is None or len(df) == 0:
            return []

        # Normalise
        work = df.copy()
        if "Time" in work.columns:
            work["Time"] = pd.to_datetime(work["Time"])
            work = work.set_index("Time")
        work = work.sort_index()

        new_signals: List[StructureSignal] = []

        for ts, row in work.iterrows():
            self._bars.append({
                "time": ts,
                "high": float(row["High"]),
                "low": float(row["Low"]),
                "close": float(row["Close"]),
            })
            # Keep memory bounded
            if len(self._bars) > self.max_history + self.left + self.right + 10:
                self._bars = self._bars[-(self.max_history + self.left + self.right):]

            # Try to confirm a pivot at position (len - right - 1)
            sigs = self._try_confirm_pivot()
            new_signals.extend(sigs)

        return new_signals

    # ------------------------------------------------------------------
    def _try_confirm_pivot(self) -> List[StructureSignal]:
        """Check whether the bar that is now 'right' bars old is a pivot."""
        n = len(self._bars)
        i = n - self.right - 1
        if i < self.left:
            return []

        highs = [b["high"] for b in self._bars]
        lows  = [b["low"]  for b in self._bars]

        # Swing High?
        is_high = all(highs[i] > highs[i - j] for j in range(1, self.left + 1)) and \
                  all(highs[i] > highs[i + j] for j in range(1, self.right + 1))
        if is_high:
            p = Pivot(idx=i, kind="H", price=highs[i], time=self._bars[i]["time"])
            return self._add_pivot(p)

        # Swing Low?
        is_low = all(lows[i] < lows[i - j] for j in range(1, self.left + 1)) and \
                 all(lows[i] < lows[i + j] for j in range(1, self.right + 1))
        if is_low:
            p = Pivot(idx=i, kind="L", price=lows[i], time=self._bars[i]["time"])
            return self._add_pivot(p)

        return []

    # ------------------------------------------------------------------
    def _add_pivot(self, p: Pivot) -> List[StructureSignal]:
        self._pivots.append(p)

        # Maintain alternating clean list (keep more extreme of consecutive same type)
        if not self._clean or self._clean[-1].kind != p.kind:
            self._clean.append(p)
        else:
            if p.kind == "H" and p.price > self._clean[-1].price:
                self._clean[-1] = p
            elif p.kind == "L" and p.price < self._clean[-1].price:
                self._clean[-1] = p

        # Keep clean list reasonable size
        if len(self._clean) > 200:
            self._clean = self._clean[-150:]

        return self._check_structure()

    # ------------------------------------------------------------------
    def _check_structure(self) -> List[StructureSignal]:
        if len(self._clean) < 4:
            return []

        a, b, c, d = self._clean[-4:]

        # Avoid re-emitting the same structure
        if d.idx <= self._last_signal_end_idx:
            return []

        signals = []

        # SELL: H → L → H (lower) → L (lower)
        if (a.kind == "H" and b.kind == "L" and c.kind == "H" and d.kind == "L"
                and c.price < a.price and d.price < b.price):
            sig = StructureSignal(
                type="SELL",
                H1=a.price, L1=b.price, H2=c.price, L2=d.price,
                start_time=a.time, end_time=d.time,
                pivot_strength=self.left,
            )
            signals.append(sig)
            self._last_signal_end_idx = d.idx

        # BUY: L → H → L (higher) → H (higher)
        if (a.kind == "L" and b.kind == "H" and c.kind == "L" and d.kind == "H"
                and c.price > a.price and d.price > b.price):
            sig = StructureSignal(
                type="BUY",
                L1=a.price, H1=b.price, L2=c.price, H2=d.price,
                start_time=a.time, end_time=d.time,
                pivot_strength=self.left,
            )
            signals.append(sig)
            self._last_signal_end_idx = d.idx

        return signals

    # ------------------------------------------------------------------
    def current_bias(self) -> Optional[str]:
        """Return the most recent completed structure type, or None."""
        if len(self._clean) < 4:
            return None
        # Re-evaluate last possible structure without side effects
        a, b, c, d = self._clean[-4:]
        if (a.kind == "H" and b.kind == "L" and c.kind == "H" and d.kind == "L"
                and c.price < a.price and d.price < b.price):
            return "SELL"
        if (a.kind == "L" and b.kind == "H" and c.kind == "L" and d.kind == "H"
                and c.price > a.price and d.price > b.price):
            return "BUY"
        return None

    def last_pivots(self, n: int = 8) -> List[Dict]:
        """Return the last n cleaned pivots for debugging / charting."""
        return [
            {"time": str(p.time)[:16], "kind": p.kind, "price": round(p.price, 2)}
            for p in self._clean[-n:]
        ]


# ----------------------------------------------------------------------
# Quick self-test / batch scan helper
# ----------------------------------------------------------------------
def scan_full_history(csv_path: str, left: int = 5, right: int = 5, sep: str = "	") -> pd.DataFrame:
    """Fast full-history scan. Returns DataFrame of all completed structures."""
    df = pd.read_csv(csv_path, sep=sep)
    if "Time" in df.columns:
        df["Time"] = pd.to_datetime(df["Time"])
        df = df.set_index("Time")
    df = df.sort_index()

    highs = df["High"].values
    lows  = df["Low"].values
    times = df.index
    n = len(df)

    pivots = []
    for i in range(left, n - right):
        is_high = all(highs[i] > highs[i-j] for j in range(1, left+1)) and \
                  all(highs[i] > highs[i+j] for j in range(1, right+1))
        if is_high:
            pivots.append((i, "H", float(highs[i]), times[i]))
            continue
        is_low = all(lows[i] < lows[i-j] for j in range(1, left+1)) and \
                 all(lows[i] < lows[i+j] for j in range(1, right+1))
        if is_low:
            pivots.append((i, "L", float(lows[i]), times[i]))

    clean = []
    for p in pivots:
        if not clean or clean[-1][1] != p[1]:
            clean.append(p)
        else:
            if p[1] == "H" and p[2] > clean[-1][2]:
                clean[-1] = p
            elif p[1] == "L" and p[2] < clean[-1][2]:
                clean[-1] = p

    rows = []
    for i in range(len(clean) - 3):
        a, b, c, d = clean[i:i+4]
        if a[1]=="H" and b[1]=="L" and c[1]=="H" and d[1]=="L" and c[2]<a[2] and d[2]<b[2]:
            rows.append({"type":"SELL", "H1":round(a[2],2), "L1":round(b[2],2),
                         "H2":round(c[2],2), "L2":round(d[2],2),
                         "start":str(a[3])[:16], "end":str(d[3])[:16]})
        if a[1]=="L" and b[1]=="H" and c[1]=="L" and d[1]=="H" and c[2]>a[2] and d[2]>b[2]:
            rows.append({"type":"BUY", "L1":round(a[2],2), "H1":round(b[2],2),
                         "L2":round(c[2],2), "H2":round(d[2],2),
                         "start":str(a[3])[:16], "end":str(d[3])[:16]})
    return pd.DataFrame(rows)



if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "/home/workdir/artifacts/data (1)/XAUUSD_M15.csv"
    print(f"Scanning {path} ...")
    result = scan_full_history(path, left=5, right=5)
    print(f"Total structures found: {len(result)}")
    print(result.tail(12).to_string(index=False))
    result.to_csv("/home/workdir/artifacts/XAUUSD_M15_L5R5_structures.csv", index=False)
    print("\nSaved → /home/workdir/artifacts/XAUUSD_M15_L5R5_structures.csv")
