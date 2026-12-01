"""
================================================================================
  CHAMPION BOT v2  ·  0.50 FIB L-STRUCTURE
  Data: biquote.io (MT5 spot feed)

  Targets:
    XAUUSD  M1  L5R5
    XAUUSD  M5  L5R5
    XAUUSD  H1  L5R5
    USDJPY  H1  L4R4
    EURUSD  H1  L4R4

  Entry : 0.50 retrace of 0.0 → 1.0 leg
  SL    : 0.607
  TP1   : 0.27   (close 100% here — Rule 3)
  Inval : M1 close past 0.0 (L2 for SELL / H2 for BUY)
================================================================================
"""
from __future__ import annotations
import time
import threading
from datetime import datetime, timezone

from flask import Flask

from telegram_bot import send_alert
from strategy_runner import check_all, TARGETS

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "CHAMPION BOT v2 · 0.50 FIB L-STRUCTURE OK", 200


SCAN_EVERY       = 180           # 3-minute scan cycle
ALERT_COOLDOWN   = 6 * 3600      # 6h per fingerprint
LOOP_TICK        = 8             # seconds between inner-loop ticks

# fingerprint -> last sent ts
_last_alert: dict = {}


# ────────────────────────────────────────────────────────────────────────
# ALERT FORMATTER
# ────────────────────────────────────────────────────────────────────────
def format_setup(s: dict) -> str:
    d = s["digits"]
    emoji = "🔴" if s["type"] == "SELL" else "🟢"
    arrow = "▼" if s["type"] == "SELL" else "▲"
    inval_dir = "ABOVE" if s["type"] == "SELL" else "BELOW"

    return f"""
{emoji} <b>{s['market']} {s['tf']} SETUP</b> {emoji}
Pivot: <b>{s['pivot_label']}</b>

━━━━━━━━━━━━━━━━━━━━
{arrow} <b>{s['type']}</b>  ·  Leg <code>{s['leg_size']:.{d}f}</code>
━━━━━━━━━━━━━━━━━━━━

🎯 Entry:       <code>{s['entry']:.{d}f}</code>   (0.50)
🛑 Stop Loss:   <code>{s['sl']:.{d}f}</code>   (0.607)
💰 Take Profit: <code>{s['tp1']:.{d}f}</code>   (0.27 — close 100%)

Last close: <code>{s['last_close']:.{d}f}</code>

⚠️ <b>Trigger</b>
Drop to <b>M1</b> and enter when price touches <code>{s['entry']:.{d}f}</code>.

❌ <b>Invalidation</b>
Cancel if an M1 candle CLOSES <b>{inval_dir}</b> <code>{s['inval']:.{d}f}</code> ({s['inval_name']}).

<i>Structure confirmed at {s['time']}</i>
""".strip()


# ────────────────────────────────────────────────────────────────────────
# SCANNER LOOP
# ────────────────────────────────────────────────────────────────────────
def run_loop():
    print("=" * 64, flush=True)
    print("  ██  CHAMPION BOT v2  ·  0.50 FIB L-STRUCTURE  ██", flush=True)
    print("  Data: biquote.io (MT5 spot feed)", flush=True)
    print("=" * 64, flush=True)
    for t in TARGETS:
        print(f"  • {t['market']:7s} {t['tf']:3s}  L{t['piv']}R{t['piv']}", flush=True)
    print(f"  Poll : every {SCAN_EVERY}s", flush=True)
    print(f"  Cool : {ALERT_COOLDOWN // 3600}h per fingerprint", flush=True)
    print("=" * 64, flush=True)

    last_scan = 0.0
    cycle = 0

    while True:
        try:
            now = time.time()
            if now - last_scan >= SCAN_EVERY:
                cycle += 1
                utc = datetime.now(timezone.utc)
                print(f"\n{'═' * 64}", flush=True)
                print(f"  CYCLE #{cycle}  ·  {utc.strftime('%Y-%m-%d %H:%M:%S')} UTC", flush=True)
                print(f"{'═' * 64}", flush=True)

                t0 = time.time()
                setups = check_all()
                print(f"  Cycle time: {time.time() - t0:.1f}s", flush=True)
                last_scan = now

                if not setups:
                    print("  No new setup this cycle.", flush=True)

                for s in setups:
                    key = s["key"]
                    elapsed = now - _last_alert.get(key, 0)
                    if elapsed > ALERT_COOLDOWN:
                        if send_alert(format_setup(s)):
                            _last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['tf']} {s['type']}  "
                                f"entry={s['entry']:.{s['digits']}f}",
                                flush=True,
                            )
                    else:
                        remain = int(ALERT_COOLDOWN - elapsed)
                        print(
                            f"  · cooldown  {s['market']} {s['tf']} {s['type']}  "
                            f"{remain // 60}m left",
                            flush=True,
                        )

                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)

            time.sleep(LOOP_TICK)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(20)


# ────────────────────────────────────────────────────────────────────────
# ENTRYPOINT
# ────────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
