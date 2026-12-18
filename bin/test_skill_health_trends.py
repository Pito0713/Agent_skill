import json
import unittest

from skill_health_trends import trends, unpack_review, trend_section
from test_skill_health_v2 import VALID


def report(day: int) -> dict:
    return dict(version=2, date=f"2026-12-{day:02}", issues={},
                checks={"A6": {"status": "ok", "summary": f"固定開場成本 {day} / 30 bytes"}})


class TrendTests(unittest.TestCase):
    def test_mixed_window(self) -> None:
        reports = [report(i) for i in range(1, 29)]
        reports[3]["version"] = 1
        reports[0]["usage"] = {"input_tokens": 10000}
        reports[4]["usage"] = {"input_tokens": 4, "output_tokens": True}
        metrics = trends(reports[:-1], reports[-1])
        self.assertEqual((metrics["days"], metrics["tracked_days"]), (26, 25))
        self.assertEqual(metrics["startup_delta"], 25)
        self.assertEqual(metrics["tokens"], {"input_tokens": {"total": 4, "samples": 1}})
        self.assertIn("無裁決資料", trend_section(metrics))

    def test_distinct_daily_labels(self) -> None:
        reports = [report(i) for i in range(1, 4)]
        for i, state in enumerate(["new", "unknown", "reopened"]):
            last = reports[0 if i < 2 else 2]["date"]
            reports[i]["issues"]["demo"] = dict(
                last=last, state=state, verdict="false_positive" if i < 2 else "confirmed")
        metrics = trends(reports[:-1], reports[-1])
        self.assertEqual(metrics["repeated"], 1)
        self.assertEqual(metrics["reopened"], 1)
        self.assertIn("1/2（50.0%）", trend_section(metrics))

    def test_usage_envelope(self) -> None:
        raw = dict(is_error=False, result=VALID, usage={"input_tokens": 0, "output_tokens": -1})
        self.assertEqual(unpack_review(json.dumps(raw)), (VALID, {"input_tokens": 0}))
        self.assertEqual(unpack_review(VALID), (VALID, {}))
        raw["is_error"] = True
        with self.assertRaises(ValueError):
            unpack_review(json.dumps(raw))


class Claude24Tests(unittest.TestCase):
    def test_v1_cannot_supply_labels(self) -> None:
        import tempfile
        from pathlib import Path
        from skill_health_history import read_snapshot, render_machine_json

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "2026-12-01.md"
            old = dict(report(1), version=1, usage={"input_tokens": 99}, issues=[1])
            path.write_text(render_machine_json(old))
            result = trends([read_snapshot(path)], report(2))
            self.assertEqual((result["distinct"], result["adjudicated"], result["tokens"]), (0, 0, {}))

    def test_coverage_and_missing_current(self) -> None:
        today = report(3)
        today["checks"]["A6"]["status"] = "crash"
        metrics = trends([report(1), report(2)], today, 14)
        self.assertIsNone(metrics["startup_delta"])
        self.assertIn("略過 14 份", trend_section(metrics))
