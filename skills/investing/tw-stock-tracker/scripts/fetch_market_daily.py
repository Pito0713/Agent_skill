"""全市場日線：上市 MI_INDEX、上櫃 afterTrading/otc，皆為「某一天、全市場」一次請求。

寫入全市場 DB（db.MARKET_DB_PATH），不寫 tracker.db：上櫃全市場表的成交股數與逐檔表
差約 1–2%，混用會讓同一檔的單檔分析分數隨資料源改變。篩選結果要以逐檔資料覆核。

除權息：上市看「漲跌(+/-)」的 X 標記，金額由 TWT48U_ALL／TWT49U 補；
上櫃存官方「漲跌」，事後逐檔與前一交易日收盤比對反推（同 fetch_tpex.parse_days 的邏輯）。

用法：
  python3 fetch_market_daily.py sync [--days 200]   # 補最近 N 個曆日缺的交易日並重算還原價
"""

import argparse
import sys
import time
from datetime import date, timedelta

import db
import fetch_tpex
import fetch_twse
from market_calendar import MARKETS, drop_one_sided_holidays, weekdays_between
from market_exdiv import clear_twse_no_comparison, detect_tpex_exdiv
from market_parse import parse_tpex, parse_tpex_exright, parse_twse
# 以下僅為重新匯出：拆檔前這些名稱定義在本模組，screen.py 與測試仍經由 fetch_market_daily 取用
from market_calendar import confirmed_holidays, has_unconfirmed_gap, previous_trading_days  # noqa: F401
from market_parse import TPEX_EXRIGHT_FIELDS, TPEX_FIELDS, TWSE_FIELDS, TWSE_NO_DATA, TWSE_TABLE  # noqa: F401

TWSE_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX?date=%s&type=ALLBUT0999&response=json"
TPEX_URL = "https://www.tpex.org.tw/www/zh-tw/afterTrading/otc?date=%s&type=EW&response=json"
TWSE_INDUSTRY_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap03_L"
TPEX_INDUSTRY_URL = "https://www.tpex.org.tw/openapi/v1/mopsfin_t187ap03_O"
# 上櫃除權除息計算結果表：全市場、可查日期區間。全市場日線表的「漲跌」在除權息日填「除息」等文字，
# 推不出金額，要靠這張表的官方參考價
TPEX_EXRIGHT_URL = "https://www.tpex.org.tw/www/zh-tw/bulletin/exDailyQ?startDate=%s&endDate=%s&response=json"
REQUEST_GAP_SEC = 3.0
UNPUBLISHED_GRACE_DAYS = 7
DEFAULT_DAYS = 200          # 約 135 個交易日：評分要 60 根，MACD／RSI 暖機再多抓


def _request(day, market):
    if market == "TWSE":
        return parse_twse(fetch_twse._get_json(TWSE_URL % day.strftime("%Y%m%d")), day)
    return parse_tpex(fetch_tpex._get_json(TPEX_URL % day.strftime("%Y/%m/%d")), day)


def is_fetched(conn, day, market):
    return conn.execute("SELECT 1 FROM market_fetches WHERE date = ? AND market = ?",
                        (day.isoformat(), market)).fetchone() is not None


def save_day(conn, day, market, quotes):
    iso = day.isoformat()
    # 上市的 X 標記是官方資料，重抓直接覆寫；上櫃旗標由 detect_tpex_exdiv 判定，
    # 重抓時保留既有值——前一交易日不確定而無法重判時，不能讓已知（含金額未知）的除權息日消失
    keep_flag = market == "TPEx"
    conn.executemany(
        "INSERT INTO daily_quotes (ticker, date, open, high, low, close, volume, is_exdiv, adj_close,"
        " turnover) VALUES (?, ?, ?, ?, ?, ?, ?, ?, NULL, ?) ON CONFLICT(ticker, date) DO UPDATE SET"
        " open = excluded.open, high = excluded.high, low = excluded.low, close = excluded.close,"
        " volume = excluded.volume, adj_close = NULL, turnover = excluded.turnover"
        + ("" if keep_flag else ", is_exdiv = excluded.is_exdiv"),
        [(q["ticker"], iso, q["open"], q["high"], q["low"], q["close"], q["volume"],
          q.get("is_exdiv", 0), q["turnover"]) for q in quotes])
    if market == "TPEx":
        conn.executemany("INSERT OR REPLACE INTO tpex_changes (ticker, date, change) VALUES (?, ?, ?)",
                         [(q["ticker"], iso, q["change"]) for q in quotes])
    conn.executemany(
        "INSERT INTO securities (ticker, name, market) VALUES (?, ?, ?)"
        " ON CONFLICT(ticker) DO UPDATE SET name = excluded.name, market = excluded.market",
        [(q["ticker"], q["name"], market) for q in quotes])
    if quotes:
        conn.execute("INSERT OR REPLACE INTO market_fetches (date, market, rows) VALUES (?, ?, ?)",
                     (iso, market, len(quotes)))
    conn.commit()


def fetch_day(conn, day, force=False):
    """抓一天、兩個市場。休市要兩個市場都回空才記（TWSE 的查無資料回應不帶日期，單看一邊不可靠）；
    一邊有資料、一邊空 → 拋錯不記，下次重試。回傳請求次數。"""
    pending = [m for m in MARKETS if force or not is_fetched(conn, day, m)]
    results = {}
    for market in pending:
        time.sleep(REQUEST_GAP_SEC)
        results[market] = _request(day, market)
    for market, quotes in results.items():
        save_day(conn, day, market, quotes)
    empty = [m for m, quotes in results.items() if not quotes]
    if not empty:
        return len(pending)
    other_rows = [r["rows"] for r in conn.execute(
        "SELECT rows FROM market_fetches WHERE date = ?", (day.isoformat(),))]
    if any(other_rows) or len(empty) < len(results):
        raise RuntimeError("%s %s 回空但另一市場有資料，不記為休市" % (day, "、".join(empty)))
    if day < date.today() - timedelta(days=UNPUBLISHED_GRACE_DAYS):   # 兩市場皆無資料才走到這裡
        conn.executemany("INSERT OR REPLACE INTO market_fetches (date, market, rows) VALUES (?, ?, 0)",
                         [(day.isoformat(), m) for m in empty])
        conn.commit()
    return len(pending)


