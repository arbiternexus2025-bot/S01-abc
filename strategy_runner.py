"""D1 intrabar CRT + H1 FVG — majors, minors, XAU."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from intrabar_crt import evaluate

MARKETS = [
    "EURUSD", "GBPUSD", "USDJPY", "USDCHF", "USDCAD", "AUDUSD", "NZDUSD",
    "EURGBP", "EURJPY", "GBPJPY", "AUDJPY", "EURAUD", "EURCHF",
    "GBPCHF", "AUDNZD", "CADJPY", "CHFJPY", "EURNZD", "GBPAUD",
    "GBPCAD", "NZDJPY",
    "XAUUSD",
]


def check_all():
    results = []
    stats = {"ALERT": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0, "no_forming": 0}
    clear_cache()

    total = len(MARKETS)
    print("  ── D1 INTRABAR CRT + H1 FVG ──", flush=True)

    for i, market in enumerate(MARKETS, 1):
        stats["scanned"] += 1
        tag = f"[{i:02d}/{total}] {market:7s}"
        try:
            d1 = get_ohlc(market, "D1")
            h1 = get_ohlc(market, "H1")
            if d1 is None or h1 is None:
                print(f"  {tag}  ·  NO DATA", flush=True)
                stats["no_data"] += 1
                continue
            if not d1.get("forming"):
                print(f"  {tag}  ·  no D1 forming bar", flush=True)
                stats["no_forming"] += 1
                continue
            alerts = evaluate(market, d1, h1)
            if not alerts:
                print(f"  {tag}  ·  watching", flush=True)
                stats["quiet"] += 1
                continue
            for a in alerts:
                print(
                    f"  {tag}  ⚡ {a['direction']:4s}  "
                    f"EQ={a['eq']}  FVG {a['fvg_bot']}→{a['fvg_top']}  "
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
    if not signals:
        return []
    seen = {}
    for s in signals:
        if s["key"] not in seen:
            seen[s["key"]] = s
    out = list(seen.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
