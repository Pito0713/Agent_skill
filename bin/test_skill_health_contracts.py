import tempfile
import unittest
from pathlib import Path

from skill_health_contracts import candidates, check_command, routing, wiring


class ContractTests(unittest.TestCase):
    def test_english_boundaries(self) -> None:
        data = {"demo": {"triggers": "IA、bug"}}
        self.assertEqual(candidates(data, "trial debug"), set())
        self.assertEqual(candidates(data, "ＢＵＧ!"), {"demo"})

    def test_route_mutations(self) -> None:
        index = {"demo": {"triggers": "OK"}}
        rules = {"routes": {"demo": "ok"}, "negative": ["skip"]}
        self.assertFalse(routing(index, rules, ""))
        index["demo"]["triggers"] = "skip"
        self.assertEqual(len(routing(index, rules, "")), 2)
        index["other"] = {"triggers": "SKIP"}
        self.assertTrue(any("重疊" in e for e in routing(index, rules, "")))

    def test_comment_and_deleted_file(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "demo.sh").touch()
            self.assertFalse(check_command(root, "# bash demo.sh", "bash demo.sh"))
            self.assertFalse(check_command(root, "bash demo.sh.bak", "bash demo.sh"))
            self.assertTrue(check_command(root, "bash demo.sh arg", "bash demo.sh"))
            self.assertFalse(check_command(root, "bash absent.sh", "bash absent.sh"))

    def test_doc_is_not_automation(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            index = {"demo": {"path": "SKILL.md"}}
            (root / "SKILL.md").write_text("Mention bash check.sh here")
            (root / "check.sh").write_text("# bash check.sh")
            rules = {"dependencies": {"demo": ["missing"]},
                     "commands": {"demo": ["bash check.sh"]},
                     "automation": {"check.sh": ["bash check.sh"]}}
            self.assertEqual(len(wiring(root, index, rules)), 3)


class Claude23Tests(unittest.TestCase):
    def test_tie_wrong_winner(self) -> None:
        index = {"version-log": {"triggers": "記錄版本"}, "obsidian-save": {"triggers": "幫我記錄"}}
        prompt = "幫我記錄版本"
        bad = "走 obsidian-save，不走 version-log"
        rules = {"routes": {"version-log": prompt, "obsidian-save": "幫我記錄"},
                 "tie_breaks": {prompt: bad}, "negative": []}
        self.assertTrue(routing(index, rules, bad))

    def test_inactive_commands(self) -> None:
        from skill_health_contracts import command_lines, shell_examples
        for body in ("cat <<'EOF'\nbash demo.sh\nEOF", "if false; then\nbash demo.sh\nfi",
                     "exit 0\nbash demo.sh"):
            self.assertNotIn("bash demo.sh", command_lines(body))
        fence = chr(96) * 3
        self.assertFalse(shell_examples(f"{fence}x".replace("x", chr(96)) +
                                        f"\n{fence}bash\nbash demo.sh\n{fence}\n"))

    def test_dependency_requires_reference(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            (root / "a.md").write_text("不要用 debug 模式")
            (root / "b.md").touch()
            index = {"demo": {"path": "a.md"}, "debug": {"path": "b.md"}}
            rules = {"dependencies": {"demo": ["debug"]}, "commands": {}, "automation": {}}
            self.assertEqual(wiring(root, index, rules), ["依賴 demo → debug"])
