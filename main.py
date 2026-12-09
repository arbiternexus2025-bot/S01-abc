"""
================================================================================
  EDGE LAB LIVE  ·  S56 PURE 3-CANDLE CRT
  Ranked champions · EQ mid-line TP · Fresh LTF confirmation only
================================================================================
"""
from flask import Flask
import time
import threading
from datetime import datetime, timezone
from telegram_bot import send_alert
from strategy_runner import check_all, select_best
from s56_engine import CHAMPIONS

app = Flask(__name__)


@app.route("/")
@app.route("/health")
def health():
    return "EDGE LAB · S56 Pure 3-Candle CRT OK", 200


SCAN_EVERY = 60  # faster poll — anti late delivery
ALERT_COOLDOWN = 4 * 3600


def _fmt(x):
    if x is None:
        return "—"
    return f"<code>{x}</code>"


def format_s56(s):
    is_long = s["direction"] == "LONG"
    colour = "🟢" if is_long else "🔴"
    arrow = "▲ LONG" if is_long else "▼ SHORT"
    side = "BUY" if is_long else "SELL"

    return f"""
🚨 <b>S56 CRT</b>  ·  Rank <b>#{s['rank']}</b>  ·  <b>{s['label']}</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>{s['pair']}</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

📐 <b>3-CANDLE REFERENCE</b>
• High: {_fmt(s['ref_high'])}
• Low: {_fmt(s['ref_low'])}
• <b>EQ mid-line: {_fmt(s['eq'])}</b>
• Sweep extreme: {_fmt(s['sweep_extreme'])}

✅ <b>TRADE PLAN</b>
• Entry: {_fmt(s['entry'])}  (LTF momentum close)
• Stop Loss: {_fmt(s['stop'])}  (beyond sweep)
• Take Profit: {_fmt(s['target'])}  (EQ 50%)
• R:R ≈ {s['rr'] if s['rr'] is not None else '—'}
• Vol ratio: {s['vol_ratio']}

❌ <b>INVALIDATION</b>
Cancel if price closes <b>{s['inval_dir']}</b> {_fmt(s['invalidation'])}.

🔥 {side} is live on confirmation. Manage at EQ — do not wait for full range unless planned.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB LIVE  ·  S56 PURE 3-CANDLE CRT  ██", flush=True)
    print("  Ranked champions · EQ TP · fresh confirmation only", flush=True)
    print("=" * 64, flush=True)
    for ch in CHAMPIONS:
        print(
            f"  #{ch['rank']:02d}  {ch['market']:7s}  {ch['htf']}→{ch['ltf']:3s}  {ch['label']}",
            flush=True,
        )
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
                    print("  No fresh CRT confirmation this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > ALERT_COOLDOWN:
                        if send_alert(format_s56(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  #{s['rank']} {s['market']} "
                                f"{s['pair']} {s['direction']}",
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
