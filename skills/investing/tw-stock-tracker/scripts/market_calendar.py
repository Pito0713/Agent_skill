"""全市場 DB 的交易日曆：確認休市、漏抓偵測、確定的前一交易日。

由 fetch_market_daily 匯入並重新匯出（screen.py 等透過 fetch_market_daily 使用這些名稱）。
"""

from datetime import date, timedelta

MARKETS = ("TWSE", "TPEx")


def weekdays_between(start, end):
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            yield cursor
        cursor += timedelta(days=1)


def confirmed_holidays(conn):
    """兩個市場都記為 0 筆的日子。單一市場的 0 筆不算（舊版程式曾單邊回空就記錄）。"""
    return {r[0] for r in conn.execute("SELECT date FROM market_fetches WHERE rows = 0"
                                       " GROUP BY date HAVING COUNT(*) = %d" % len(MARKETS))}


def drop_one_sided_holidays(conn):
    """清掉單邊 0 筆的紀錄讓它重抓。回傳清掉的筆數。"""
    cursor = conn.execute("DELETE FROM market_fetches WHERE rows = 0 AND date NOT IN (SELECT date FROM"
                          " market_fetches WHERE rows = 0 GROUP BY date HAVING COUNT(*) = %d)" % len(MARKETS))
    conn.commit()
    return cursor.rowcount


def has_unconfirmed_gap(holidays, earlier, later):
    """earlier 與 later（不含）之間是否有平日既不是交易日也不是確認休市——可能漏抓一天。"""
    gap = weekdays_between(date.fromisoformat(earlier) + timedelta(days=1),
                           date.fromisoformat(later) - timedelta(days=1))
    return any(day.isoformat() not in holidays for day in gap)


def previous_trading_days(conn):
    """{上櫃交易日: 確定的前一交易日}。兩者之間的每個平日都必須是確認休市，
    否則中間可能漏抓一天，拿更早的收盤比對會把正常漲跌誤判成除權息。"""
    holidays = confirmed_holidays(conn)
    trading = [r[0] for r in conn.execute(
        "SELECT date FROM market_fetches WHERE market = 'TPEx' AND rows > 0 ORDER BY date")]
    return {current: prev for prev, current in zip(trading, trading[1:])
            if not has_unconfirmed_gap(holidays, prev, current)}
