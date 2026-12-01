"""個股詳情抓取端的離線測試：月營收／財報／法說會／新聞解析與月營收回補。不打網路、不碰正式 DB。

詳情計算與儀表板詳情頁的測試在 test_detail.py。
"""

import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timezone
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import db  # noqa: E402
import fetch_events  # noqa: E402
import fetch_fundamentals  # noqa: E402

REVENUE_API = [{"資料年月": "11509", "公司代號": "2330", "營業收入-當月營收": "511857399",
                "營業收入-上月營收": "514805337", "營業收入-去年當月營收": "330980920",
                "累計營業收入-當月累計營收": "3898726974", "累計營業收入-去年累計營收": "2762963851",
                "備註": "因先進製程產品需求增加所致。"},
               {"資料年月": "11509", "公司代號": "9999", "營業收入-當月營收": "", "備註": "-"}]
HTML_ROW = ("<tr align=right><td align=center>%s</td><td align=left>名稱</td><td nowrap> 1,100</td>"
            "<td nowrap> 1,000</td><td nowrap> 1,000</td><td nowrap> 10.00</td><Td nowrap> 10.00</td>"
            "<td nowrap> 5,000</td><td nowrap> 4,000</td><td nowrap> 25.00</td><td align=center>-</td></tr>")
HTML_TOTAL = "<tr align=right><td colspan=2>合計</td><td>9</td></tr>"
HTML_TITLE = "<b>上市公司115年9月份(累計與當月)營業收入統計表</b>"
CONFERENCE_ROW = (
    "<tr class='even' data-type='body' ><td style='text-align:left !important;'>2330</td><td>台積電</td>"
    "<td align='center'>115/03/03 至 115/03/06</td><td align='center'>00:30</td><td>Palace Hotel</td>"
    "<td>公布 2026 年第 1 季業績展望 &amp; 說明</td>"
    "<td><a href='#' onclick='document.fm_fileDownload.fileName.value=\"233020260115M001.pdf\";'>x</a></td>"
    "<td>&nbsp;</td><td><a href='https://investor.tsmc.com/q4' target='_blink'>x</a></td><td></td>"
    "<td>無。</td><td><input type='button'></td></tr>")
RSS = """<?xml version="1.0" encoding="UTF-8"?><rss><channel>
<item><title>新的</title><link>https://news.example/1</link><pubDate>Tue, 13 Oct 2026 08:00:00 GMT</pubDate>
<source url="x">來源甲</source></item>
<item><title>舊的</title><link>https://news.example/2</link><pubDate>Tue, 01 Jul 2026 08:00:00 GMT</pubDate></item>
<item><title>較早</title><link>https://news.example/3</link><pubDate>Mon, 12 Oct 2026 08:00:00 GMT</pubDate></item>
<item><title>超過兩週</title><link>https://news.example/4</link><pubDate>Thu, 24 Sep 2026 08:00:00 GMT</pubDate></item>
</channel></rss>"""


class FundamentalsParseTest(unittest.TestCase):
    def test_revenue_api_rows_and_blank_revenue_skipped(self):
        rows = fetch_fundamentals.parse_revenue_api(REVENUE_API)
        self.assertEqual(rows, [("2330", "2026-09", 511857399, 514805337, 330980920, 3898726974, 2762963851,
                                 "因先進製程產品需求增加所致。")])

    def test_revenue_api_format_change_raises(self):
        with self.assertRaises(RuntimeError):
            fetch_fundamentals.parse_revenue_api([{"code": "2330"}])

    def test_revenue_html_handles_uppercase_td_and_skips_totals(self):
        rows = fetch_fundamentals.parse_revenue_html(HTML_TITLE + HTML_ROW % "2330" + HTML_TOTAL, "2026-08")
        self.assertEqual(rows, [("2330", "2026-08", 1100, 1000, 1000, 5000, 4000, None)])

    def test_revenue_html_cell_count_change_raises(self):
        with self.assertRaises(RuntimeError):
            fetch_fundamentals.parse_revenue_html(
                HTML_TITLE + (HTML_ROW % "2330").replace("<Td nowrap> 10.00</td>", ""), "2026-08")

    def test_revenue_maintenance_page_raises_instead_of_empty_month(self):
        with self.assertRaises(RuntimeError):
            fetch_fundamentals.parse_revenue_html("<html>系統維護中</html>", "2026-08")

    def test_eps_both_markets_and_missing_operating_income(self):
        twse = [{"年度": "115", "季別": "2", "公司代號": "2881", "基本每股盈餘(元)": "6.67", "營業收入": "172468262.00",
                 "營業利益": "--", "營業外收入及支出": "--", "稅後淨利": "97780594.00", "出表日期": "1151014"}]
        tpex = [{"Year": "115", "季別": "2", "SecuritiesCompanyCode": "5425", "基本每股盈餘": "1.52",
                 "營業收入": "9470509.00", "營業利益": "851083.00", "營業外收入及支出": "28438.00",
                 "稅後淨利": "668256.00", "Date": "1151014"}]
        self.assertEqual(fetch_fundamentals.parse_eps_api(twse, "TWSE"),
                         [("2881", 2026, 2, 6.67, 172468262, None, None, 97780594, "2026-10-14")])
        self.assertEqual(fetch_fundamentals.parse_eps_api(tpex, "TPEx")[0][:4], ("5425", 2026, 2, 1.52))

    def test_recent_months_excludes_current_month_and_wraps_year(self):
        self.assertEqual(fetch_fundamentals.recent_months(3, date(2026, 2, 5)), ["2025-11", "2025-12", "2026-01"])


class RevenueBackfillTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.conn = db.connect(os.path.join(self.tmp.name, "t.db"))

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _backfill(self, months, today, page):
        with mock.patch.object(fetch_fundamentals, "get_text", return_value=page) as getter, \
                mock.patch.object(fetch_fundamentals.time, "sleep"):
            fetch_fundamentals.backfill(self.conn, months, today)
        return getter.call_count

    def test_month_marked_done_only_after_deadline(self):
        page = HTML_TITLE + HTML_ROW % "2330"
        # 兩個市場 × 國內／國外兩頁
        self.assertEqual(self._backfill(["2026-09"], date(2026, 10, 14), page), 4)
        self.assertEqual(self._backfill(["2026-09"], date(2026, 10, 14), page), 4)  # 未過期限，重抓
        self._backfill(["2026-09"], date(2026, 10, 15), page)
        self.assertEqual(self._backfill(["2026-09"], date(2026, 10, 20), page), 0)

    def test_foreign_company_page_is_fetched(self):
        pages = {0: HTML_TITLE + HTML_ROW % "2330", 1: HTML_TITLE + HTML_ROW % "4958"}
        with mock.patch.object(fetch_fundamentals, "get_text",
                               side_effect=lambda url, encoding: pages[int(url[-6])]), \
                mock.patch.object(fetch_fundamentals.time, "sleep"):
            fetch_fundamentals.backfill(self.conn, ["2026-08"], date(2026, 10, 1))
        tickers = {r[0] for r in self.conn.execute("SELECT ticker FROM monthly_revenue")}
        self.assertEqual(tickers, {"2330", "4958"})

    def test_month_with_missing_foreign_page_is_not_marked_done(self):
        pages = {0: HTML_TITLE + HTML_ROW % "2330", 1: None}
        with mock.patch.object(fetch_fundamentals, "get_text",
                               side_effect=lambda url, encoding: pages[int(url[-6])]), \
                mock.patch.object(fetch_fundamentals.time, "sleep"):
            fetch_fundamentals.backfill(self.conn, ["2026-08"], date(2026, 10, 1))
        self.assertIsNone(self.conn.execute("SELECT 1 FROM revenue_fetches").fetchone())

    def test_html_refetch_updates_corrected_html_row(self):
        self._backfill(["2026-09"], date(2026, 10, 1), HTML_TITLE + HTML_ROW % "2330")
        corrected = HTML_TITLE + (HTML_ROW % "2330").replace(" 1,100</td>", " 1,500</td>", 1)
        self._backfill(["2026-09"], date(2026, 10, 2), corrected)
        self.assertEqual(self.conn.execute("SELECT revenue FROM monthly_revenue").fetchone()[0], 1500)

    def test_unpublished_month_404_is_not_recorded(self):
        self._backfill(["2026-09"], date(2026, 11, 1), None)
        self.assertIsNone(self.conn.execute("SELECT 1 FROM revenue_fetches").fetchone())

    def test_html_does_not_overwrite_openapi_row(self):
        fetch_fundamentals.save_revenue(self.conn, [("2330", "2026-08", 7, None, None, None, None, None)], "OPENAPI")
        self._backfill(["2026-08"], date(2026, 10, 1), HTML_TITLE + HTML_ROW % "2330")
        row = self.conn.execute("SELECT revenue, source FROM monthly_revenue WHERE ticker = '2330'").fetchone()
        self.assertEqual(tuple(row), (7, "OPENAPI"))


class EventsParseTest(unittest.TestCase):
    def test_conference_row(self):
        [conference] = fetch_events.parse_conferences("<table id='myTable'>%s</table>" % CONFERENCE_ROW, "2330")
        self.assertEqual((conference["date"], conference["end_date"], conference["time"]),
                         ("2026-03-03", "2026-03-06", "00:30"))
        self.assertEqual(conference["summary"], "公布 2026 年第 1 季業績展望 & 說明")
        self.assertEqual(conference["slides_zh"], "https://mopsov.twse.com.tw/nas/STR/233020260115M001.pdf")
        self.assertIsNone(conference["slides_en"])
        self.assertEqual(conference["website"], "https://investor.tsmc.com/q4")

    def test_conference_no_data_and_format_change(self):
        self.assertEqual(fetch_events.parse_conferences("<p>查無資料</p>", "2330"), [])
        with self.assertRaises(RuntimeError):
            fetch_events.parse_conferences("<html>系統維護中</html>", "2330")
        broken = CONFERENCE_ROW.replace("<td>無。</td>", "")
        with self.assertRaises(RuntimeError):
            fetch_events.parse_conferences("<table id='myTable'>%s</table>" % broken, "2330")

    def test_news_filters_old_and_sorts_newest_first(self):
        now = datetime(2026, 10, 14, tzinfo=timezone.utc)
        items = fetch_events.parse_news(RSS, now=now)
        self.assertEqual([i["title"] for i in items], ["新的", "較早"])
        self.assertEqual((items[0]["source"], items[0]["published"]), ("來源甲", "2026-10-13 16:00"))

    def test_bad_rss_raises(self):
        with self.assertRaises(RuntimeError):
            fetch_events.parse_news("<rss><channel>")

    def test_rss_with_entity_declarations_is_rejected(self):
        bomb = '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaa">]><rss><channel></channel></rss>'
        with self.assertRaises(RuntimeError):
            fetch_events.parse_news(bomb)


if __name__ == "__main__":
    unittest.main()
