import json
import tempfile
import unittest
from pathlib import Path

from skill_health_history import advance, apply_feedback, history, issue_id, observations


class LifecycleTests(unittest.TestCase):
    def test_daily_states(self) -> None:
        code = issue_id("A9", "file")
        active = ({code: {"title": "file"}}, {"A9"})
        issues = {}
        for i, (data, status) in enumerate([
            (active, "new"), (active, "open"), (({}, set()), "unknown"),
            (({}, {"A9"}), "resolved"), (({}, {"A9"}), "closed"), (active, "reopened")
        ], 1):
            issues = advance(issues, data, f"2026-12-0{i}")
            self.assertEqual(issues[code]["state"], status)
            self.assertEqual(issues[code]["first"], "2026-12-01")

    def test_skips_and_stable_key(self) -> None:
        entry = {"status": "warn", "summary": "long", "detail": ["a（301）", "b（401）"]}
        review = {"status": "skip"}
        a, covered = observations({"A8": entry}, review)
        self.assertEqual(len(a), 2)
        self.assertEqual(covered, {"A8"})
        entry["detail"] = ["a（350）"]
        b, _ = observations({"A8": entry}, review)
        self.assertTrue(b.keys() < a.keys())
        entry["status"] = "crash"
        self.assertEqual(observations({"A8": entry}, review), ({}, set()))

    def test_b2_incremental_and_feedback(self) -> None:
        code = issue_id("B2", "topic")
        seen = ({code: {"title": "test"}}, set())
        issues = advance({}, seen, "2026-12-01")
        issues = advance(issues, observations({}, {"status": "ok", "items": []}), "2026-12-02")
        self.assertEqual(issues[code]["state"], "unknown")
        with tempfile.TemporaryDirectory() as temp:
            feedback = {code: {"last": "2026-12-01", "verdict": "resolved"}}
            (Path(temp) / "feedback.json").write_text(json.dumps(feedback))
            self.assertEqual(apply_feedback(issues, temp), [])
            self.assertEqual(issues[code]["state"], "resolved")
            issues = advance(issues, seen, "2026-12-03")
            apply_feedback(issues, temp)
            self.assertNotIn("verdict", issues[code])

    def test_history_ignores_bad_and_future(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for day in ("01", "03"):
                date = "2026-12-" + day
                data = {"version": 1, "date": date, "checks": {"A1": {"status": "ok"}}}
                (root / f"{date}.md").write_text(f"<!-- skill-health-json: {json.dumps(data)} -->")
            (root / "2026-12-02.md").write_text("bad")
            valid, errors = history(temp, "2026-12-03")
            self.assertEqual((len(valid), len(errors)), (1, 1))


class Claude22Tests(unittest.TestCase):
    def test_unicode_roundtrip(self) -> None:
        from skill_health_history import render_machine_json, read_snapshot
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "2026-12-01.md"
            raw = dict(version=2, checks={"A1": {"status": "ok"}}, date=path.stem,
                       issues={}, commit="a\u2028b\u0085c\u2029")
            path.write_text(render_machine_json(raw))
            self.assertEqual(read_snapshot(path), raw)

    def test_gap_cannot_infer_resolution(self) -> None:
        from skill_health_history import has_gap
        gap = has_gap([{"date": "2026-12-01"}], ["2026-12-02.md 損壞"])
        old = {"A9-old": {"state": "open"}}
        observed = ({"A9-next": {"title": "x"}}, {"A9"})
        result = advance(old, observed, "2026-12-03", gap=gap)
        self.assertEqual(result["A9-old"]["state"], "unknown")
        self.assertEqual(result["A9-next"]["state"], "uncertain")

    def test_canonical_feedback_date(self) -> None:
        from skill_health_history import canonical_date
        with self.assertRaises(ValueError):
            canonical_date("20261201")
