"""bin/downstream_checks.py 的測試。Shopee 2026-12 的實際寫法是正例來源。"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import downstream_checks as checks


class DownstreamCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name).resolve()
        self.project = self.home / "shop"
        (self.project / ".claude").mkdir(parents=True)
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_heading_import_is_not_a_comment(self) -> None:
        text = "@~/a.md\n# @~/b.md\n\n```\n# @~/c.md\n```\n# 標題 @someone\n## @./d.md\n"
        self.assertEqual(checks.fake_comment_lines(text), [2, 8])

    def test_reports_file_and_lines(self) -> None:
        (self.project / "CLAUDE.md").write_text("# shop\n# @~/b.md\n", encoding="utf-8")
        self.assertIn("第 2 行", checks.check_fake_comments(self.project)[0])

    def hook_issues(self, command: str) -> list:
        settings = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": command}]}]}}
        (self.project / ".claude/settings.json").write_text(json.dumps(settings), encoding="utf-8")
        return checks.check_hooks(self.project, "shop", checks.PROJECT_HOOK_FILES)

    def test_missing_agy_hook_script(self) -> None:
        # agy 的 hooks.json 沒有外層 "hooks"，也沒有 matcher 群組
        folder = self.home / ".gemini/config"
        folder.mkdir(parents=True)
        config = {"search-first": {"PreInvocation": [{"command": "python3 $HOME/gone.py"}]}}
        (folder / "hooks.json").write_text(json.dumps(config), encoding="utf-8")
        issues = checks.check_hooks(self.home, "使用者層", checks.USER_HOOK_FILES)
        self.assertEqual(len(issues), 1)
        self.assertIn("gone.py", issues[0])

    def test_missing_hook_script(self) -> None:
        (self.home / "ok.py").touch()
        self.assertIn("gone.sh", self.hook_issues("$HOME/gone.sh")[0])
        self.assertEqual(len(self.hook_issues('python3 "${CLAUDE_PROJECT_DIR}/gone.py" --out /nope')), 1)
        for fine in ("python3 ~/ok.py", "echo done", "$UNKNOWN/gone.sh", "bash -c 'unclosed"):
            self.assertEqual(self.hook_issues(fine), [], fine)

    def test_invalid_settings_json_is_reported(self) -> None:
        (self.project / ".claude/settings.json").write_text("{", encoding="utf-8")
        self.assertIn("不是合法 JSON", checks.check_hooks(self.project, "shop", checks.PROJECT_HOOK_FILES)[0])

    def write_transcript(self, size: int, timestamp: str) -> None:
        folder = self.home / ".claude/projects" / checks.re.sub(r"[^A-Za-z0-9]", "-", str(self.project))
        folder.mkdir(parents=True, exist_ok=True)
        record = {"timestamp": timestamp,
                  "attachment": {"type": "instructions", "files": [{"path": "x", "content": "a" * size}]}}
        (folder / "s.jsonl").write_text('{"type":"instructions"\n' + json.dumps(record) + "\n", encoding="utf-8")

    def test_loaded_bytes(self) -> None:
        self.assertEqual(checks.check_loaded_bytes(self.project), [], "沒有對話紀錄")
        (self.project / "CLAUDE.md").touch()
        self.write_transcript(30_001, "2999-01-01T00:00:00Z")
        self.assertIn("（30001）", checks.check_loaded_bytes(self.project)[0])
        self.write_transcript(30_000, "2999-01-01T00:00:00Z")
        self.assertEqual(checks.check_loaded_bytes(self.project), [])
        self.write_transcript(99_999, "2020-01-01T00:00:00Z")
        self.assertEqual(checks.check_loaded_bytes(self.project), [], "CLAUDE.md 改過後的舊紀錄不算")


if __name__ == "__main__":
    unittest.main()
