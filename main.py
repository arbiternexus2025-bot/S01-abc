"""
================================================================================
  EDGE LAB LIVE  ·  INTRABAR CRT (Sweep & Return)
  Reference = previous completed candle
  Trigger = mid-candle sweep of extreme + return inside (NO close wait)
  Majors + minors + XAUUSD · D1 only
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
    return "EDGE LAB · Intrabar CRT OK", 200


SCAN_EVERY = 20  # aggressive — need near-tick awareness of forming bar
# Same key must never re-fire (state also blocks per bar)
ALERT_COOLDOWN = 12 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_alert(s):
    is_buy = s["direction"] == "BUY"
    colour = "🟢" if is_buy else "🔴"
    arrow = "▲ BUY" if is_buy else "▼ SELL"
    side = "BUY" if is_buy else "SELL"

    if is_buy:
        story = (
            f"Live price swept <b>below</b> Ref Low {_fmt(s['ref_low'])}, "
            f"then traded back <b>above</b> it on the same candle."
        )
        action = (
            f"Bias {side}. EQ mid-line {_fmt(s['eq'])} is the first target zone. "
            f"Full range target {_fmt(s['target_full'])}. "
            f"Invalidate if price closes {s['inval_dir']} {_fmt(s['invalidation'])}."
        )
    else:
        story = (
            f"Live price swept <b>above</b> Ref High {_fmt(s['ref_high'])}, "
            f"then traded back <b>below</b> it on the same candle."
        )
        action = (
            f"Bias {side}. EQ mid-line {_fmt(s['eq'])} is the first target zone. "
            f"Full range target {_fmt(s['target_full'])}. "
            f"Invalidate if price closes {s['inval_dir']} {_fmt(s['invalidation'])}."
        )

    return f"""
⚡ <b>INTRABAR CRT</b>  ·  <b>{s['direction']} SETUP</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>{s['tf']}</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

{story}

📐 <b>REFERENCE (previous candle)</b>
• High: {_fmt(s['ref_high'])}
• Low: {_fmt(s['ref_low'])}
• <b>EQ mid-line: {_fmt(s['eq'])}</b>

📡 <b>LIVE</b>
• Price: {_fmt(s['live_price'])}
• Forming High: {_fmt(s['live_high'])}
• Forming Low: {_fmt(s['live_low'])}

🔥 <b>ACTION</b>
{action}

⚠️ Triggered <b>intrabar</b> — candle still open. Manage risk yourself.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB LIVE  ·  INTRABAR CRT  ██", flush=True)
    print("  Sweep extreme → return inside · NO close wait", flush=True)
    print("=" * 64, flush=True)
    print(f"  Markets : {len(MARKETS)} (majors + minors + XAU)", flush=True)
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
                    print("  No intrabar CRT trigger this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_alert(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['tf']} {s['direction']}",
                                flush=True,
                            )
                    else:
                        print(f"  · already sent  {s['market']} {s['tf']} {s['direction']}", flush=True)
                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)
            time.sleep(5)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(15)


if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
