import os
import json
import time
from datetime import datetime, timezone, timedelta
import requests

PORTFOLIO_ID = "5326578112370546433"
BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID")
STATE_FILE = "last_state.json"

CHECK_INTERVAL = 5    # 縮短為每 5 秒即時檢查一次
RUN_DURATION = 300    # 延長單輪持續監控至 5 分鐘（300 秒），減少排程交接空窗

TW_TZ = timezone(timedelta(hours=8))

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
    "Content-Type": "application/json",
    "Origin": "https://www.binance.com",
    "Referer": f"https://www.binance.com/zh-TW/copy-trading/lead-details/{PORTFOLIO_ID}",
    "clienttype": "web",
    "lang": "zh-TW",
}


def send_tg(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    try:
        requests.post(url, json={"chat_id": CHAT_ID, "text": text}, timeout=5)
    except Exception as e:
        print("Telegram 發送失敗:", e)


def fmt_time(ms):
    if not ms:
        return "未知時間"
    try:
        dt = datetime.fromtimestamp(int(ms) / 1000, tz=TW_TZ)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    except Exception:
        return "未知時間"


def fmt_direction(side, pos_side):
    s = str(side).upper()
    ps = str(pos_side).upper()
    if ps == "LONG":
        return "開多 🟢" if s == "BUY" else "平多 ⚪"
    if ps == "SHORT":
        return "開空 🔴" if s == "SELL" else "平空 ⚪"
    return f"{s} {ps}".strip()


def fetch_post(session, url, payload):
    try:
        r = session.post(url, json=payload, timeout=5)
        data = r.json()
        if data.get("code") == "000000" and data.get("data"):
            return data["data"].get("list", [])
    except Exception as e:
        print("抓取失敗:", e)
    return []


def load_state():
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r") as f:
            return set(json.load(f))
    return set()


def save_state(ids):
    with open(STATE_FILE, "w") as f:
        json.dump(list(ids)[-150:], f)


def check_once(session, seen, is_first_run):
    alerts = []
    changed = False

    # 1. 監控公開成交紀錄
    trades = fetch_post(
        session,
        "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/trade-history",
        {"portfolioId": PORTFOLIO_ID, "pageNumber": 1, "pageSize": 10},
    )
    for t in reversed(trades):
        uid = f"trade_{t.get('symbol')}_{t.get('time')}_{t.get('qty')}_{t.get('price')}"
        if uid not in seen:
            seen.add(uid)
            changed = True
            symbol = t.get("symbol", "N/A")
            price = float(t.get("price") or 0)
            qty = float(t.get("qty") or 0)
            total_val = price * qty
            direction = fmt_direction(t.get("side", ""), t.get("positionSide", ""))
            time_str = fmt_time(t.get("time"))

            msg = (
                f"⚡ 新成交紀錄\n"
                f"幣種：{symbol}\n"
                f"方向：{direction}\n"
                f"價格：{price:g} USDT\n"
                f"數量：{qty:g}\n"
                f"總價值：{total_val:,.2f} USDT\n"
                f"時間：{time_str} (UTC+8)"
            )
            alerts.append(msg)

    # 2. 監控歷史平倉紀錄
    positions = fetch_post(
        session,
        "https://www.binance.com/bapi/futures/v1/friendly/future/copy-trade/lead-portfolio/position-history",
        {"portfolioId": PORTFOLIO_ID, "pageNumber": 1, "pageSize": 5},
    )
    for p in reversed(positions):
        uid = f"pos_{p.get('symbol')}_{p.get('opened')}_{p.get('closed')}"
        if uid not in seen:
            seen.add(uid)
            changed = True
            symbol = p.get("symbol", "N/A")
            avg_cost = float(p.get("avgCost") or 0)
            avg_close = float(p.get("avgClosePrice") or 0)
            closed_vol = float(p.get("closedVolume") or 0)
            total_val = avg_close * closed_vol
            pnl = float(p.get("closingPnl") or 0)
            time_str = fmt_time(p.get("closed"))

            msg = (
                f"🏁 新平倉結算\n"
                f"幣
