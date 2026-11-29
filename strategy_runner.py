"""
EDGE LAB LIVE — L5R5 Structure Scanner
======================================
Markets : XAUUSD · EURUSD
TF      : M15 only

Pattern (confirmed L5R5 pivots):
  SELL → H1 → L1 → Lower High (H2) → Lower Low (L2)
  BUY  → L1 → H1 → Higher Low (L2) → Higher High (H2)
"""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from structure_engine import scan_structure

MARKETS = ["XAUUSD", "EURUSD"]
TIMEFRAMES = ["M15"]


def check_all():
    results = []
    stats = {"STRUCTURE": 0, "no_data": 0, "no_setup": 0, "error": 0, "scanned": 0}
    clear_cache()

    total = len(MARKETS) * len(TIMEFRAMES)
    idx = 0
    print("  ── L5R5 STRUCTURE  ·  XAUUSD + EURUSD  ·  M15 ──", flush=True)

    for market in MARKETS:
        for tf in TIMEFRAMES:
            idx += 1
            stats["scanned"] += 1
            tag = f"[{idx}/{total}] {market:7s} {tf}"
            try:
                ohlc = get_ohlc(market, tf, limit=400)
                if ohlc is None:
                    print(f"  {tag}  ·  NO DATA", flush=True)
                    stats["no_data"] += 1
                    continue
                sigs = scan_structure(ohlc, market, tf)
                if not sigs:
                    print(f"  {tag}  ·  quiet  ({len(ohlc['close'])} bars)", flush=True)
                    stats["no_setup"] += 1
                    continue
                for s in sigs:
                    print(
                        f"  {tag}  🏛  {s['type']:4s}  "
                        f"H1={s['H1']} L1={s['L1']} H2={s['H2']} L2={s['L2']}  "
                        f"age={s['age_bars']}",
                        flush=True,
                    )
                    results.append(s)
                    stats["STRUCTURE"] += 1
            except Exception as e:
                print(f"  {tag}  ·  ERROR  {e}", flush=True)
                stats["error"] += 1

    print("-" * 64, flush=True)
    print(
        f"  SUMMARY  scanned={stats['scanned']}  STRUCTURE={stats['STRUCTURE']}  "
        f"quiet={stats['no_setup']}  no_data={stats['no_data']}  error={stats['error']}",
        flush=True,
    )
    print("-" * 64, flush=True)
    return results


def select_best(signals):
    """
    No duplicate structures:
      1) Same fingerprint (levels) → once
      2) Same market + direction → once (freshest wins)
    """
    if not signals:
        return []

    by_key = {}
    for s in signals:
        k = s["key"]
        if k not in by_key or s["age_bars"] < by_key[k]["age_bars"]:
            by_key[k] = s
    unique = list(by_key.values())

    by_md = {}
    for s in unique:
        mk = f"{s['market']}|{s['direction']}"
        cur = by_md.get(mk)
        if cur is None or s["age_bars"] < cur["age_bars"]:
            by_md[mk] = s

    out = list(by_md.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
