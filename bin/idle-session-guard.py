#!/usr/bin/env python3
"""SessionStart / UserPromptSubmit hook：對話閒置滿 24 小時，提醒使用者重開。

為什麼：快取 1 小時就過期，隔天回到舊對話等於把整份內容重新寫入一次。
2026-12 用官方定價重播 30 天用量：24 小時門檻約省 1%，1 小時門檻約省 8%。
只提醒、不攔截、不代寫交接（ADR-015：觸發權在使用者）。訊息走 systemMessage，
只給使用者看，不進模型 context。任何解析問題都不輸出、exit 0。

門檻由使用者裁決為 24 小時（ADR-040），可用環境變數 IDLE_GUARD_HOURS 調整。
"""
from __future__ import annotations

import datetime
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

DEFAULT_IDLE_HOURS = 24
TAIL_BYTES = 4 * 1024 * 1024  # 對話檔可達數十 MB，只讀尾端
USAGE_FIELDS = ("input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens")


def last_response(transcript: str) -> tuple[float, int] | None:
    """回傳主對話最後一則回應的（時間, context tokens）。"""
    with open(transcript, "rb") as handle:
        size = handle.seek(0, os.SEEK_END)
        handle.seek(max(0, size - TAIL_BYTES))
        lines = handle.read().splitlines()
    for line in reversed(lines):
        if b'"assistant"' not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue  # 尾端第一行可能被截斷
        if record.get("type") != "assistant" or record.get("isSidechain"):
            continue
        usage = record["message"].get("usage") or {}
        when = datetime.datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
        return when.timestamp(), sum(usage.get(field) or 0 for field in USAGE_FIELDS)
    return None


def read_idle_state(event: dict, now: float) -> tuple[float, int] | None:
    if event.get("hook_event_name") == "SessionStart":
        seconds = event.get("seconds_since_last_response")  # 只有 resume / fork 才有
        return None if seconds is None else (now - seconds, event.get("context_tokens") or 0)
    return last_response(event["transcript_path"])


def claim_reminder(session_id: str, responded_at: float) -> bool:
    """同一段閒置只提醒一次：resume 時提醒過，接著送出第一句就不再重複。"""
    folder = Path(tempfile.gettempdir()) / "claude-idle-guard"
    marker = folder / re.sub(r"[^A-Za-z0-9-]", "_", session_id)
    if marker.exists() and marker.stat().st_mtime > responded_at:
        return False
    folder.mkdir(exist_ok=True)
    marker.touch()
    return True


def build_message(idle_seconds: float, tokens: int) -> str:
    size = f"，內容約 {tokens / 10_000:.0f} 萬 tokens" if tokens >= 10_000 else ""
    return (f"⏳ 這個對話已閒置 {idle_seconds / 3600:.0f} 小時{size}，快取已過期，繼續用會整份重送。"
            "要做新的事建議 /clear 重開；要延續內容，先說「交接」再重開。")


def main() -> int:
    try:
        event = json.load(sys.stdin)
        now = time.time()
        state = read_idle_state(event, now)
        limit = float(os.environ.get("IDLE_GUARD_HOURS", DEFAULT_IDLE_HOURS)) * 3600
        if state is None or now - state[0] < limit:
            return 0
        if claim_reminder(str(event.get("session_id", "")), state[0]):
            print(json.dumps({"systemMessage": build_message(now - state[0], state[1])}, ensure_ascii=False))
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return 0  # 提醒失敗不可擋住使用者送出訊息
    return 0


if __name__ == "__main__":
    sys.exit(main())
