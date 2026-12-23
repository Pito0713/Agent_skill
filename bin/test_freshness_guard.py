"""Regression test for bin/freshness-guard.py (UserPromptSubmit hook).

Origin: 2026-12-22 the agent answered "Opus 5.6 does not exist" from memory;
it had been released the day before. Prompts about model / product versions,
releases or existence must inject a search-first reminder.
"""
import json
import subprocess
import sys
import unittest
from pathlib import Path

HOOK = Path(__file__).with_name("freshness-guard.py")

SHOULD_TRIGGER = [
    "why opus5.6 it is not in the model list",
    "Opus 5.6 出了嗎",
    "gpt-6 有沒有出",
    "Claude 最新的模型是哪個",
    "Is Gemini 4 released yet?",
    "sonnet 5.6 的價格多少",
    "這個套件存在嗎",
    "剛剛那則新聞是真的嗎",
    "最近台積電發生什麼事",
    "What happened with the OpenAI announcement today?",
    "React 20 有什麼新的 API",
    "這個 CVE 現在修好了嗎",
]
ORDINARY_PROMPTS = [
    "幫我修這個 bug",
    "更新版本紀錄",
    "跑一下測試",
    "handoff",
]


def run_hook(prompt: str) -> str:
    payload = json.dumps({"hook_event_name": "UserPromptSubmit", "prompt": prompt})
    result = subprocess.run(
        [sys.executable, str(HOOK)], input=payload, capture_output=True, text=True, check=True
    )
    return result.stdout


STRONG_MARK = "This prompt very likely needs it"


def get_context(prompt: str) -> str:
    return json.loads(run_hook(prompt))["hookSpecificOutput"]["additionalContext"]


class FreshnessGuardTest(unittest.TestCase):
    def test_hook_exists(self):
        self.assertTrue(HOOK.is_file(), f"missing {HOOK}")

    def test_time_sensitive_prompts_get_strong_reminder(self):
        for prompt in SHOULD_TRIGGER:
            with self.subTest(prompt=prompt):
                context = get_context(prompt)
                self.assertIn("WebSearch", context)
                self.assertIn(STRONG_MARK, context)

    def test_every_prompt_gets_general_search_first_rule(self):
        # The rule is not limited to keywords: news or facts phrased any way
        # must still be searched, so the baseline is injected on every prompt.
        for prompt in ORDINARY_PROMPTS:
            with self.subTest(prompt=prompt):
                context = get_context(prompt)
                self.assertIn("WebSearch", context)
                self.assertIn("news", context)
                self.assertNotIn(STRONG_MARK, context)

    def test_bad_input_does_not_block_prompt(self):
        result = subprocess.run(
            [sys.executable, str(HOOK)], input="not json", capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
