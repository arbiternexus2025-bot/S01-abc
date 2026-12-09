"""S56 ranked champion scanner."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from s56_engine import scan_champion, CHAMPIONS


def check_all():
    results = []
    stats = {"SETUP": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0}
    clear_cache()

    total = len(CHAMPIONS)
    print("  ── S56 PURE 3-CANDLE CRT  ·  RANKED CHAMPIONS ──", flush=True)

    # Prefetch OHLC by (market, tf)
    cache = {}

    def fetch(market, tf):
        k = (market, tf)
        if k not in cache:
            cache[k] = get_ohlc(market, tf)
        return cache[k]

    for i, ch in enumerate(CHAMPIONS, 1):
        stats["scanned"] += 1
        tag = (
            f"[{i:02d}/{total}] R{ch['rank']:02d} "
            f"{ch['market']:7s} {ch['htf']}→{ch['ltf']} {ch['label']}"
        )
        try:
            o_htf = fetch(ch["market"], ch["htf"])
            o_ltf = fetch(ch["market"], ch["ltf"])
            if o_htf is None or o_ltf is None:
                print(f"  {tag}  ·  NO DATA", flush=True)
                stats["no_data"] += 1
                continue
            sigs = scan_champion(o_htf, o_ltf, ch)
            if not sigs:
                print(
                    f"  {tag}  ·  quiet  "
                    f"(HTF={len(o_htf['close'])} LTF={len(o_ltf['close'])})",
                    flush=True,
                )
                stats["quiet"] += 1
                continue
            for s in sigs:
                print(
                    f"  {tag}  🎯 #{s['rank']} {s['direction']:5s}  "
                    f"EQ={s['eq']} E={s['entry']} SL={s['stop']} TP={s['target']}  "
                    f"age={s['age_bars']}",
                    flush=True,
                )
                results.append(s)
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
    """
    Dedup:
      1) same key → once
      2) same market+direction → keep best rank (lowest rank number)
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
        if cur is None or s["rank"] < cur["rank"]:
            by_md[mk] = s
        elif s["rank"] == cur["rank"] and s["age_bars"] < cur["age_bars"]:
            by_md[mk] = s
    out = list(by_md.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
