"""
CHAMPION BOT — target runner
============================
Iterates the 5 champion targets, calls the engine, returns all setups found.
"""
from __future__ import annotations

from data_feed import get_ohlc, clear_cache
from structure_engine import scan_structure

# ────────────────────────────────────────────────────────────────────────
# THE 5 CHAMPION TARGETS
# ────────────────────────────────────────────────────────────────────────
TARGETS = [
    # Gold — three timeframes, L5R5
    {"market": "XAUUSD", "tf": "M1", "piv": 5, "digits": 2, "min_leg": 3.0},
    {"market": "XAUUSD", "tf": "M5", "piv": 5, "digits": 2, "min_leg": 3.0},
    {"market": "XAUUSD", "tf": "H1", "piv": 5, "digits": 2, "min_leg": 3.0},
    # FX — H1, L4R4
    {"market": "USDJPY", "tf": "H1", "piv": 4, "digits": 3, "min_leg": 0.015},
    {"market": "EURUSD", "tf": "H1", "piv": 4, "digits": 5, "min_leg": 0.0015},
]

BARS_TO_FETCH = 400


def check_all():
    """
    Scan every target once. Returns list of setup dicts (0..5 typically).
    """
    clear_cache()
    setups = []
    stats = {"scanned": 0, "setup": 0, "no_data": 0, "quiet": 0, "error": 0}

    total = len(TARGETS)
    print(f"  ── CHAMPION SCAN  ·  {total} targets  ──", flush=True)

    for idx, target in enumerate(TARGETS, start=1):
        stats["scanned"] += 1
        tag = (
            f"[{idx}/{total}] "
            f"{target['market']:7s} {target['tf']:3s}  "
            f"L{target['piv']}R{target['piv']}"
        )
        try:
            ohlc = get_ohlc(target["market"], target["tf"], limit=BARS_TO_FETCH)
            if ohlc is None:
                print(f"  {tag}  ·  NO DATA", flush=True)
                stats["no_data"] += 1
                continue

            sigs = scan_structure(
                ohlc,
                market=target["market"],
                tf=target["tf"],
                piv=target["piv"],
                min_leg=target["min_leg"],
            )

            if not sigs:
                print(f"  {tag}  ·  quiet  ({len(ohlc['close'])} bars)", flush=True)
                stats["quiet"] += 1
                continue

            for s in sigs:
                print(
                    f"  {tag}  ★ {s['type']:4s}  "
                    f"entry={s['entry']:.{s['digits']}f}  "
                    f"sl={s['sl']:.{s['digits']}f}  "
                    f"tp={s['tp1']:.{s['digits']}f}  "
                    f"leg={s['leg_size']:.{s['digits']}f}",
                    flush=True,
                )
                setups.append(s)
                stats["setup"] += 1

        except Exception as e:
            print(f"  {tag}  ·  ERROR  {e}", flush=True)
            stats["error"] += 1

    print("-" * 64, flush=True)
    print(
        f"  SUMMARY  scanned={stats['scanned']}  setups={stats['setup']}  "
        f"quiet={stats['quiet']}  no_data={stats['no_data']}  error={stats['error']}",
        flush=True,
    )
    print("-" * 64, flush=True)
    return setups
