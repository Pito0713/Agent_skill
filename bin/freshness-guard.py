#!/usr/bin/env python3
"""Prompt hook for Claude Code, Codex and agy: search the sources before answering external facts.

Why: on 2026-12-22 the agent said "Opus 5.6 does not exist" from memory, but it
had been released the day before (after the knowledge cutoff). The user asked
for the rule to cover every external fact (news, events, versions, docs ...),
not only model versions. Keywords cannot catch every phrasing, so a short
general rule is injected on every prompt; keyword hits add a stronger flag.
Fails open: any parsing problem prints nothing and exits 0.

Claude Code and Codex share the UserPromptSubmit contract. agy has no such event:
it uses PreInvocation, which fires before every model call, so only the first call
of each question (invocationNum 0) gets the rule.
"""
from __future__ import annotations

import json
import re
import sys

VERSIONED_PRODUCT = re.compile(
    r"\b(opus|sonnet|haiku|fable|claude|gpt|o\d|gemini|llama|mistral|grok|deepseek|qwen|codex"
    r"|react|next|node|python|ios|android|macos|windows)[\s\-_.]*\d+(\.\d+)?",
    re.IGNORECASE,
)
FRESHNESS_KEYWORDS = re.compile(
    r"latest|newest|release[ds]?\b|launch|exist|available|pricing|price|model list"
    r"|news|today|recent|current|announce|happened|cve"
    r"|最新|剛出|出了嗎|有沒有出|發布|釋出|推出|上市|存在|價格|定價|模型清單"
    r"|新聞|剛剛|今天|最近|現在|目前|發生|公告|宣布|是真的嗎",
    re.IGNORECASE,
)

GENERAL_RULE = (
    "Search-first rule: if the answer depends on facts outside this repo and "
    "conversation (news, events, releases, versions, prices, docs, APIs, people, "
    "companies, laws), search the web (WebSearch) or read the official docs BEFORE answering, "
    "and cite sources. Never say something does or does not exist from memory; "
    "your knowledge has a cutoff. This includes outside numbers used inside scripts "
    "and estimates (prices, ratios, rates, limits). Mark anything you could not "
    "check as 未查證 next to the claim."
)
STRONG_FLAG = "This prompt very likely needs it. "


def build_context(prompt: str) -> str:
    is_time_sensitive = VERSIONED_PRODUCT.search(prompt) or FRESHNESS_KEYWORDS.search(prompt)
    return (STRONG_FLAG if is_time_sensitive else "") + GENERAL_RULE


def build_output(event: dict) -> dict | None:
    if "invocationNum" in event:  # agy
        if event["invocationNum"] != 0:
            return None
        context = build_context(event.get("lastUserInput") or "")
        return {"injectSteps": [{"systemMessage": {"systemMessage": context}}]}
    return {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": build_context(event.get("prompt", "")),
        }
    }


def main() -> int:
    try:
        output = build_output(json.load(sys.stdin))
    except (json.JSONDecodeError, AttributeError, TypeError):
        return 0
    if output:
        print(json.dumps(output))
    return 0


if __name__ == "__main__":
    sys.exit(main())
