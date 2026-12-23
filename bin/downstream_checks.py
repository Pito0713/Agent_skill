#!/usr/bin/env python3
"""scan-downstream.sh 的內容檢查：失效的停用寫法、斷掉的 hook、實際載入量。

symlink 沒斷不代表下游正常。2026-12 Shopee 的 farm 全綠，但開場多載了約 57 KB：
CLAUDE.md 用「# @路徑」當註解，而 Claude Code 只略過 code span 與 fenced block，
標題行裡的 @ 照樣載入。三項檢查各印一行問題；沒有問題就不輸出。

用法：downstream_checks.py [--user-level] <專案目錄 ...>
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shlex
import sys
from pathlib import Path

LOADED_BYTES_LIMIT = 30_000  # 與 token-budget.sh 的固定開場預算同值
RECENT_TRANSCRIPTS = 3
FAKE_COMMENT = re.compile(r"^\s*#+\s+@(?:~|\.{1,2})?/\S+")
FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
SCRIPT_SUFFIXES = (".sh", ".py", ".js", ".mjs", ".cjs", ".ts")
PROJECT_HOOK_FILES = (".claude/settings.json", ".claude/settings.local.json", ".codex/hooks.json")
USER_HOOK_FILES = (".claude/settings.json", ".codex/hooks.json", ".gemini/config/hooks.json")


def fake_comment_lines(text: str) -> list[int]:
    """回傳「# @路徑」所在行號；fenced block 內的不算（那裡真的不會載入）。"""
    found, fence = [], ""
    for number, line in enumerate(text.splitlines(), 1):
        match = FENCE.match(line)
        if fence:
            if match and match[1].startswith(fence):
                fence = ""
        elif match:
            fence = match[1]
        elif FAKE_COMMENT.match(line):
            found.append(number)
    return found


def check_fake_comments(project: Path) -> list[str]:
    issues = []
    for name in ("CLAUDE.md", "CLAUDE.local.md", ".claude/CLAUDE.md"):
        path = project / name
        if not path.is_file():
            continue
        lines = fake_comment_lines(path.read_text(encoding="utf-8"))
        if lines:
            issues.append(f"{project.name}:{name} 的「# @路徑」仍會載入，要停用請整行刪除："
                          f"第 {'、'.join(map(str, lines))} 行")
    return issues


def nested_commands(node: object) -> list[str]:
    if isinstance(node, list):
        return [command for item in node for command in nested_commands(item)]
    if not isinstance(node, dict):
        return []
    own = [node["command"]] if isinstance(node.get("command"), str) else []
    return own + [command for value in node.values() for command in nested_commands(value)]


def hook_commands(settings: dict, name: str) -> list[str]:
    """Claude 與 Codex 的 hook 在 "hooks" 底下；agy 的整份檔案都是 hook。"""
    return nested_commands(settings if name.startswith(".gemini/") else settings.get("hooks"))


def missing_scripts(command: str, project: Path) -> list[str]:
    """只判斷展開後是絕對路徑的執行檔或腳本；含其他變數的寫法無從得知，不猜。"""
    for name, value in (("HOME", os.path.expanduser("~")), ("CLAUDE_PROJECT_DIR", str(project))):
        command = command.replace("${%s}" % name, value).replace("$" + name, value)
    try:
        words = shlex.split(command)
    except ValueError:
        return []
    missing = []
    for position, word in enumerate(words):
        path = os.path.expanduser(word)
        if not path.startswith("/") or "$" in path:
            continue
        if (position == 0 or path.endswith(SCRIPT_SUFFIXES)) and not os.path.exists(path):
            missing.append(path)
    return missing


def check_hooks(root: Path, label: str, names: tuple) -> list[str]:
    issues = []
    for name in names:
        path = root / name
        if not path.is_file():
            continue
        try:
            settings = json.loads(path.read_text(encoding="utf-8"))
        except ValueError as error:
            issues.append(f"{label}:{name} 不是合法 JSON（{error}）")
            continue
        for command in hook_commands(settings if isinstance(settings, dict) else {}, name):
            issues.extend(f"{label}:{name} 的 hook 指向不存在的檔案：{script}"
                          for script in missing_scripts(command, root))
    return list(dict.fromkeys(issues))


def last_loaded(transcript: Path) -> tuple[float, int] | None:
    """回傳該對話最後一次載入 instructions 的（時間, bytes）。"""
    latest = None
    with open(transcript, encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if '"instructions"' not in line:
                continue
            try:
                record = json.loads(line)
                attachment = record.get("attachment") or {}
                if attachment.get("type") != "instructions":
                    continue
                when = datetime.datetime.fromisoformat(record["timestamp"].replace("Z", "+00:00"))
                size = sum(len(item["content"].encode("utf-8")) for item in attachment["files"])
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            latest = (when.timestamp(), size)
    return latest


def check_loaded_bytes(project: Path) -> list[str]:
    """量 Claude Code 真正載入的量。transcript 格式未公開，讀不到就略過、不報錯。

    CLAUDE.md 改過之後還沒開新對話時，舊紀錄不代表現況，也略過。
    """
    slug = re.sub(r"[^A-Za-z0-9]", "-", str(project))
    folder = Path(os.path.expanduser("~/.claude/projects")) / slug
    try:
        recent = sorted(folder.glob("*.jsonl"), key=lambda p: p.stat().st_mtime)[-RECENT_TRANSCRIPTS:]
        measured = [result for result in map(last_loaded, recent) if result]
        changed_at = (project / "CLAUDE.md").stat().st_mtime
    except OSError:
        return []
    if not measured:
        return []
    loaded_at, size = max(measured)
    if loaded_at < changed_at or size <= LOADED_BYTES_LIMIT:
        return []
    return [f"{project.name}:Claude 開場實際載入的指示超過 {LOADED_BYTES_LIMIT} bytes（{size}）"]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--user-level", action="store_true", help="一併檢查 ~/.claude 與 ~/.codex 的 hook")
    parser.add_argument("projects", nargs="*", type=Path)
    arguments = parser.parse_args()
    issues = []
    for project in arguments.projects:
        project = project.resolve()
        issues += check_fake_comments(project)
        issues += check_hooks(project, project.name, PROJECT_HOOK_FILES)
        issues += check_loaded_bytes(project)
    if arguments.user_level:
        issues += check_hooks(Path(os.path.expanduser("~")), "使用者層", USER_HOOK_FILES)
    for issue in issues:
        print(issue)
    return 0


if __name__ == "__main__":
    sys.exit(main())
