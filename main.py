"""
================================================================================
  VERTEX VICTOR  ·  EDGE LAB LIVE
  The turning point. The victor.

  S59 Intrabar CRT + LTF FVG — PRE-RETEST alerts
  CRH · CRL · EQ · FVG · LIMIT · SL
================================================================================
"""
from flask import Flask
import time
import threading
from datetime import datetime, timezone
from telegram_bot import send_alert
from strategy_runner import check_all, select_best
from s59_engine import ROUTES

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "VERTEX VICTOR · S59 Pre-Retest OK", 200


SCAN_EVERY = 45
ALERT_COOLDOWN = 6 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_vv(s):
    is_sell = s["direction"] == "SELL"
    colour = "🔴" if is_sell else "🟢"
    arrow = "▼ SELL" if is_sell else "▲ BUY"
    side = "SELL" if is_sell else "BUY"
    order = "SELL LIMIT" if is_sell else "BUY LIMIT"

    return f"""
🏆 <b>VERTEX VICTOR</b>  ·  Rank <b>#{s['rank']}</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>{s['pair']}</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

The range has been swept and returned. An unmitigated FVG is locked.
Place the limit <b>before</b> price revisits the zone.

📐 <b>CANDLE RANGE (HTF)</b>
• CRH (High): {_fmt(s['crh'])}
• CRL (Low): {_fmt(s['crl'])}
• <b>EQ mid-line: {_fmt(s['eq'])}</b>
• Sweep extreme: {_fmt(s['sweep_extreme'])}

📍 <b>FVG ZONE (LTF)</b>
• Top: {_fmt(s['fvg_top'])}
• Bottom: {_fmt(s['fvg_bot'])}

✅ <b>ORDER CARD</b>
• <b>{order}</b> @ {_fmt(s['limit'])}  (FVG midpoint)
• Stop Loss: {_fmt(s['stop'])}
• Target 1 (EQ): {_fmt(s['tp_eq'])}  ·  R:R ≈ {s['rr_eq']}
• Target 2 (Full): {_fmt(s['tp_full'])}

📡 Last price: {_fmt(s['last'])}
⏱ FVG age: {s['age_bars']} LTF bar(s)

🔥 Arm the limit now. Do not chase if the zone is already spent.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  VERTEX VICTOR  ·  EDGE LAB LIVE  ██", flush=True)
    print("  Turning point. Victor.  ·  S59 pre-retest", flush=True)
    print("=" * 64, flush=True)
    for r in ROUTES:
        print(f"  #{r['rank']}  {r['market']:7s}  {r['label']}", flush=True)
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
                    print("  No fresh pre-retest setup this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_vv(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  #{s['rank']} {s['market']} "
                                f"{s['pair']} {s['direction']} LIMIT {s['limit']}",
                                flush=True,
                            )
                    else:
                        remain = int(ALERT_COOLDOWN - (now - last_alert.get(key, 0)))
                        print(
                            f"  · cooldown  #{s['rank']} {s['market']}  {remain // 60}m",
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
