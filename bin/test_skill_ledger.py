"""skill_ledger.py 的測試：日期只往後推、缺口要說出來、壞掉的紀錄檔不可覆寫。"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import skill_ledger

SCRIPT = Path(__file__).resolve().parent / "skill_ledger.py"
NOW = datetime.now(timezone.utc)


def day(days_ago: int) -> str:
    return (NOW - timedelta(days=days_ago)).date().isoformat()


class LedgerCase(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.claude, self.codex, self.repo = (self.root / name for name in ("claude", "codex", "repo"))
        self.ledger = self.root / "reports" / "skill-last-used.json"
        names = ("alpha", "beta", "gamma", "delta", "unused")
        for path in (self.claude, self.codex, *(self.repo / "skills" / name for name in names)):
            path.mkdir(parents=True)
        index = {"skills": [{"name": name, "path": f"skills/{name}/SKILL.md"} for name in names]}
        (self.repo / "skills/index.json").write_text(json.dumps(index), encoding="utf-8")

    def write_log(self, path: Path, records: list[dict], days_ago: int) -> Path:
        path.write_text("".join(json.dumps(record) + "\n" for record in records), encoding="utf-8")
        moment = (NOW - timedelta(days=days_ago)).timestamp()
        os.utime(path, (moment, moment))
        return path

    def codex_read(self, name: str, skill: str, days_ago: int, workdir: str = "/elsewhere") -> Path:
        command = {"cmd": f"cat {self.repo}/skills/{skill}/SKILL.md", "workdir": workdir}
        record = {"type": "response_item", "timestamp": (NOW - timedelta(days=days_ago)).isoformat(),
                  "payload": {"type": "function_call", "call_id": name, "arguments": json.dumps(command)}}
        return self.write_log(self.codex / f"rollout-{name}.jsonl", [record], days_ago)

    def claude_record(self, kind: str, days_ago: int, content: object) -> dict:
        return {"type": kind, "sessionId": "s", "uuid": f"{kind}{days_ago}", "cwd": "/elsewhere",
                "entrypoint": "cli", "timestamp": (NOW - timedelta(days=days_ago)).isoformat(),
                "message": {"content": content}}

    def scan(self, codex: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--repo", str(self.repo), "--ledger", str(self.ledger),
             "--claude-root", str(self.claude), "--codex-root", str(codex or self.codex)],
            capture_output=True, text=True, check=False)

    def saved(self) -> dict:
        return json.loads(self.ledger.read_text(encoding="utf-8"))

    def compress(self, log: Path) -> None:
        """Codex 的做法：換成 .zst，保留原本的修改時間。"""
        log.rename(log.with_name(log.name + ".zst"))


class DateTests(LedgerCase):
    def test_each_kind_of_evidence_keeps_its_own_date(self) -> None:
        tool = lambda call, name, payload: {"type": "tool_use", "id": call, "name": name, "input": payload}
        target = f"{self.repo}/skills/delta/SKILL.md"
        self.write_log(self.claude / "s.jsonl", [
            self.claude_record("user", 5, "<command-name>/alpha</command-name>"),
            self.claude_record("user", 2, "<command-name>/clear</command-name>"),  # 內建指令，不是 skill
            self.claude_record("assistant", 4, [tool("c1", "Skill", {"skill": "alpha"})]),
            self.claude_record("assistant", 1, [tool("c2", "Edit", {"file_path": target})]),
        ], 1)
        self.codex_read("a", "alpha", 3)
        self.codex_read("b", "beta", 2, workdir=str(self.repo))
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.saved()["skills"], {
            "alpha": {"typed": day(5), "inv": day(4), "read": day(3)},
            "beta": {"unknown": day(2)},  # repo 內的讀取無法歸類，不可升級成 read
        })  # delta 只有被修改，不算使用
        self.assertIn("5 份 skill 有 2 份", result.stdout)
        self.assertIn("沒有任何紀錄：gamma、delta、unused", result.stdout)

    def test_dates_only_move_forward(self) -> None:
        log = self.codex_read("a", "alpha", 3)
        self.scan()
        log.unlink()
        self.codex_read("b", "beta", 1)
        self.scan()
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(3)}, "對話檔消失後日期要留著")
        self.codex_read("old", "beta", 9)
        self.codex_read("b", "gamma", 1)
        self.scan()
        self.assertEqual(self.saved()["skills"]["beta"], {"read": day(1)}, "較舊的紀錄不可蓋掉較新的")
        self.codex_read("c", "alpha", 0)
        self.scan()
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(0)})

    def test_unreadable_ledger_is_never_overwritten(self) -> None:
        self.codex_read("a", "alpha", 1)
        self.ledger.parent.mkdir()
        for content in ('{"version": 1, "skills": {', "[]", '{"version": 2, "coverage": {}, "skills": {}}'):
            with self.subTest(content=content):
                self.ledger.write_text(content, encoding="utf-8")
                result = self.scan()
                self.assertNotIn(result.returncode, (0, 10))
                self.assertIn("沒有更動", result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertEqual(self.ledger.read_text(encoding="utf-8"), content)

    def test_last_known_keeps_unattributed_reads_apart(self) -> None:
        for dates, expected in (
            ({}, ""),
            ({"typed": "2026-08-01", "read": "2026-11-24"}, "2026-11-24 read"),
            ({"read": "2026-11-24", "inv": "2026-11-24"}, "2026-11-24 inv"),  # 同一天取較強的證據
            ({"unknown": "2026-11-24"}, "2026-11-24 ?"),
            ({"read": "2026-11-16", "unknown": "2026-11-24"}, "2026-11-16 read, 2026-11-24 ?"),
            ({"read": "2026-11-24", "unknown": "2026-11-24"}, "2026-11-24 read"),
        ):
            with self.subTest(dates=dates):
                self.assertEqual(skill_ledger.last_known(dates), expected)


class CoverageTests(LedgerCase):
    def test_log_seen_before_compression_is_no_problem(self) -> None:
        log = self.codex_read("a", "alpha", 20)
        self.scan()
        self.compress(log)
        self.codex_read("b", "beta", 1)
        result = self.scan()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.saved()["coverage"]["codex"]["since"], day(20))
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(20)})

    def test_unseen_compressed_logs_warn_until_backfilled(self) -> None:
        for name, days_ago in (("a", 40), ("b", 20)):
            self.compress(self.codex_read(name, "alpha", days_ago))
        self.codex_read("c", "beta", 1)
        for _ in range(2):  # 第二次執行不可因為「上次掃過」就不再警告
            result = self.scan()
            self.assertEqual(result.returncode, 10, result.stdout)
            self.assertIn(f"2 份 Codex 紀錄沒有計入（{day(40)} 至 {day(20)}）", result.stdout.splitlines()[0])
            self.assertEqual(self.saved()["coverage"]["codex"]["since"], day(19), "只能保證最後一份之後的日子")
        # 補登：對一個全部讀得到的資料夾執行同一個指令
        original, self.codex = self.codex, self.root / "expanded"
        self.codex.mkdir()
        for name, skill, days_ago in (("a", "alpha", 40), ("b", "alpha", 20), ("c", "beta", 1)):
            self.codex_read(name, skill, days_ago)
        self.assertEqual(self.scan().returncode, 0)
        result = self.scan(original)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertEqual(self.saved()["coverage"]["codex"]["since"], day(40))
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(20)})

    def test_log_changed_after_last_scan_then_compressed(self) -> None:
        self.codex_read("a", "alpha", 30)
        self.scan()
        ledger = self.saved()
        ledger["coverage"]["codex"]["until"] = (NOW - timedelta(days=15)).isoformat(timespec="seconds")
        self.ledger.write_text(json.dumps(ledger), encoding="utf-8")
        self.compress(self.codex_read("b", "beta", 10))
        self.codex_read("c", "gamma", 1)
        result = self.scan()
        self.assertEqual(result.returncode, 10)
        self.assertIn("1 份 Codex 紀錄沒有計入", result.stdout)
        self.assertEqual(self.saved()["coverage"]["codex"]["since"], day(9), "中間有缺口，不可沿用舊起點")
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(30)})

    def test_claude_coverage_breaks_when_logs_may_be_deleted(self) -> None:
        for days_since_scan, expected in ((10, "2026-01-01"), (28, "2026-01-01"), (31, day(29))):
            with self.subTest(days_since_scan=days_since_scan):
                until = (NOW - timedelta(days=days_since_scan)).isoformat(timespec="seconds")
                covered = {"since": "2026-01-01", "until": until}
                self.ledger.parent.mkdir(exist_ok=True)
                self.ledger.write_text(json.dumps({"version": 1, "coverage": {"claude": covered}, "skills": {}}))
                self.scan()
                self.assertEqual(self.saved()["coverage"]["claude"]["since"], expected)

    def test_missing_folder_warns_and_keeps_old_coverage(self) -> None:
        self.codex_read("a", "alpha", 5)
        self.scan()
        before = self.saved()["coverage"]["codex"]
        result = self.scan(self.root / "nowhere")
        self.assertEqual(result.returncode, 10)
        self.assertIn("找不到 Codex 紀錄資料夾", result.stdout.splitlines()[0])
        self.assertEqual(self.saved()["coverage"]["codex"], before)

    def test_summary_shows_when_scanning_stopped(self) -> None:
        self.codex_read("a", "alpha", 40)
        self.scan()
        ledger = self.saved()
        ledger["coverage"]["codex"]["until"] = (NOW - timedelta(days=15)).isoformat(timespec="seconds")
        self.ledger.write_text(json.dumps(ledger), encoding="utf-8")
        self.assertIn(f"Codex {day(40)} 至 {day(15)}", self.scan(self.root / "nowhere").stdout)

    def test_lines_that_cannot_be_parsed_are_reported(self) -> None:
        log = self.codex_read("a", "alpha", 1)
        log.write_text(log.read_text(encoding="utf-8") + '{"type":\n', encoding="utf-8")
        result = self.scan()
        self.assertEqual(result.returncode, 10, result.stdout)
        self.assertIn("1 行紀錄讀不了", result.stdout.splitlines()[0])
        self.assertEqual(self.saved()["skills"]["alpha"], {"read": day(1)}, "讀得到的照樣要記")

    def test_extend_coverage_joins_only_touching_scans(self) -> None:
        covered = {"since": "2026-08-04", "until": "2026-12-01T10:00:00+00:00"}
        now = datetime(2026, 12, 24, tzinfo=timezone.utc)
        for start, expected in ((date(2026, 12, 1), "2026-08-04"), (date(2026, 12, 2), "2026-12-02"),
                                (date(2026, 7, 1), "2026-07-01")):
            with self.subTest(start=start):
                self.assertEqual(skill_ledger.extend_coverage(covered, start, now)["since"], expected)


if __name__ == "__main__":
    unittest.main()
