import json
import os
import requests

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
DASHBOARD_URL = os.environ.get("DASHBOARD_URL", "").strip()

def send_telegram_summary():
    if not BOT_TOKEN or not CHAT_ID:
        print("Telegram secrets missing; skipping notification.")
        return

    with open("stocks.json", "r", encoding="utf-8") as f:
        data = json.load(f)

    stocks = data.get("stocks", [])[:10]
    updated_at = data.get("updatedAt", "")
    scanned = data.get("scannedUniverse", 0)
    qualified = data.get("qualifiedCount", 0)

    lines = [
        "🚀 *NSE Daily Momentum Top 10 (Delivery)*",
        f"🕒 `{updated_at}`",
        f"📊 Scanned: {scanned} | Qualified: {qualified}",
        ""
    ]

    for s in stocks:
        chg = f"+{s['changePct']}%" if s["changePct"] >= 0 else f"{s['changePct']}%"
        lines.append(
            f"*{s['rank']}. {s['symbol']}* — ₹{s['cmp']:,.2f} ({chg})\n"
            f"   Score: `{s['score']}/100` | RSI: `{s['rsi']}` | Vol: `{s['volRatio']}x`\n"
            f"   Entry: `{s['entryZone']}` | SL: `₹{s['sl']:,.0f}` | Tgt: `₹{s['target']:,.0f}`"
        )

    if DASHBOARD_URL:
        lines.append("")
        lines.append(f"📱 [Open Full 30-Stock Dashboard]({DASHBOARD_URL})")

    message_text = "\n".join(lines)

    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": CHAT_ID,
        "text": message_text,
        "parse_mode": "Markdown",
        "disable_web_page_preview": True
    }
    resp = requests.post(url, json=payload, timeout=20)
    resp.raise_for_status()
    print("Telegram Top 10 summary sent successfully!")

if __name__ == "__main__":
    send_telegram_summary()
