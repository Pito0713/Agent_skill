import unittest

from skill_health_history import advance, issue_id
from skill_health_regressions import record_cases, regression_suite


class RegressionTests(unittest.TestCase):
    def test_new_resolved_reopened(self) -> None:
        code = issue_id("A9", "missing")
        snapshot = dict(issues={}, checks={"A9": {"status": "warn"}})
        for day, present in enumerate((True, False, False, True), start=1):
            snapshot["date"] = f"2026-12-0{day}"
            snapshot["checks"]["A9"]["status"] = "warn" if present else "ok"
            seen = {code: {"title": "missing", "key": "missing"}} if present else {}
            snapshot["issues"] = advance(snapshot["issues"], (seen, {"A9"}), snapshot["date"])
            record_cases(snapshot)
            result = unittest.TestResult()
            regression_suite(snapshot).run(result)
            self.assertEqual(result.testsRun, 1)
            self.assertEqual(len(result.failures), int(present))
            self.assertEqual(result.skipped, [])

    def test_model_cannot_supply_code_or_pass(self) -> None:
        code = issue_id("B2", "note")
        item = dict(state="new", last="2026-12-18", title="run arbitrary command", key="note")
        snapshot = dict(date=item["last"], issues={code: item}, checks={})
        self.assertNotIn(item["title"], record_cases(snapshot))
        self.assertEqual(snapshot["regressions"][code]["result"], "manual")
        snapshot["regressions"][code]["result"] = "pass"
        result = unittest.TestResult()
        regression_suite(snapshot).run(result)
        self.assertEqual(len(result.skipped), 1)


class Claude25Tests(unittest.TestCase):
    def run_report(self, snapshot: dict) -> int:
        from skill_health_regressions import exit_status
        result = unittest.TestResult()
        regression_suite(snapshot).run(result)
        return exit_status(snapshot, result)

    def test_false_positive_expires_on_new_observation(self) -> None:
        code = issue_id("A5", "file")
        snapshot = dict(date="2026-12-18", checks={"A5": {"status": "warn"}},
                        issues={code: dict(state="open", first="2026-12-17", last="2026-12-18", verdict="false_positive")})
        self.assertEqual(self.run_report(snapshot), 0)
        snapshot["date"] = "2026-12-19"
        snapshot["issues"] = advance(snapshot["issues"], ({code: {"title": "file"}}, {"A5"}),
                                     snapshot["date"])
        self.assertEqual(self.run_report(snapshot), 1)

    def test_closed_model_observation(self) -> None:
        code = issue_id("B1", "topic")
        snapshot = dict(date="2026-12-18", checks={"A1": {"status": "ok"}}, review="ok",
                        issues={code: dict(state="closed", last="2026-12-17")})
        self.assertEqual(self.run_report(snapshot), 0)
        snapshot["review"] = "skip"
        self.assertEqual(self.run_report(snapshot), 2)

    def test_empty_and_new_check(self) -> None:
        snapshot = dict(date="2026-12-18", checks={"A13": {"status": "ok"}}, issues={})
        self.assertEqual(self.run_report(snapshot), 0)
        snapshot["checks"]["A13"]["status"] = "crash"
        self.assertEqual(self.run_report(snapshot), 2)
        snapshot["checks"]["A13"]["status"] = "warn"
        self.assertEqual(self.run_report(snapshot), 2)
        snapshot["issues"][issue_id("A13", "test")] = dict(state="open", last="2026-12-18")
        self.assertEqual(self.run_report(snapshot), 1)
