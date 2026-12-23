#!/usr/bin/env python3
"""Stop hook：回答講了外部事實，本輪卻沒查、也沒標示，就要求補查一次。

為什麼：freshness-guard.py 只在回答前提醒，模型仍可能憑記憶斷言（2026-12-22「Opus 5.6 不存在」）。
這裡看的是客觀條件：句子講到產品版本是否存在、是否最新，或稅率與價格；本輪沒有查證動作；
全文沒有來源連結，也沒有「未查證」。
抓不到：藏在腳本裡的假設、這幾類以外的事實、附了不相關連結的回答。

只補查一次（stop_hook_active）。claude -p 不處理：它只輸出最後一則，補查會把原本的結果換掉。
任何解析問題都不輸出、exit 0。
"""
from __future__ import annotations

import json
import os
import re
import sys

MAX_QUOTES = 3
QUOTE_LENGTH = 120

PRODUCT_VERSION = re.compile(
    r"\b(opus|sonnet|haiku|fable|claude|gpt|gemini|llama|mistral|grok|deepseek|qwen|codex|react|next(?:\.js)?"
    r"|node|python|ios|android|macos|windows|tailwind|vite|npm)\b[\s\-_.v]*\d+(\.\d+)*", re.IGNORECASE)
RELEASE_STATUS = re.compile(
    r"不存在|沒有這個|尚未(發布|推出)|還沒(發布|推出|出)|最新(的)?(版|版本|是)|已(經)?(發布|推出|停用|淘汰)|定價"
    r"|does(n't| not) exist|latest|released|deprecated", re.IGNORECASE)
RATE_OR_PRICE = re.compile(
    r"(稅率|證交稅|關稅|定價|月費|年費|API 價格|免費方案|手續費).{0,20}\d+(\.\d+)?\s*%"
    r"|\$\s?\d+(\.\d+)?\s*/\s*(M|月|month|mo)", re.IGNORECASE)
SOURCE_OR_LABEL = re.compile(
    r"https?://(?!localhost|127\.)|未查證|沒有查證|憑記憶|沒查過|unverified|from memory", re.IGNORECASE)

LOOKUP_TOOLS = ("WebSearch", "WebFetch")
LOOKUP_INPUT = re.compile(
    r'web-fetch|curl[^"]*https?://(?!localhost|127\.)|codex-ro|npm view|pip index|brew info|--version', re.IGNORECASE)
MACHINE_TEXT = ("<task-notification>", "<local-command", "<command-name>", "<bash-", "Tool loaded.")


def find_claims(answer: str) -> list[str]:
    if SOURCE_OR_LABEL.search(answer):
        return []
    prose = re.sub(r"```[\s\S]*?```", "", answer).split("English check")[0]
    sentences = (part.strip(" *-|") for part in re.split(r"[。！？\n]|(?<=[a-z])\. ", prose))
    return [text[:QUOTE_LENGTH] for text in sentences
            if (PRODUCT_VERSION.search(text) and RELEASE_STATUS.search(text)) or RATE_OR_PRICE.search(text)]


def starts_turn(record: dict) -> bool:
    """使用者親自送出的訊息才算新的一輪；工具結果、背景通知、壓縮摘要都不算。"""
    if record.get("type") != "user" or record.get("isMeta") or record.get("isCompactSummary"):
        return False
    content = record["message"].get("content")
    if isinstance(content, list):
        if any(block.get("type") == "tool_result" for block in content):
            return False
        content = " ".join(block.get("text", "") for block in content if block.get("type") == "text")
    return not str(content).lstrip().startswith(MACHINE_TEXT)


def is_lookup(block: dict) -> bool:
    if block.get("type") != "tool_use":
        return False
    name = block.get("name", "")
    return name in LOOKUP_TOOLS or "docs__" in name or bool(LOOKUP_INPUT.search(json.dumps(block.get("input"))))


def looked_up_this_turn(transcript: str) -> bool:
    with open(transcript, encoding="utf-8", errors="replace") as handle:
        lines = handle.readlines()
    for line in reversed(lines):
        if '"user"' not in line and '"tool_use"' not in line:
            continue
        try:
            record = json.loads(line)
        except ValueError:
            continue  # 對話檔可能正在寫入
        if record.get("isSidechain"):
            continue
        if record.get("type") == "assistant" and any(map(is_lookup, record["message"].get("content") or [])):
            return True
        if starts_turn(record):
            return False
    return False


def build_request(claims: list[str]) -> str:
    quotes = "\n".join(f"- {claim}" for claim in claims[:MAX_QUOTES])
    return ("上一則回答有外部事實，但這一輪沒有查證動作，也沒附來源或標示：\n" + quotes +
            "\n請現在查官方來源，再用簡短補充回覆：正確就附來源連結，錯了就明確更正，查不到就寫「未查證」。"
            "如果它其實來自使用者的設定、檔案或你算出的結果，用一句話說明出處即可。不要重貼整份回答。")


def main() -> int:
    try:
        event = json.load(sys.stdin)
        if event.get("stop_hook_active") or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk"):
            return 0
        claims = find_claims(event.get("last_assistant_message") or "")
        if claims and not looked_up_this_turn(event["transcript_path"]):
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "Stop", "additionalContext": build_request(claims)}}, ensure_ascii=False))
    except (ValueError, KeyError, TypeError, AttributeError, OSError):
        return 0  # 檢查失敗不可卡住對話
    return 0


if __name__ == "__main__":
    sys.exit(main())
