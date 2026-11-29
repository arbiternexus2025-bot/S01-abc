"""
================================================================================
  EDGE LAB LIVE  ·  L5R5 MARKET STRUCTURE
  XAUUSD + USDJPY  ·  M15 only

  SELL → H1 → L1 → Lower High (H2) → Lower Low (L2)
  BUY  → L1 → H1 → Higher Low (L2) → Higher High (H2)

  Pivot L5R5 · no look-ahead · no duplicate structure alerts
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
    return "EDGE LAB · L5R5 XAU+JPY M15 OK", 200


SCAN_EVERY = 45
STRUCTURE_COOLDOWN = 6 * 3600


def _fmt(x):
    if x is None:
        return "—"
    return f"<code>{x}</code>"


def format_structure(s):
    is_buy = s["type"] == "BUY"
    colour = "🟢" if is_buy else "🔴"
    title = "BUY STRUCTURE" if is_buy else "SELL STRUCTURE"
    arrow = "▲ BULLISH" if is_buy else "▼ BEARISH"

    if is_buy:
        story = (
            "Sequence confirmed on M15 (L5R5 pivots):\n"
            f"L1 {_fmt(s['L1'])} → H1 {_fmt(s['H1'])} → "
            f"Higher Low L2 {_fmt(s['L2'])} → Higher High H2 {_fmt(s['H2'])}"
        )
        levels = f"""• L1 (first low): {_fmt(s['L1'])}
• H1 (first high): {_fmt(s['H1'])}
• L2 (higher low): {_fmt(s['L2'])}
• H2 (higher high): {_fmt(s['H2'])}"""
        action = (
            f"Bullish structure is complete. Bias stays long while price holds "
            f"above {_fmt(s['invalidation'])}. A break and close back below that "
            "level weakens the structure."
        )
    else:
        story = (
            "Sequence confirmed on M15 (L5R5 pivots):\n"
            f"H1 {_fmt(s['H1'])} → L1 {_fmt(s['L1'])} → "
            f"Lower High H2 {_fmt(s['H2'])} → Lower Low L2 {_fmt(s['L2'])}"
        )
        levels = f"""• H1 (first high): {_fmt(s['H1'])}
• L1 (first low): {_fmt(s['L1'])}
• H2 (lower high): {_fmt(s['H2'])}
• L2 (lower low): {_fmt(s['L2'])}"""
        action = (
            f"Bearish structure is complete. Bias stays short while price holds "
            f"below {_fmt(s['invalidation'])}. A break and close back above that "
            "level weakens the structure."
        )

    return f"""
🏛 <b>L5R5 STRUCTURE</b>  ·  <b>{title}</b>

━━━━━━━━━━━━━━━━━━━━
<b>{s['market']}</b>   ·   <b>M15</b>
{colour}  <b>{arrow}</b>
━━━━━━━━━━━━━━━━━━━━

{story}

📍 <b>STRUCTURE LEVELS</b>
{levels}

Last close: {_fmt(s['last_close'])}
Pivot: <b>{s['pivot']}</b>  ·  Confirmed {s['age_bars']} bar(s) ago

🔥 <b>WHAT TO DO</b>
{action}
This is a <b>structure alert</b>, not an auto entry. Wait for your own entry model.
""".strip()


def run_loop():
    print("=" * 64, flush=True)
    print("  ██  EDGE LAB LIVE  ·  L5R5 STRUCTURE  ██", flush=True)
    print("  SELL: H1→L1→LH(H2)→LL(L2)", flush=True)
    print("  BUY : L1→H1→HL(L2)→HH(H2)", flush=True)
    print("=" * 64, flush=True)
    print(f"  Markets : {', '.join(MARKETS)}", flush=True)
    print(f"  TF      : {', '.join(TIMEFRAMES)}", flush=True)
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
                    print("  No new structure this cycle.", flush=True)
                for s in signals:
                    key = s["key"]
                    if now - last_alert.get(key, 0) > STRUCTURE_COOLDOWN:
                        if send_alert(format_structure(s)):
                            last_alert[key] = now
                            print(
                                f"  ★ TELEGRAM  {s['market']} M15 {s['type']}",
                                flush=True,
                            )
                    else:
                        remain = int(STRUCTURE_COOLDOWN - (now - last_alert.get(key, 0)))
                        print(
                            f"  · cooldown  {s['market']} {s['type']}  {remain // 60}m left",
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
