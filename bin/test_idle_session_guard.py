"""bin/idle-session-guard.py 的測試：門檻 24 小時、只提醒一次、壞輸入不擋人。"""
import datetime
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).with_name("idle-session-guard.py")
HOUR = 3600


class IdleSessionGuardTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def run_hook(self, payload, **extra_env: str) -> str:
        text = payload if isinstance(payload, str) else json.dumps(payload)
        env = dict(os.environ, TMPDIR=self.folder.name, **extra_env)
        env.pop("IDLE_GUARD_HOURS", None) if "IDLE_GUARD_HOURS" not in extra_env else None
        result = subprocess.run([sys.executable, str(HOOK)], input=text, env=env,
                                capture_output=True, text=True, check=True)
        self.assertEqual(result.stderr, "")
        return json.loads(result.stdout)["systemMessage"] if result.stdout else ""

    def transcript(self, hours_ago: float, *tail: str) -> str:
        when = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=hours_ago)
        record = {"type": "assistant", "timestamp": when.isoformat().replace("+00:00", "Z"),
                  "message": {"usage": {"input_tokens": 5, "cache_read_input_tokens": 420_000}}}
        path = Path(self.folder.name) / "session.jsonl"
        path.write_text("\n".join(["{broken", json.dumps(record), *tail]) + "\n", encoding="utf-8")
        return str(path)

    def prompt_event(self, hours_ago: float, *tail: str) -> dict:
        return {"hook_event_name": "UserPromptSubmit", "session_id": "s1", "prompt": "hi",
                "transcript_path": self.transcript(hours_ago, *tail)}

    def resume_event(self, hours_ago: float) -> dict:
        return {"hook_event_name": "SessionStart", "source": "resume", "session_id": "s1",
                "seconds_since_last_response": hours_ago * HOUR, "context_tokens": 180_000}

    def test_threshold(self) -> None:
        self.assertEqual(self.run_hook(self.prompt_event(23.9)), "")
        message = self.run_hook(self.prompt_event(25))
        self.assertIn("閒置 25 小時", message)
        self.assertIn("42 萬 tokens", message)

    def test_resume_reminds_once(self) -> None:
        self.assertEqual(self.run_hook(self.resume_event(23)), "")
        self.assertIn("18 萬 tokens", self.run_hook(self.resume_event(48)))
        self.assertEqual(self.run_hook(self.prompt_event(48)), "", "resume 已提醒，第一句不重複")

    def test_user_records_and_sidechains_do_not_reset_idle(self) -> None:
        now = datetime.datetime.now(datetime.timezone.utc).isoformat()
        side = json.dumps({"type": "assistant", "isSidechain": True, "timestamp": now, "message": {}})
        user = json.dumps({"type": "user", "timestamp": now, "message": {"content": '"assistant"'}})
        self.assertIn("閒置 30 小時", self.run_hook(self.prompt_event(30, side, user)))

    def test_threshold_is_configurable(self) -> None:
        self.assertIn("閒置 2 小時", self.run_hook(self.prompt_event(2), IDLE_GUARD_HOURS="1"))

    def test_fails_open(self) -> None:
        new_session = {"hook_event_name": "SessionStart", "source": "startup", "session_id": "s"}
        missing = {"hook_event_name": "UserPromptSubmit", "transcript_path": "/nonexistent"}
        for payload in ("not json", "[]", "{}", new_session, missing):
            self.assertEqual(self.run_hook(payload), "")


if __name__ == "__main__":
    unittest.main()
