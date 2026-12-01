"""全市場日線與上櫃除權息結果表的回應解析：純函式，不打網路、不碰 DB。

由 fetch_market_daily 匯入並重新匯出（parse_twse／parse_tpex／parse_tpex_exright 對外名稱不變）。
"""

TPEX_EXRIGHT_FIELDS = ("除權息日期", "代號", "除權息前收盤價", "除權息參考價")
TWSE_NO_DATA = "沒有符合條件的資料"
TWSE_TABLE = "每日收盤行情"
TWSE_FIELDS = ("證券代號", "證券名稱", "成交股數", "開盤價", "最高價", "最低價", "收盤價", "漲跌(+/-)",
               "成交金額")
TPEX_FIELDS = ("代號", "名稱", "收盤", "漲跌", "開盤", "最高", "最低", "成交股數", "成交金額(元)")


def _to_float(raw):
    text = str(raw).replace(",", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def _pick(fields, required, source):
    names = [str(name).strip() for name in fields]
    missing = [name for name in required if name not in names]
    if missing:
        raise RuntimeError("%s 欄位缺少 %s，格式可能已變更" % (source, "、".join(missing)))
    return [names.index(name) for name in required]


def _quote(ticker, name, prices, amounts):
    """prices = (open, high, low, close)、amounts = (成交股數, 成交金額)；
    任一價格不是數字（當日無成交）回 None。"""
    volume, turnover = amounts
    if any(value is None for value in prices) or volume is None:
        return None
    open_, high, low, close = prices
    return {"ticker": ticker.strip(), "name": name.strip(), "open": open_, "high": high,
            "low": low, "close": close, "volume": int(volume), "turnover": turnover}


def parse_twse(payload, day):
    """MI_INDEX -> [quote dict，含 is_exdiv]。休市回 []。"""
    stat = str(payload.get("stat") or "")
    if TWSE_NO_DATA in stat:
        return []
    if stat != "OK":
        raise RuntimeError("MI_INDEX 回應異常：stat=%s" % (stat or "無"))
    if payload.get("date") != day.strftime("%Y%m%d"):
        raise RuntimeError("MI_INDEX 回傳日期 %s 與請求 %s 不符" % (payload.get("date"), day))
    table = next((t for t in payload.get("tables") or [] if TWSE_TABLE in str(t.get("title"))), None)
    if table is None or not table.get("data"):
        raise RuntimeError("MI_INDEX 缺少每日收盤行情表")
    index = _pick(table.get("fields") or [], TWSE_FIELDS, "MI_INDEX")
    quotes = []
    for row in table["data"]:
        values = [row[i] for i in index]
        quote = _quote(values[0], values[1], [_to_float(v) for v in values[3:7]],
                       (_to_float(values[2]), _to_float(values[8])))
        if quote:
            quote["is_exdiv"] = 1 if "X" in str(values[7]) else 0
            quotes.append(quote)
    return quotes


def parse_tpex(payload, day):
    """afterTrading/otc -> [quote dict，含 change]。休市回 stat ok 但空表。"""
    if str(payload.get("stat") or "").lower() != "ok" or "tables" not in payload:
        raise RuntimeError("上櫃日線回應異常：%s" % (payload.get("stat") or "無 stat"))
    if payload.get("date") != day.strftime("%Y%m%d"):
        raise RuntimeError("上櫃日線回傳日期 %s 與請求 %s 不符" % (payload.get("date"), day))
    tables = payload.get("tables") or []
    if not tables or not isinstance(tables[0].get("data"), list):
        raise RuntimeError("上櫃日線回應缺少資料表")
    if not tables[0]["data"]:
        return []
    index = _pick(tables[0].get("fields") or [], TPEX_FIELDS, "上櫃日線")
    quotes = []
    for row in tables[0]["data"]:
        values = [row[i] for i in index]
        prices = [_to_float(values[i]) for i in (4, 5, 6, 2)]
        quote = _quote(values[0], values[1], prices, (_to_float(values[7]), _to_float(values[8])))
        if quote:
            quote["change"] = _to_float(values[3])
            quotes.append(quote)
    return quotes


def _roc_to_iso(text):
    year, month, day = text.strip().split("/")
    return "%04d-%s-%s" % (int(year) + 1911, month, day)


def parse_tpex_exright(payload):
    """exDailyQ -> [(ticker, ex_date, ref_ratio)]；ref_ratio = 官方參考價 / 除權息前收盤價。"""
    if str(payload.get("stat") or "").lower() != "ok":
        raise RuntimeError("上櫃除權息結果表回應異常：%s" % (payload.get("stat") or "無 stat"))
    tables = payload.get("tables") or []
    if not tables or not isinstance(tables[0].get("data"), list):
        raise RuntimeError("上櫃除權息結果表缺少資料表")
    if not tables[0]["data"]:
        return []
    index = _pick(tables[0].get("fields") or [], TPEX_EXRIGHT_FIELDS, "上櫃除權息結果表")
    events = []
    for row in tables[0]["data"]:
        day, ticker, before, reference = (row[i] for i in index)
        before, reference = _to_float(before), _to_float(reference)
        if before and reference and before > 0:
            events.append((ticker.strip(), _roc_to_iso(day), round(reference / before, 8)))
    return events
