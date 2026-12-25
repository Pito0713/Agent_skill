"""Regression tests for the staged skill health checks."""
import tempfile
import unittest
from pathlib import Path

from skill_health_checks import find_missing_references
from skill_health_report import load_review
from skill_health_validation import validate_review

VALID = """## B1
- 發現：測試
  識別：demo-test
  證據：skills/llms.txt:12
  信心：低
## B2
無發現
B 層審查完成（B1：1 條、B2：0 條）"""


class ValidationTests(unittest.TestCase):
    def test_contract(self) -> None:
        self.assertEqual(validate_review(VALID)[0]["confidence"], "低")
        for part in ("## B1", "信心：低", "證據：skills/llms.txt:12", "## B2"):
            with self.subTest(part=part), self.assertRaises(ValueError):
                validate_review(VALID.replace(part, ""))
        for broken in ("信心：低估", "信心：低\n信心：高", "信心：高\n## B1"):
            with self.assertRaises(ValueError):
                validate_review(VALID.replace("信心：低", broken))

    def test_usage_is_not_written_by_the_model(self) -> None:
        # 2026-12-15 的報告寫「四欄全為 0 的有 13 個」，後面列了 14 個名字
        relayed = VALID.replace("B 層審查完成", "## B3\n- 四欄全為 0 的有 13 個\nB 層審查完成")
        for text in (relayed, relayed.replace("0 條）", "0 條、B3：1 條觀測）")):
            with self.assertRaises(ValueError):
                validate_review(text)

    def test_report_marks_invalid_as_crash(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "B.status").write_text("ok")
            (root / "B.out").write_text(VALID.replace("信心：低", ""))
            self.assertEqual(load_review(temp)["status"], "crash")

    def test_script_references(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "skills").mkdir()
            (root / "skills/SKILL.md").write_text("/bin/bash ~/Agent_skill/bin/missing.sh")
            self.assertEqual(find_missing_references(temp)[1], [("skills/SKILL.md", "bin/missing.sh")])


class Claude21Tests(unittest.TestCase):
    def test_zero_and_evidence(self) -> None:
        for broken in (VALID.replace("無發現", "無發現\n索引損毀"),
                       VALID.replace("skills/llms.txt:12", "example.com:8080")):
            with self.assertRaises(ValueError):
                validate_review(broken)
        validate_review(VALID.replace(":12", ":12行"))

    def test_route_boundaries(self) -> None:
        from skill_health_validation import ROUTE
        text = "~/Agent_skill/bin/app ~/Agent_skill/rules/x.md的規則 ~/Agent_skill/x.py.bak"
        self.assertEqual(ROUTE.findall(text), ["bin/app", "rules/x.md", "x.py.bak"])

    def test_relative_and_unicode(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "skills/demo").mkdir(parents=True)
            (root / "skills/demo/SKILL.md").write_text("skills/中文/SKILL.md python3 scripts/run.py")
            self.assertEqual(len(find_missing_references(temp)[1]), 2)
            (root / "skills/demo/scripts").mkdir()
            (root / "skills/demo/scripts/run.py").touch()
            self.assertEqual(len(find_missing_references(temp)[1]), 1)
