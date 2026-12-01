"""全市場 DB 的除權息旗標判定：上櫃逐檔反推、上市「不比價」X 標記清理。只讀寫本地 DB，不打網路。

由 fetch_market_daily 匯入並重新匯出。
"""

import fetch_tpex
from market_calendar import confirmed_holidays, has_unconfirmed_gap, previous_trading_days


def detect_tpex_exdiv(conn):
    """上櫃逐檔比對：官方漲跌 ≠ 與前一交易日收盤的差 → 除權息日，反推約當現金。

    只和「上櫃前一個交易日」比：該股前一交易日沒有行情（停牌）就無從判斷，不標記。
    回傳反推出的事件數。
    """
    previous_day = previous_trading_days(conn)
    events = {}
    flags = []      # (is_exdiv, ticker, date)：只更新能判定的日子，判不了的保留既有旗標
    tickers = [r["ticker"] for r in conn.execute("SELECT ticker FROM securities WHERE market = 'TPEx'")]
    for ticker in tickers:
        rows = conn.execute(
            "SELECT q.date, q.close, c.change FROM daily_quotes q JOIN tpex_changes c"
            " ON c.ticker = q.ticker AND c.date = q.date WHERE q.ticker = ? ORDER BY q.date",
            (ticker,)).fetchall()
        for prev, row in zip(rows, rows[1:]):
            if previous_day.get(row["date"]) != prev["date"]:
                continue
            change = row["change"]
            if change is not None and abs((row["close"] - prev["close"]) - change) <= fetch_tpex.EXDIV_TOLERANCE:
                flags.append((0, ticker, row["date"]))
                continue
            flags.append((1, ticker, row["date"]))
            cash = prev["close"] - (row["close"] - change) if change is not None else None
            if cash and cash > 0:
                events.setdefault(ticker, []).append((row["date"], round(cash, 4)))
    conn.executemany("UPDATE daily_quotes SET is_exdiv = ? WHERE ticker = ? AND date = ?", flags)
    for ticker, ticker_events in events.items():
        fetch_tpex.save_implied_dividends(conn, ticker, ticker_events)
    conn.commit()
    return sum(len(v) for v in events.values())


def clear_twse_no_comparison(conn):
    """上市的 X 是「不比價」，含前一日無收盤價、新上市、恢復交易，不全是除權息。
    查無除權息事件、且上市前一交易日（確定，中間無漏抓）該股沒有行情者，不是除權息日，清掉旗標。
    回傳清掉的筆數。前一交易日有行情卻查無事件者（如減資）維持未知，由旗標揭露。"""
    holidays = confirmed_holidays(conn)
    trading = [r[0] for r in conn.execute(
        "SELECT date FROM market_fetches WHERE market = 'TWSE' AND rows > 0 ORDER BY date")]
    previous = {cur: prev for prev, cur in zip(trading, trading[1:])
                if not has_unconfirmed_gap(holidays, prev, cur)}
    candidates = conn.execute(
        "SELECT q.ticker, q.date FROM daily_quotes q JOIN securities s ON s.ticker = q.ticker"
        " WHERE s.market = 'TWSE' AND q.is_exdiv = 1 AND NOT EXISTS (SELECT 1 FROM dividends d"
        " WHERE d.ticker = q.ticker AND d.ex_date = q.date)").fetchall()
    cleared = [(r["ticker"], r["date"]) for r in candidates
               if r["date"] in previous and conn.execute(
                   "SELECT 1 FROM daily_quotes WHERE ticker = ? AND date = ?",
                   (r["ticker"], previous[r["date"]])).fetchone() is None]
    conn.executemany("UPDATE daily_quotes SET is_exdiv = 0 WHERE ticker = ? AND date = ?", cleared)
    conn.commit()
    return len(cleared)
