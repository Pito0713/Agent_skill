"""SQLite 儲存層：日線快取、除權息事件、預測記錄、校準門檻、估值、法人買賣超與基本面（月營收、財報、法說會）。

資料庫放家目錄（~/.stock-tracker/tracker.db），不進制度 repo：
predictions 是個人交易判斷資料且持續增長，不該污染三 harness 共用的正本。
"""

import os
import sqlite3

from db_schema_aux import AUX_SCHEMA
from db_schema_core import ADDED_COLUMNS, CORE_SCHEMA

DEFAULT_DB_PATH = os.path.expanduser("~/.stock-tracker/tracker.db")
# 全市場篩選與回測用的獨立 DB：全市場日線表的上櫃成交量與逐檔表差約 1–2%，
# 混進 tracker.db 會讓同一檔的單檔分析分數隨資料源改變
MARKET_DB_PATH = os.path.expanduser("~/.stock-tracker/market.db")

SCHEMA = CORE_SCHEMA + AUX_SCHEMA


def _migrate(conn):
    """冪等補上舊 DB 缺少的欄位，不動既有資料。"""
    for table, columns in ADDED_COLUMNS.items():
        existing = {row["name"] for row in conn.execute("PRAGMA table_info(%s)" % table)}
        for column, column_type in columns:
            if column not in existing:
                conn.execute("ALTER TABLE %s ADD COLUMN %s %s" % (table, column, column_type))
    conn.commit()


def connect(db_path=None):
    """開啟連線並確保 schema 存在。"""
    path = db_path or os.environ.get("STOCK_TRACKER_DB") or DEFAULT_DB_PATH
    os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    _migrate(conn)
    return conn


def connect_market(db_path=None):
    """全市場 DB；可用 STOCK_TRACKER_MARKET_DB 覆寫。schema 與 tracker.db 相同，評分程式可原樣共用。"""
    return connect(db_path or os.environ.get("STOCK_TRACKER_MARKET_DB") or MARKET_DB_PATH)
