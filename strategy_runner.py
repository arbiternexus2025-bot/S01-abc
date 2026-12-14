"""VERTEX VICTOR — ranked S59 pre-retest scanner."""
from __future__ import annotations
from data_feed import get_ohlc, clear_cache
from s59_engine import scan_route, ROUTES


def check_all():
    results = []
    stats = {"SETUP": 0, "no_data": 0, "quiet": 0, "error": 0, "scanned": 0}
    clear_cache()
    cache = {}

    def fetch(m, tf):
        k = (m, tf)
        if k not in cache:
            cache[k] = get_ohlc(m, tf)
        return cache[k]

    total = len(ROUTES)
    print("  ── VERTEX VICTOR  ·  S59 PRE-RETEST ──", flush=True)

    for i, r in enumerate(ROUTES, 1):
        stats["scanned"] += 1
        tag = f"[{i}/{total}] #{r['rank']} {r['market']:7s} {r['label']}"
        try:
            htf = fetch(r["market"], r["htf"])
            ltf = fetch(r["market"], r["ltf"])
            if htf is None or ltf is None:
                print(f"  {tag}  ·  NO DATA", flush=True)
                stats["no_data"] += 1
                continue
            sigs = scan_route(htf, ltf, r)
            if not sigs:
                print(
                    f"  {tag}  ·  quiet  "
                    f"(HTF={len(htf['close'])} LTF={len(ltf['close'])})",
                    flush=True,
                )
                stats["quiet"] += 1
                continue
            for s in sigs:
                print(
                    f"  {tag}  🎯 {s['direction']:4s}  "
                    f"LIMIT={s['limit']} SL={s['stop']} EQ={s['eq']}  "
                    f"FVG {s['fvg_bot']}→{s['fvg_top']}  age={s['age_bars']}",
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
      - identical key once
      - same market + HTF + direction → best rank / freshest
    EURUSD H4→M15 and D1→H1 can both alert (different HTF).
    """
    if not signals:
        return []
    by_key = {}
    for s in signals:
        if s["key"] not in by_key or s["age_bars"] < by_key[s["key"]]["age_bars"]:
            by_key[s["key"]] = s
    unique = list(by_key.values())
    by_md = {}
    for s in unique:
        mk = f"{s['market']}|{s['htf']}|{s['direction']}"
        cur = by_md.get(mk)
        if cur is None or s["rank"] < cur["rank"] or (
            s["rank"] == cur["rank"] and s["age_bars"] < cur["age_bars"]
        ):
            by_md[mk] = s
    out = list(by_md.values())
    if len(signals) != len(out):
        print(f"  DEDUP  {len(signals)} → {len(out)}", flush=True)
    return out
