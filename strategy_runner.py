"""Scan the 5 champion 0.50 Fib L-Structure routes."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from champion_engine import detect_setup, CHAMPIONS


def check_all():
    results = []
    stats = {"SETUP": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0}
    clear_cache()

    total = len(CHAMPIONS)
    print("  ── 0.50 FIB L-STRUCTURE  ·  5 CHAMPIONS ──", flush=True)

    for i, ch in enumerate(CHAMPIONS, 1):
        stats["scanned"] += 1
        market, tf, piv = ch["market"], ch["tf"], ch["piv"]
        tag = f"[{i}/{total}] {market:7s} {tf:3s} L{piv}R{piv}"
        try:
            ohlc = get_ohlc(market, tf)
            if ohlc is None:
                print(f"  {tag}  ·  NO DATA", flush=True)
                stats["no_data"] += 1
                continue
            setup = detect_setup(ohlc, market, tf, piv)
            if setup is None:
                print(f"  {tag}  ·  quiet  ({len(ohlc['close'])} bars)", flush=True)
                stats["quiet"] += 1
                continue
            print(
                f"  {tag}  🎯 {setup['type']:4s}  "
                f"E={setup['entry']} SL={setup['sl']} TP={setup['tp1']}  "
                f"age={setup['age_bars']}",
                flush=True,
            )
            results.append(setup)
            stats["SETUP"] += 1
        except Exception as e:
            print(f"  {tag}  ·  ERROR  {e}", flush=True)
            stats["error"] += 1

    print("-" * 64, flush=True)
    print(
        f"  SUMMARY  scanned={stats['scanned']}  SETUP={stats['SETUP']}  "
        f"quiet={stats['quiet']}  no_data={stats['no_data']}  error={stats['error']}",
        flush=True,
    )
    print("-" * 64, flush=True)
    return results


def select_best(signals):
    """One alert per market+direction; prefer higher TF then fresher."""
    if not signals:
        return []
    rank = {"H1": 3, "M5": 2, "M1": 1}
    groups = {}
    for s in signals:
        k = f"{s['market']}|{s['type']}"
        cur = groups.get(k)
        if cur is None:
            groups[k] = s
            continue
        r_new, r_old = rank.get(s["tf"], 0), rank.get(cur["tf"], 0)
        if r_new > r_old or (r_new == r_old and s["age_bars"] < cur["age_bars"]):
            groups[k] = s
    out = list(groups.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
