"""輔助表 schema：全市場 DB 專用表、使用者持股、個股基本面、顯示狀態與每日評分快照、索引。

由 db.py 接在 CORE_SCHEMA 之後組合成完整 SCHEMA。
"""

AUX_SCHEMA = """
-- 以下三張表只在全市場 DB（MARKET_DB_PATH）有資料，由 fetch_market_daily 寫入
CREATE TABLE IF NOT EXISTS market_fetches (
    date    TEXT NOT NULL,
    market  TEXT NOT NULL,               -- TWSE / TPEx
    rows    INTEGER NOT NULL,            -- 0 = 休市日（只記已確定的過去日期）
    PRIMARY KEY (date, market)
);

CREATE TABLE IF NOT EXISTS tpex_changes (
    ticker  TEXT NOT NULL,
    date    TEXT NOT NULL,
    change  REAL,                        -- 官方「漲跌」（對除權息參考價計算）；非數字為 NULL
    PRIMARY KEY (ticker, date)
);

CREATE TABLE IF NOT EXISTS securities (
    ticker        TEXT PRIMARY KEY,
    name          TEXT,
    market        TEXT NOT NULL,         -- TWSE / TPEx
    industry_code TEXT                   -- 上市 t187ap03_L、上櫃 t187ap03_O，兩市場共用同一套代碼
);

-- 使用者實際持股：與 predictions 分開，不進對帳、校準與回測統計
CREATE TABLE IF NOT EXISTS positions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    ticker       TEXT NOT NULL,
    buy_date     TEXT NOT NULL,          -- 使用者輸入的成交日
    buy_price    REAL NOT NULL,          -- 使用者輸入的成交價（原始價）
    shares       INTEGER NOT NULL,       -- 股數（1 張 = 1000 股）
    basis_date   TEXT NOT NULL,          -- 停損取自哪一根日線（buy_date 當天或之前最近一根）
    basis_close  REAL NOT NULL,          -- 該根原始收盤，與 basis_date 一起用來換算之後的還原基準
    stop_loss    REAL,                   -- 買進時固定的規則停損（原始價）；硬規則封鎖時 NULL
    score        INTEGER NOT NULL,       -- 買進時評分，只供對照
    signal       TEXT NOT NULL,
    note         TEXT,
    status       TEXT NOT NULL DEFAULT 'open',  -- open / closed
    sell_date    TEXT,
    sell_price   REAL
);

-- 個股詳情（基本面）：只顯示、不參與評分。金額單位皆為千元（MOPS 原始單位）
CREATE TABLE IF NOT EXISTS monthly_revenue (
    ticker                TEXT NOT NULL,
    month                 TEXT NOT NULL, -- yyyy-mm（營收所屬月份）
    revenue               INTEGER NOT NULL,
    prev_month_revenue    INTEGER,
    last_year_revenue     INTEGER,       -- 去年同月
    cum_revenue           INTEGER,       -- 當年累計至本月
    cum_last_year_revenue INTEGER,
    note                  TEXT,          -- 公司自填的增減原因，原文照存
    source                TEXT NOT NULL, -- OPENAPI / MOPS_HTML
    PRIMARY KEY (ticker, month)
);

CREATE TABLE IF NOT EXISTS revenue_fetches (
    month   TEXT NOT NULL,
    market  TEXT NOT NULL,               -- TWSE / TPEx
    rows    INTEGER NOT NULL,            -- 只記有資料的月份；未公布不記，下次再試
    PRIMARY KEY (month, market)
);

-- 財報為「年初至該季」累計數（台灣財報慣例），不是單季
CREATE TABLE IF NOT EXISTS quarterly_financials (
    ticker           TEXT NOT NULL,
    year             INTEGER NOT NULL,   -- 西元年
    quarter          INTEGER NOT NULL,
    eps              REAL,               -- 基本每股盈餘（元），累計
    revenue          INTEGER,
    operating_income INTEGER,            -- 金融業無此欄，為 NULL
    non_operating    INTEGER,
    net_income       INTEGER,            -- 稅後淨利
    published        TEXT,               -- 交易所出表日期
    source           TEXT NOT NULL,      -- t187ap14_L / t187ap14_O
    PRIMARY KEY (ticker, year, quarter)
);

CREATE TABLE IF NOT EXISTS investor_conferences (
    ticker      TEXT NOT NULL,
    date        TEXT NOT NULL,           -- 召開日（多日活動取首日）
    end_date    TEXT,                    -- 多日活動的末日
    time        TEXT NOT NULL DEFAULT '',
    location    TEXT,
    summary     TEXT,                    -- 擇要訊息原文；前瞻指引只能從這裡和簡報引用
    slides_zh   TEXT,                    -- 簡報 PDF 網址
    slides_en   TEXT,
    website     TEXT,
    fetched_at  TEXT NOT NULL,
    PRIMARY KEY (ticker, date, time)
);

-- 使用者要求查看過的個股：儀表板「個股詳情」區塊的清單，由 detail.py --fetch 寫入
CREATE TABLE IF NOT EXISTS detail_views (
    ticker        TEXT PRIMARY KEY,
    refreshed_at  TEXT NOT NULL,         -- 最近一次 --fetch 完成時間（本機時間 yyyy-mm-dd HH:MM）
    failed_steps  TEXT NOT NULL DEFAULT '[]'  -- JSON：該次更新失敗的資料來源
);

-- 使用者不想看的個股：從觀察清單（每日評分）、儀表板評分排行與個股詳情區塊排除。
-- 只影響顯示與抓取，不刪任何歷史資料；predictions 照常對帳、positions 照常顯示
CREATE TABLE IF NOT EXISTS hidden_tickers (
    ticker     TEXT PRIMARY KEY,
    hidden_at  TEXT NOT NULL,            -- 本機時間 yyyy-mm-dd HH:MM
    reason     TEXT NOT NULL,            -- manual | auto_bearish（連續 5 個交易日低於偏空門檻）
    note       TEXT
);

-- 每日評分快照：由 daily_score.py run 寫入。live 值以當天算出為準，不被 backfill 覆蓋
CREATE TABLE IF NOT EXISTS daily_scores (
    ticker      TEXT NOT NULL,
    date        TEXT NOT NULL,           -- ISO yyyy-mm-dd（評分基準日，即最後一根日線日期）
    score       INTEGER NOT NULL,        -- final_score（套用硬規則後）
    s_trend     INTEGER NOT NULL,
    s_bias      INTEGER NOT NULL,
    s_support   INTEGER NOT NULL,
    s_volume    INTEGER NOT NULL,
    s_macd      INTEGER NOT NULL,
    s_rsi       INTEGER NOT NULL,
    signal      TEXT NOT NULL,
    hard_rules  TEXT NOT NULL DEFAULT '[]',  -- JSON array
    source      TEXT NOT NULL,           -- live | backfill
    computed_at TEXT NOT NULL,           -- 本機 ISO 時間（yyyy-mm-dd HH:MM:SS）
    PRIMARY KEY (ticker, date)
);

CREATE INDEX IF NOT EXISTS idx_pred_status ON predictions(status, ticker);
"""
