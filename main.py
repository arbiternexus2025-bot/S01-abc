"""
================================================================================
  EDGE LAB LIVE  ·  MARIO STRIKE (Single-TF)
  Sweep → BOS → POI → Rejection
  Alert: POI zone + Entry/SL/TP + Invalidation  (Fib-style clarity)
================================================================================
"""
from flask import Flask
import time
import threading
from datetime import datetime, timezone
from telegram_bot import send_alert
from strategy_runner import check_all, select_best, MARKETS, TIMEFRAMES

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "EDGE LAB · MARIO Single OK", 200


SCAN_EVERY = 45
ALERT_COOLDOWN = 3 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_mario(s):
    is_long = s["direction"] == "LONG"
    colour = "🟢" if is_long else "🔴"
    arrow = "▲ LONG" if is_long else "▼ SHORT"
    side = "BUY" if is_long else "SELL"
    zone = s["zone_name"]

    return f"""
🎯 <b>MARIO STRIKE</b>  ·  <b>ENTRY</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>{s['tf']}</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

Liquidity swept → structure broken → rejection at the POI.

📍 <b>POI ({zone})</b>
• Type: <b>{s['poi_type']}</b>
• Zone: {_fmt(s['poi_bot'])} → {_fmt(s['poi_top'])}
• Sweep level: {_fmt(s['sweep_level'])}

✅ <b>TRADE PLAN</b>
• Entry: {_fmt(s['entry'])}
• Stop Loss: {_fmt(s['stop'])}
• Take Profit: {_fmt(s['target'])}
• R:R = 1 : {s['rr']:.1f}

❌ <b>INVALIDATION</b>
Cancel / structure failed if price closes <b>{s['inval_dir']}</b> {_fmt(s['invalidation'])}
(break of the {zone} POI extreme).

🔥 Prefer a {side} at the POI. Do not chase if price has already run.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB LIVE  ·  MARIO STRIKE  ██", flush=True)
    print("  Single-TF  ·  POI + Invalidation alerts", flush=True)
    print("=" * 64, flush=True)
    print(f"  Markets : {', '.join(MARKETS)}", flush=True)
    print(f"  TFs     : {', '.join(TIMEFRAMES)}", flush=True)
    print(f"  Combos  : {len(MARKETS) * len(TIMEFRAMES)}", flush=True)
    print(f"  Poll    : every {SCAN_EVERY}s", flush=True)
    print("=" * 64, flush=True)

    last_alert = {}
    last_scan = 0.0
    cycle = 0

    while True:
        try:
            now = time.time()
            utc = datetime.now(timezone.utc)
            if now - last_scan >= SCAN_EVERY:
                cycle += 1
                print(f"\n{'═' * 64}", flush=True)
                print(f"  CYCLE #{cycle}  ·  {utc.strftime('%Y-%m-%d %H:%M:%S')} UTC", flush=True)
                print(f"{'═' * 64}", flush=True)
                t0 = time.time()
                signals = select_best(check_all())
                print(f"  Cycle time: {time.time() - t0:.1f}s", flush=True)
                last_scan = now

                if not signals:
                    print("  No new ENTRY this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_mario(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['tf']} {s['direction']}",
                                flush=True,
                            )
                    else:
                        remain = int(ALERT_COOLDOWN - (now - last_alert.get(key, 0)))
                        print(
                            f"  · cooldown  {s['market']} {s['direction']}  {remain // 60}m",
                            flush=True,
                        )
                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)
            time.sleep(8)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(20)


if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