def fetch_days(conn, start, end):
    """start ~ end 每個平日、兩個市場，已抓過的略過。回傳本次請求次數。"""
    return sum(fetch_day(conn, day) for day in weekdays_between(start, end))


def fill_tpex_exright(conn, start, end):
    """逐月查上櫃除權息結果表，以官方比例寫入 dividends（rebuild 有 ref_ratio 時直接用它）。回傳筆數。"""
    saved = 0
    cursor = start.replace(day=1)
    while cursor <= end:
        month_end = min((cursor + timedelta(days=32)).replace(day=1) - timedelta(days=1), end)
        time.sleep(REQUEST_GAP_SEC)
        events = parse_tpex_exright(fetch_tpex._get_json(
            TPEX_EXRIGHT_URL % (max(cursor, start).strftime("%Y/%m/%d"), month_end.strftime("%Y/%m/%d"))))
        conn.executemany(
            "INSERT INTO dividends (ticker, ex_date, cash, stock_ratio, sub_ratio, sub_price, source, ref_ratio)"
            " VALUES (?, ?, 0, 0, 0, 0, 'TPEX_EXDAILY', ?) ON CONFLICT(ticker, ex_date) DO UPDATE SET"
            " ref_ratio = excluded.ref_ratio, source = excluded.source", events)
        conn.executemany("UPDATE daily_quotes SET is_exdiv = 1 WHERE ticker = ? AND date = ?",
                         [(ticker, day) for ticker, day, _ in events])
        saved += len(events)
        cursor = month_end + timedelta(days=1)
    conn.commit()
    return saved


def rebuild_all(conn):
    """全部標的重算還原價；上市金額未知的除權息日以 TWT49U 一次補齊後再算。回傳仍未知的筆數。"""
    tickers = [r["ticker"] for r in conn.execute("SELECT ticker, market FROM securities")]
    markets = dict(conn.execute("SELECT ticker, market FROM securities").fetchall())
    unknown = {}
    for ticker in tickers:
        _, dates = fetch_twse.rebuild_adj_close(conn, ticker)
        if dates:
            unknown[ticker] = dates
    twse_unknown = sorted({d for t, dates in unknown.items() if markets[t] == "TWSE" for d in dates})
    if twse_unknown:
        fetch_twse.fill_historical_exdiv(conn, twse_unknown)
        print("  上市「不比價」非除權息、清掉旗標 %d 筆" % clear_twse_no_comparison(conn), flush=True)
        for ticker in [t for t in unknown if markets[t] == "TWSE"]:
            _, dates = fetch_twse.rebuild_adj_close(conn, ticker)
            unknown[ticker] = dates
    return sum(len(dates) for dates in unknown.values())


def sync_industries(conn):
    """上市、上櫃公司基本資料的產業代碼。回傳寫入筆數。"""
    pairs = [(r["公司代號"].strip(), (r.get("產業別") or "").strip() or None)
             for r in fetch_twse._get_json(TWSE_INDUSTRY_URL)]
    time.sleep(REQUEST_GAP_SEC)
    pairs += [(r["SecuritiesCompanyCode"].strip(), (r.get("SecuritiesIndustryCode") or "").strip() or None)
              for r in fetch_tpex._get_json(TPEX_INDUSTRY_URL)]
    conn.executemany("UPDATE securities SET industry_code = ? WHERE ticker = ?",
                     [(code, ticker) for ticker, code in pairs])
    conn.commit()
    return len(pairs)


def sync(conn, days):
    today = date.today()
    dropped = drop_one_sided_holidays(conn)
    print("抓取全市場日線（最近 %d 個曆日，已抓過的略過；清掉單邊休市紀錄 %d 筆）" % (days, dropped), flush=True)
    requested = fetch_days(conn, today - timedelta(days=days), today)
    print("  本次請求 %d 次；除權息預告表 %d 筆" % (requested, fetch_twse.sync_dividends(conn)), flush=True)
    print("  上櫃反推除權息 %d 筆" % detect_tpex_exdiv(conn), flush=True)
    print("  上櫃除權息結果表 %d 筆" % fill_tpex_exright(conn, today - timedelta(days=days), today), flush=True)
    print("  重算還原價：仍有 %d 個除權息日金額未知" % rebuild_all(conn), flush=True)
    print("  產業代碼 %d 筆" % sync_industries(conn), flush=True)


def main():
    parser = argparse.ArgumentParser(description="抓取上市／上櫃全市場日線到全市場 DB")
    sub = parser.add_subparsers(dest="command", required=True)
    sync_parser = sub.add_parser("sync", help="補最近 N 個曆日缺的交易日並重算還原價")
    sync_parser.add_argument("--days", type=int, default=DEFAULT_DAYS)
    args = parser.parse_args()
    conn = db.connect_market()
    try:
        sync(conn, args.days)
    except RuntimeError as error:
        print("錯誤：%s" % error, file=sys.stderr)
        sys.exit(1)
    finally:
        conn.close()


if __name__ == "__main__":
    main()
