"""Intrabar CRT scanner — majors + minors + XAU · D1 only."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from intrabar_crt import evaluate

MARKETS = [
    # Majors
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD",
    # Minors / crosses
    "EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "EURAUD", "EURCHF",
    "GBPCHF", "AUDNZD", "CADJPY", "CHFJPY", "EURNZD", "GBPAUD",
    "GBPCAD", "NZDJPY",
    # Metal
    "XAUUSD",
]

TIMEFRAMES = ["D1"]


def check_all():
    results = []
    stats = {"ALERT": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0, "no_forming": 0}
    clear_cache()

    total = len(MARKETS) * len(TIMEFRAMES)
    idx = 0
    print("  ── INTRABAR CRT  ·  SWEEP & RETURN  ·  NO CLOSE WAIT ──", flush=True)

    for market in MARKETS:
        for tf in TIMEFRAMES:
            idx += 1
            stats["scanned"] += 1
            tag = f"[{idx:02d}/{total}] {market:7s} {tf}"
            try:
                ohlc = get_ohlc(market, tf)
                if ohlc is None:
                    print(f"  {tag}  ·  NO DATA", flush=True)
                    stats["no_data"] += 1
                    continue
                if not ohlc.get("forming"):
                    print(f"  {tag}  ·  no forming bar", flush=True)
                    stats["no_forming"] += 1
                    continue
                alerts = evaluate(market, tf, ohlc)
                if not alerts:
                    print(f"  {tag}  ·  watching", flush=True)
                    stats["quiet"] += 1
                    continue
                for a in alerts:
                    print(
                        f"  {tag}  ⚡ {a['direction']:4s}  "
                        f"Ref {a['ref_low']}–{a['ref_high']}  EQ={a['eq']}  "
                        f"live={a['live_price']}",
                        flush=True,
                    )
                    results.append(a)
                    stats["ALERT"] += 1
            except Exception as e:
                print(f"  {tag}  ·  ERROR  {e}", flush=True)
                stats["error"] += 1

    print("-" * 64, flush=True)
    print(
        f"  SUMMARY  scanned={stats['scanned']}  ALERT={stats['ALERT']}  "
        f"watching={stats['quiet']}  no_forming={stats['no_forming']}  "
        f"no_data={stats['no_data']}  error={stats['error']}",
        flush=True,
    )
    print("-" * 64, flush=True)
    return results


def select_best(signals):
    """Hard dedupe by unique key (already one fire per bar per side in state)."""
    if not signals:
        return []
    seen = {}
    for s in signals:
        k = s["key"]
        if k not in seen:
            seen[k] = s
    out = list(seen.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
