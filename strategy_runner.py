"""MARIO Single routes — majors + XAU · M30/H1/H4."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from mario_engine import scan_mario

MARKETS = [
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF",
    "USDCAD", "AUDUSD", "NZDUSD", "XAUUSD",
]
TIMEFRAMES = ["M30", "H1", "H4"]


def check_all():
    results = []
    stats = {"ENTRY": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0}
    clear_cache()

    total = len(MARKETS) * len(TIMEFRAMES)
    idx = 0
    print("  ── MARIO STRIKE  ·  SINGLE-TF ──", flush=True)

    for market in MARKETS:
        for tf in TIMEFRAMES:
            idx += 1
            stats["scanned"] += 1
            tag = f"[{idx:02d}/{total}] {market:7s} {tf:3s}"
            try:
                ohlc = get_ohlc(market, tf)
                if ohlc is None:
                    print(f"  {tag}  ·  NO DATA", flush=True)
                    stats["no_data"] += 1
                    continue
                sigs = scan_mario(ohlc, market, tf)
                if not sigs:
                    print(f"  {tag}  ·  quiet  ({len(ohlc['close'])} bars)", flush=True)
                    stats["quiet"] += 1
                    continue
                for s in sigs:
                    print(
                        f"  {tag}  🎯 {s['direction']:5s}  "
                        f"POI {s['poi_bot']}→{s['poi_top']}  "
                        f"E={s['entry']} SL={s['stop']} TP={s['target']}",
                        flush=True,
                    )
                    results.append(s)
                    stats["ENTRY"] += 1
            except Exception as e:
                print(f"  {tag}  ·  ERROR  {e}", flush=True)
                stats["error"] += 1

    print("-" * 64, flush=True)
    print(
        f"  SUMMARY  scanned={stats['scanned']}  ENTRY={stats['ENTRY']}  "
        f"quiet={stats['quiet']}  no_data={stats['no_data']}  error={stats['error']}",
        flush=True,
    )
    print("-" * 64, flush=True)
    return results


def select_best(signals):
    """One per market+direction; higher TF wins."""
    if not signals:
        return []
    groups = {}
    for s in signals:
        k = f"{s['market']}|{s['direction']}"
        cur = groups.get(k)
        if cur is None or s["priority"] > cur["priority"] or (
            s["priority"] == cur["priority"] and s["bars_ago"] < cur["bars_ago"]
        ):
            groups[k] = s
    out = list(groups.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
