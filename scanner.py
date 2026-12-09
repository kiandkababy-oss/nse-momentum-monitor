import io
import json
import time
from datetime import datetime, timezone, timedelta
import requests
import yfinance as yf
import pandas as pd
import numpy as np

NSE_EQUITY_CSV_URL = "https://nsearchives.nseindia.com/content/equities/EQUITY_L.csv"

def fetch_all_nse_symbols() -> list[tuple[str, str]]:
    """NSE ki official master list se saare active EQ series stocks fetch karta hai."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "text/csv,text/html,application/xhtml+xml,*/*",
        "Referer": "https://www.nseindia.com/"
    }
    resp = requests.get(NSE_EQUITY_CSV_URL, headers=headers, timeout=25)
    resp.raise_for_status()

    df = pd.read_csv(io.StringIO(resp.text))
    df.columns = [c.strip().upper() for c in df.columns]

    eq_df = df[df["SERIES"].str.strip() == "EQ"].copy()
    symbols = []
    for _, row in eq_df.iterrows():
        sym = str(row["SYMBOL"]).strip()
        name = str(row.get("NAME OF COMPANY", sym)).strip()
        if sym and sym != "nan":
            symbols.append((sym, name))
    return symbols

def compute_rsi(series: pd.Series, period: int = 14) -> pd.Series:
    delta = series.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / period, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    return 100 - (100 / (1 + rs))

def evaluate_stock(sym: str, name: str, df: pd.DataFrame) -> dict | None:
    df = df.dropna(subset=["Close", "Volume"])
    if len(df) < 60:
        return None

    close = df["Close"]
    volume = df["Volume"]

    cmp = float(close.iloc[-1])
    prev_close = float(close.iloc[-2])
    if cmp < 50 or prev_close <= 0:
        return None

    vol_avg20 = float(volume.rolling(20).mean().iloc[-1])
    avg_turnover_cr = (cmp * vol_avg20) / 1e7
    if avg_turnover_cr < 5.0:
        return None

    pct_change = ((cmp - prev_close) / prev_close) * 100
    ema20 = float(close.ewm(span=20, adjust=False).mean().iloc[-1])
    ema50 = float(close.ewm(span=50, adjust=False).mean().iloc[-1])
    ema200 = float(close.ewm(span=200, adjust=False).mean().iloc[-1]) if len(df) >= 200 else ema50

    if not (cmp > ema20 and ema20 > ema50):
        return None

    rsi14 = float(compute_rsi(close, 14).iloc[-1])
    vol_ratio = float(volume.iloc[-1]) / vol_avg20 if vol_avg20 > 0 else 1.0

    high_52w = float(close.max())
    dist_from_high = ((high_52w - cmp) / high_52w) * 100

    bb_std = close.rolling(20).std()
    bb_mid = close.rolling(20).mean()
    bb_width = (4 * bb_std) / bb_mid
    bb_width_avg = bb_width.rolling(20).mean().iloc[-1]
    squeeze_ratio = float(bb_width.iloc[-1] / bb_width_avg) if bb_width_avg > 0 else 1.0

    score = 40
    if ema50 > ema200:
        score += 15
    if 58 <= rsi14 <= 75:
        score += 15
    elif 52 <= rsi14 < 58:
        score += 8
    if dist_from_high <= 5.0:
        score += 15
    elif dist_from_high <= 10.0:
        score += 8
    if vol_ratio >= 1.5:
        score += 10
    elif vol_ratio >= 1.15:
        score += 5
    if squeeze_ratio < 0.90:
        score += 5

    entry_low = round(min(cmp, ema20 * 1.01), 2)
    entry_high = round(cmp * 1.015, 2)
    sl = round(max(ema50 * 0.98, cmp * 0.925), 2)
    risk = max(cmp - sl, cmp * 0.04)
    target = round(cmp + (2 * risk), 2)

    catalyst = (
        f"RSI {rsi14:.1f} | Vol {vol_ratio:.1f}x | Turnover ₹{avg_turnover_cr:.0f}Cr | "
        f"{'Near 52W High' if dist_from_high <= 5 else f'{dist_from_high:.1f}% off 52W High'}"
        f"{' | BB Squeeze' if squeeze_ratio < 0.9 else ''}"
    )

    return {
        "symbol": sym,
        "name": name,
        "sector": "NSE EQ",
        "cmp": round(cmp, 2),
        "changePct": round(pct_change, 2),
        "score": score,
        "rsi": round(rsi14, 1),
        "volRatio": round(vol_ratio, 2),
        "turnoverCr": round(avg_turnover_cr, 1),
        "entryZone": f"₹{entry_low:,.0f} – ₹{entry_high:,.0f}",
        "entry": round(cmp, 2),
        "sl": sl,
        "target": target,
        "catalyst": catalyst
    }

def scan_all_nse():
    all_stocks = fetch_all_nse_symbols()
    print(f"Total active NSE EQ symbols fetched: {len(all_stocks)}")

    results = []
    batch_size = 120

    for i in range(0, len(all_stocks), batch_size):
        batch = all_stocks[i : i + batch_size]
        tickers = [f"{sym}.NS" for sym, _ in batch]
        print(f"Scanning batch {i // batch_size + 1} ({len(tickers)} stocks)...")

        try:
            data = yf.download(
                tickers,
                period="1y",
                interval="1d",
                group_by="ticker",
                progress=False,
                threads=True
            )
            for sym, name in batch:
                ticker = f"{sym}.NS"
                try:
                    stock_df = data[ticker] if len(tickers) > 1 else data
                    evaluated = evaluate_stock(sym, name, stock_df)
                    if evaluated:
                        results.append(evaluated)
                except Exception:
                    continue
        except Exception as batch_err:
            print(f"Batch error: {batch_err}")

        time.sleep(1.5)

    results.sort(key=lambda x: (x["score"], x["volRatio"], x["turnoverCr"]), reverse=True)
    top30 = results[:30]

    for idx, item in enumerate(top30, start=1):
        item["rank"] = idx
        item["tier"] = 1 if idx <= 10 else (2 if idx <= 20 else 3)

    ist_now = datetime.now(timezone(timedelta(hours=5, minutes=30)))
    output = {
        "updatedAt": ist_now.strftime("%d %b %Y, %I:%M %p IST"),
        "scannedUniverse": len(all_stocks),
        "qualifiedCount": len(results),
        "count": len(top30),
        "stocks": top30
    }

    with open("stocks.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print(f"Done! Scanned {len(all_stocks)} NSE stocks -> {len(results)} qualified -> Top 30 saved.")

if __name__ == "__main__":
    scan_all_nse()
