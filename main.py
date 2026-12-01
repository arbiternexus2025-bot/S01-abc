"""
================================================================================
  EDGE LAB LIVE  ·  0.50 FIB L-STRUCTURE  ·  5 CHAMPIONS
  XAUUSD M1/M5/H1 L5R5 · USDJPY H1 L4R4 · EURUSD H1 L4R4
  Entry 0.50 · SL 0.607 · TP1 0.27 · M1 execution
================================================================================
"""
from flask import Flask
import time
import threading
from datetime import datetime, timezone
from telegram_bot import send_alert
from strategy_runner import check_all, select_best
from champion_engine import CHAMPIONS

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "EDGE LAB · 0.50 Fib L-Structure OK", 200


SCAN_EVERY = 90  # ~1.5 min — structure does not need 40s spam
ALERT_COOLDOWN = 4 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_setup(s):
    is_sell = s["type"] == "SELL"
    colour = "🔴" if is_sell else "🟢"
    arrow = "SELL" if is_sell else "BUY"
    piv = f"L{s['pivot']}R{s['pivot']}"

    if is_sell:
        seq = (
            f"H1 {_fmt(s.get('H1'))} → L1 {_fmt(s.get('L1'))} → "
            f"LH {_fmt(s.get('H2'))} → LL {_fmt(s.get('L2'))}"
        )
    else:
        seq = (
            f"L1 {_fmt(s.get('L1'))} → H1 {_fmt(s.get('H1'))} → "
            f"HL {_fmt(s.get('L2'))} → HH {_fmt(s.get('H2'))}"
        )

    return f"""
🚨 <b>{s['market']} {s['tf']} SETUP</b> 🚨

{colour} Direction: <b>{arrow}</b>
Pivot: <b>{piv}</b>

📍 <b>STRUCTURE</b>
{seq}

✅ <b>TRADE PLAN</b>
• Entry (0.50): {_fmt(s['entry'])}
• Stop Loss (0.607): {_fmt(s['sl'])}
• Take Profit (0.27): {_fmt(s['tp1'])}
• Leg size: {_fmt(s['leg'])}

⚠️ <b>TRIGGER</b>
Drop to <b>M1</b> and enter when price <b>touches</b> {_fmt(s['entry'])}.
Do not limit-order on the setup TF — execute on M1 touch.

❌ <b>INVALIDATION</b>
Cancel if an M1 candle <b>CLOSES {s['inval_dir']}</b> {_fmt(s['inval'])} ({s['inval_name']}).
Also cancel if setup-TF closes past that level before entry is touched.

🔥 TP1 is the end — close 100% at 0.27. Do not hold for extension.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB  ·  0.50 FIB L-STRUCTURE  ██", flush=True)
    print("  Champions:", flush=True)
    for ch in CHAMPIONS:
        print(f"    • {ch['market']:7s} {ch['tf']:3s}  L{ch['piv']}R{ch['piv']}", flush=True)
    print(f"  Fib     : Entry 0.50 · SL 0.607 · TP1 0.27", flush=True)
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
                    print("  No new setup this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_setup(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['tf']} {s['type']} @ {s['entry']}",
                                flush=True,
                            )
                    else:
                        remain = int(ALERT_COOLDOWN - (now - last_alert.get(key, 0)))
                        print(
                            f"  · cooldown  {s['market']} {s['type']}  {remain // 60}m",
                            flush=True,
                        )
                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)
            time.sleep(10)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(20)


if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
