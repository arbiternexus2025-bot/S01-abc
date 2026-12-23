"""
================================================================================
  VERTEX VICTOR  ·  EDGE LAB LIVE
  As soon as price sweeps then re-enters [CRL, CRH] → setup armed (no HTF close)
  H4→M15 + H1→M5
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
    return "VERTEX VICTOR · sweep+re-enter OK", 200


SCAN_EVERY = 25
ALERT_COOLDOWN = 6 * 3600


def _fmt(x):
    return f"<code>{x}</code>"


def format_vv(s):
    is_sell = s["direction"] == "SELL"
    colour = "🔴" if is_sell else "🟢"
    arrow = "▼ SELL" if is_sell else "▲ BUY"
    order = "SELL LIMIT" if is_sell else "BUY LIMIT"
    story = (
        f"{s['htf']} swept <b>above CRH</b> and price <b>re-entered [CRL, CRH]</b> "
        "(no close wait)."
        if is_sell else
        f"{s['htf']} swept <b>below CRL</b> and price <b>re-entered [CRL, CRH]</b> "
        "(no close wait)."
    )

    return f"""
🏆 <b>VERTEX VICTOR</b>  ·  #{s['rank']}

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>{s['pair']}</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

{story}
{s['ltf']} FVG locked — arm limit <b>before</b> the retest.

📐 <b>REFERENCE ({s['htf']})</b>
• CRH: {_fmt(s['crh'])}
• CRL: {_fmt(s['crl'])}
• <b>EQ: {_fmt(s['eq'])}</b>
• Sweep extreme: {_fmt(s['sweep_extreme'])}

📍 <b>FVG ({s['ltf']})</b>
• {_fmt(s['fvg_bot'])} → {_fmt(s['fvg_top'])}

✅ <b>ORDER</b>
• <b>{order}</b> @ {_fmt(s['limit'])}
• SL: {_fmt(s['stop'])}
• TP1 EQ: {_fmt(s['tp_eq'])}  (≈ {s['rr_eq']}R)
• TP2 Full: {_fmt(s['tp_full'])}
• Manage: BE at EQ → trail to FULL

📡 Live: {_fmt(s['last'])}  ·  FVG age {s['age_bars']} {s['ltf']} bar(s)
⚠️ {s['htf']} still forming — manage risk yourself.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  VERTEX VICTOR  ·  EDGE LAB LIVE  ██", flush=True)
    print("  Sweep → re-enter [CRL,CRH] → armed  ·  NO HTF close", flush=True)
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
                    print("  No armed setup this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_vv(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} {s['pair']} "
                                f"{s['direction']} LIMIT {s['limit']}",
                                flush=True,
                            )
                    else:
                        remain = int(ALERT_COOLDOWN - (now - last_alert.get(key, 0)))
                        print(f"  · cooldown  {s['market']} {s['htf']}  {remain // 60}m", flush=True)
                print(f"  Next poll in ~{SCAN_EVERY}s", flush=True)
            time.sleep(6)
        except Exception as e:
            print(f"  LOOP ERROR: {e}", flush=True)
            time.sleep(15)


if __name__ == "__main__":
    threading.Thread(target=run_loop, daemon=True).start()
    app.run(host="0.0.0.0", port=10000)
