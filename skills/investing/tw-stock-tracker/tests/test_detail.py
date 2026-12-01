"""個股詳情的離線測試：詳情計算、更新紀錄、儀表板詳情頁。不打網路、不碰正式 DB。

月營收／財報／法說會／新聞的解析與回補測試在 test_detail_parse.py。
"""

import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "scripts"))

import dashboard  # noqa: E402
import dashboard_detail  # noqa: E402
import db  # noqa: E402
import detail  # noqa: E402
import fetch_events  # noqa: E402

EVIL = "<script>alert(1)</script>"


def seed_detail(conn):
    days = ["2026-09-%02d" % d for d in range(1, 31)] + ["2026-10-%02d" % d for d in range(1, 31)]
    conn.executemany("INSERT INTO daily_quotes (ticker, date, open, high, low, close, volume, is_exdiv, adj_close)"
                     " VALUES ('2330', ?, ?, ?, ?, ?, 1000, 0, ?)",
                     [(d, 100 + i, 101 + i, 99 + i, 100 + i, 100 + i) for i, d in enumerate(days)])
    conn.executemany("INSERT INTO monthly_revenue VALUES ('2330', ?, ?, ?, ?, ?, ?, ?, 'OPENAPI')",
                     [("2026-08", 900, 800, 1000, 5000, 4000, None), ("2026-09", 1100, 900, 1000, 6100, 5000, EVIL)])
    conn.executemany("INSERT INTO quarterly_financials VALUES ('2330', ?, ?, ?, 1000, 400, 0, 300, '2026-10-14', 'x')",
                     [(2026, 1, 20.0), (2026, 2, 49.33), (2025, 2, 30.0)])
    conn.execute("INSERT INTO investor_conferences VALUES ('2330', '2026-10-01', NULL, '14:00', 'x', ?, ?, NULL,"
                 " 'javascript:alert(1)', '2026-10-14')", (EVIL, "https://mopsov.twse.com.tw/nas/STR/a.pdf"))
    conn.commit()
    return days


class DetailBuildTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "tracker.db")
        self.conn = db.connect(self.path)
        self.days = seed_detail(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _build(self, **kwargs):
        return detail.build(self.conn, "2330", today=date(2026, 10, 14), **kwargs)

    def test_revenue_growth_and_single_quarter_eps(self):
        result = self._build(include_news=False)
        self.assertEqual(result["revenue"]["latest"]["yoy_pct"], 10.0)
        self.assertEqual(result["revenue"]["latest"]["mom_pct"], 22.22)
        self.assertEqual(result["revenue"]["latest"]["cum_yoy_pct"], 22.0)
        self.assertEqual([h["month"] for h in result["revenue"]["history"]], ["2026-08", "2026-09"])
        financials = result["financials"]
        self.assertEqual((financials["period"], financials["eps_quarter_approx"]), ("2026Q2", 29.33))
        self.assertEqual(financials["eps_cumulative_last_year"], 30.0)
        self.assertEqual((financials["operating_margin_pct"], financials["net_margin_pct"]), (40.0, 30.0))

    def test_price_returns_and_flows_without_coverage(self):
        result = self._build(include_news=False)
        self.assertEqual(result["price"]["returns_pct"]["1d"], round((159 / 158 - 1) * 100, 2))
        self.assertEqual(result["flows_lots"], {"5d": None, "20d": None})
        self.assertNotIn("valuation", result["score"])

    def test_flows_sum_in_lots_when_both_markets_covered(self):
        for day in self.days[-5:]:
            self.conn.executemany("INSERT INTO flow_fetches VALUES (?, ?, 100)", [(day, "TWSE"), (day, "TPEx")])
            self.conn.execute("INSERT INTO institutional_flows VALUES ('2330', ?, 2000, -1000, 0, 1000)", (day,))
        self.assertEqual(self._build(include_news=False)["flows_lots"]["5d"],
                         {"foreign": 10.0, "trust": -5.0, "dealer": 0.0, "total": 5.0})

    def test_unknown_exdiv_hides_returns_spanning_it(self):
        self.conn.execute("UPDATE daily_quotes SET is_exdiv = 1 WHERE date = ?", (self.days[-3],))
        result = self._build(include_news=False)
        returns = result["price"]["returns_pct"]
        self.assertIsNotNone(returns["1d"])
        self.assertIsNone(returns["5d"])
        self.assertEqual(result["price"]["unknown_exdiv_dates"], [self.days[-3]])
        self.assertTrue(any(m.startswith("price") for m in result["missing"]))

    def test_valuation_shown_even_when_score_fails(self):
        self.conn.execute("DELETE FROM daily_quotes WHERE date < ?", (self.days[-10],))
        self.conn.execute("INSERT INTO valuations VALUES ('2330', ?, 20.0, 5.0, 2.0, NULL, 'BWIBBU_d')",
                          (self.days[-1],))
        result = self._build(include_news=False)
        self.assertIsNone(result["score"])
        self.assertEqual(result["valuation"]["pe"], 20.0)
        self.conn.execute("DELETE FROM daily_quotes")
        self.conn.execute("UPDATE valuations SET date = '2026-10-13'")
        self.assertEqual(self._build(include_news=False)["valuation"]["pe"], 20.0)

    def test_growth_not_given_on_negative_base(self):
        self.conn.execute("UPDATE monthly_revenue SET last_year_revenue = -500 WHERE month = '2026-09'")
        self.assertIsNone(self._build(include_news=False)["revenue"]["latest"]["yoy_pct"])

    def test_no_name_skips_news_query(self):
        with mock.patch.object(fetch_events, "fetch_news") as fetcher:
            result = detail.build(self.conn, "0050", today=date(2026, 10, 14))
        fetcher.assert_not_called()
        self.assertTrue(any(m.startswith("news") for m in result["missing"]))

    def test_refresh_records_time_and_failed_steps(self):
        self.assertIsNone(self._build(include_news=False)["refreshed"])
        with mock.patch.object(detail.fetch_twse, "sync_ticker"), \
                mock.patch.object(detail.fetch_valuation, "sync_latest", side_effect=RuntimeError("down")), \
                mock.patch.object(detail.fetch_flows, "backfill"), \
                mock.patch.object(detail.fetch_fundamentals, "sync_latest"), \
                mock.patch.object(detail.fetch_fundamentals, "backfill"), \
                mock.patch.object(detail.fetch_events, "sync_conferences"), mock.patch("sys.stderr"):
            detail.refresh(self.conn, "2330")
        refreshed = self._build(include_news=False)["refreshed"]
        self.assertEqual(refreshed["failed_steps"], ["估值"])
        self.assertEqual(refreshed["at"][:10], date.today().isoformat())

    def test_dashboard_lists_viewed_stocks_with_update_time(self):
        import dashboard_data
        import dashboard_views
        self.conn.execute("INSERT INTO detail_views VALUES ('2330', '2026-10-01 09:00', ?)", ('["%s"]' % EVIL,))
        self.conn.commit()
        [item] = dashboard_data.detail_views(self.conn)
        self.assertEqual((item["revenue_month"], item["financial_period"]), ("2026-09", "2026Q2"))
        html = dashboard_views.render_detail_views([item])
        self.assertIn('href="/stock/2330"', html)
        self.assertIn("2026-10-01 09:00", html)
        self.assertNotIn(EVIL, html)
        page = dashboard_detail.render_detail(self._build(include_news=False))
        self.assertIn("資料更新於 2026-10-01 09:00", page)

    def test_news_failure_is_reported_not_raised(self):
        self.conn.execute("INSERT INTO stock_names VALUES ('2330', '台積電', 'TWSE', '2026-10-14')")
        with mock.patch.object(fetch_events, "fetch_news", side_effect=RuntimeError("blocked")):
            result = self._build()
        self.assertIsNone(result["news"])
        self.assertIn("news：blocked", result["missing"])

    def test_etf_without_fundamentals_lists_missing(self):
        result = detail.build(self.conn, "0050", include_news=False, today=date(2026, 10, 14))
        self.assertIsNone(result["revenue"])
        self.assertTrue(any(m.startswith("financials") for m in result["missing"]))

    def test_detail_page_escapes_and_rejects_non_http_links(self):
        page = dashboard_detail.render_detail(self._build(include_news=False))
        self.assertNotIn(EVIL, page)
        self.assertNotIn("javascript:", page)
        self.assertIn("https://mopsov.twse.com.tw/nas/STR/a.pdf", page)

    def test_dashboard_serves_detail_route_and_rejects_bad_ticker(self):
        server = dashboard.ThreadingHTTPServer((dashboard.HOST, 0), dashboard.make_handler({}))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = "http://127.0.0.1:%d" % server.server_address[1]
        try:
            with mock.patch.dict(os.environ, {"STOCK_TRACKER_DB": self.path}), mock.patch("sys.stderr"):
                with self.assertRaises(urllib.error.HTTPError) as caught:   # 沒跑過 --fetch 的沒有詳情頁
                    urllib.request.urlopen(base + "/stock/2330")
                self.assertEqual(caught.exception.code, 404)
                self.conn.execute("INSERT INTO detail_views VALUES ('2330', '2026-10-14 09:00', '[]')")
                self.conn.commit()
                with urllib.request.urlopen(base + "/stock/2330") as response:
                    self.assertIn("月營收", response.read().decode("utf-8"))
                for bad in ("/stock/../etc", "/stock/%3Cx%3E", "/stock/"):
                    with self.assertRaises(urllib.error.HTTPError) as caught:
                        urllib.request.urlopen(base + bad)
                    self.assertEqual(caught.exception.code, 404)
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
