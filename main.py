"""
================================================================================
  EDGE LAB LIVE  ·  D1 INTRABAR CRT + H1 UNMITIGATED FVG
  Phase 1: D1 sweep & return (no close wait)
  Phase 2: H1 FVG after sweep, untested
  Phase 3: Alert only when both are true
================================================================================
"""
from flask import Flask
import time
import threading
from datetime import datetime, timezone
from telegram_bot import send_alert
from strategy_runner import check_all, select_best, MARKETS

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "EDGE LAB · D1 CRT + H1 FVG OK", 200


SCAN_EVERY = 25
ALERT_COOLDOWN = 12 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_alert(s):
    is_buy = s["direction"] == "BUY"
    colour = "🟢" if is_buy else "🔴"
    arrow = "▲ BUY" if is_buy else "▼ SELL"
    fvg_name = "Bullish H1 FVG" if is_buy else "Bearish H1 FVG"

    if is_buy:
        p1 = (
            f"D1 swept <b>below</b> Ref Low {_fmt(s['ref_low'])} "
            f"and traded back <b>above</b> it (intrabar)."
        )
    else:
        p1 = (
            f"D1 swept <b>above</b> Ref High {_fmt(s['ref_high'])} "
            f"and traded back <b>below</b> it (intrabar)."
        )

    return f"""
⚡ <b>D1 CRT + H1 FVG</b>  ·  <b>{s['direction']}</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>D1→H1</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

<b>Phase 1 — D1 CRT</b>
{p1}

📐 Reference (yesterday)
• High: {_fmt(s['ref_high'])}
• Low: {_fmt(s['ref_low'])}
• <b>EQ mid-line: {_fmt(s['eq'])}</b>

📡 Live D1: {_fmt(s['live_price'])}  (H {_fmt(s['live_high'])} / L {_fmt(s['live_low'])})

<b>Phase 2 — {fvg_name}</b>
• Zone: {_fmt(s['fvg_bot'])} → {_fmt(s['fvg_top'])}
• Status: <b>unmitigated</b> (after D1 sweep)

🔥 <b>Phase 3 — TRIGGER</b>
Both conditions true. Bias {s['direction']}.
• First target (EQ): {_fmt(s['target_eq'])}
• Full range: {_fmt(s['target_full'])}
• Invalidate if close {s['inval_dir']} {_fmt(s['invalidation'])}

⚠️ D1 candle still open — manage risk yourself.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB LIVE  ·  D1 CRT + H1 FVG  ██", flush=True)
    print("  Intrabar sweep/return + unmitigated H1 FVG", flush=True)
    print("=" * 64, flush=True)
    print(f"  Markets : {len(MARKETS)} majors + minors + XAU", flush=True)
    print(f"  Route   : D1 → H1", flush=True)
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
                    print("  No D1+H1FVG trigger this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_alert(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['direction']}",
                                flush=True,
                            )
                    else:
                        print(f"  · already sent  {s['market']} {s['direction']}", flush=True)
                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)
            time.sleep(5)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(15)


if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
