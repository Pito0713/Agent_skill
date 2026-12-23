"""Regression test for bin/unverified-claim-guard.py (Stop hook).

起因：2026-12-22 憑記憶回答「Opus 5.6 這個模型不存在」。送出前的提醒擋不住，
所以回答後再檢查一次：講了外部事實、本輪沒查、也沒標示，就要求補查。
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).with_name("unverified-claim-guard.py")
INCIDENT = "就我所知，**Opus 5.6 這個模型不存在**。\n目前最新版本是 Opus 5.5。"
TAX_ANSWER = "稅務：台股賣出只有證交稅（個股 0.3%、ETF 0.1%），所以賣出成本低。"


def prompt(text, **extra):
    return {"type": "user", "message": {"content": text}, **extra}


def tool(name, **tool_input):
    return {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]}}


def tool_result():
    return {"type": "user", "message": {"content": [{"type": "tool_result", "content": "ok"}]}}


SEARCH = [tool("WebSearch", query="Opus 5.6"), tool_result()]
ASK = prompt("why opus5.6 is not in the model list", origin={"kind": "human"})


class UnverifiedClaimGuardTest(unittest.TestCase):
    def run_hook(self, answer, records=(ASK,), entrypoint="cli", raw=None, **event):
        with tempfile.TemporaryDirectory() as folder:
            transcript = Path(folder) / "t.jsonl"
            transcript.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in records), encoding="utf-8")
            payload = {"hook_event_name": "Stop", "stop_hook_active": False,
                       "transcript_path": str(transcript), "last_assistant_message": answer, **event}
            result = subprocess.run(
                [sys.executable, str(HOOK)], input=raw if raw is not None else json.dumps(payload),
                capture_output=True, text=True, check=True,
                env={**os.environ, "CLAUDE_CODE_ENTRYPOINT": entrypoint})
        return result.stdout

    def assert_asks(self, *args, **kwargs):
        output = json.loads(self.run_hook(*args, **kwargs))["hookSpecificOutput"]
        self.assertEqual(output["hookEventName"], "Stop")
        return output["additionalContext"]

    def test_incident_is_sent_back_with_the_quote(self):
        self.assertIn("Opus 5.6 這個模型不存在", self.assert_asks(INCIDENT))

    def test_tax_rate_from_memory_is_sent_back(self):
        self.assertIn("證交稅", self.assert_asks(TAX_ANSWER))

    def test_lookup_in_this_turn_passes(self):
        for call in (SEARCH[0], tool("WebFetch", url="https://a.b"), tool("mcp__x_docs__get_doc", path="/p"),
                     tool("Agent", subagent_type="web-fetch"), tool("Bash", command="curl -s https://a.b"),
                     tool("Bash", command="npm view x version")):
            with self.subTest(call=call):
                self.assertEqual(self.run_hook(INCIDENT, [ASK, call, tool_result()]), "")

    def test_lookup_in_an_earlier_turn_does_not_count(self):
        self.assert_asks(TAX_ANSWER, [ASK, *SEARCH, prompt("那稅呢")])

    def test_local_request_is_not_a_lookup(self):
        self.assert_asks(INCIDENT, [ASK, tool("Bash", command="curl -s http://localhost:5173/"), tool_result()])

    def test_machine_messages_do_not_start_a_new_turn(self):
        for record in (prompt("<task-notification>done", origin={"kind": "task-notification"}),
                       prompt("This session is being continued", isCompactSummary=True),
                       prompt("caveat", isMeta=True), prompt("Tool loaded.")):
            with self.subTest(record=record):
                self.assertEqual(self.run_hook(INCIDENT, [ASK, *SEARCH, record]), "")

    def test_source_or_label_passes(self):
        for note in ("來源：https://www.anthropic.com/news", "（未查證）"):
            with self.subTest(note=note):
                self.assertEqual(self.run_hook(INCIDENT + note), "")

    def test_local_url_is_not_a_source(self):
        self.assert_asks(INCIDENT + "看 http://localhost:5173/")

    def test_project_answers_pass(self):
        for answer in ("README 的版本紀錄已更新到 v5.13，27 支測試全部通過。",
                       "```\nOpus 5.6 不存在\n```\n上面是原本的輸出。",
                       "已改好。\n\n**English check**\n- latest python 3.12 → the latest Python 3.12"):
            with self.subTest(answer=answer):
                self.assertEqual(self.run_hook(answer), "")

    def test_asks_only_once(self):
        self.assertEqual(self.run_hook(INCIDENT, stop_hook_active=True), "")

    def test_headless_run_is_left_alone(self):
        # claude -p 只輸出最後一則；補查會把原本的報告換掉
        self.assertEqual(self.run_hook(INCIDENT, entrypoint="sdk-cli"), "")

    def test_broken_input_fails_open(self):
        self.assertEqual(self.run_hook("", raw="not json"), "")
        self.assertEqual(self.run_hook("", raw="[]"), "")
        self.assertEqual(self.run_hook(INCIDENT, transcript_path="/nonexistent"), "")


if __name__ == "__main__":
    unittest.main()
