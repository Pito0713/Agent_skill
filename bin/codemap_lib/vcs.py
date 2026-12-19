"""git 查詢：repo 根目錄與已刪路徑是否真的存在過。不是 git repo 時回傳 None，呼叫端自行退回。"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import List, Optional, Set


def git_toplevel(root: Path) -> Optional[Path]:
    try:
        output = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        return None
    return Path(output.stdout.decode().strip()).resolve()


def git_known_paths(root: Path, paths: List[str]) -> Optional[Set[str]]:
    """這些路徑（相對 root）中，git 有記錄的：HEAD、index，或歷史上曾被刪除（`git diff HEAD~1` 這類已 commit 的刪除）。

    不是 git repo 回傳 None。路徑都要在 root 底下：pathspec 只要有一個在 repo 外，git 會整批失敗。
    """
    if git_toplevel(root) is None:
        return None
    known: Set[str] = set()
    # --literal-pathspecs：檔名裡的 `:(`、`*` 不是 pathspec 語法，否則一個怪檔名會讓整批查詢失敗
    git = ["git", "--literal-pathspecs"]
    commands = (git + ["ls-tree", "-r", "-z", "--name-only", "HEAD", "--"], git + ["ls-files", "-z", "--"],
                git + ["log", "--all", "-z", "--diff-filter=D", "--name-only", "--format=", "--relative", "--"])
    for command in commands:
        remaining = [p for p in paths if p not in known]
        if not remaining:
            break  # HEAD / index 已確認，不必掃歷史
        result = subprocess.run(command + remaining, cwd=root, capture_output=True)  # 沒有 HEAD 時 ls-tree 失敗，只靠後兩項
        known |= {name for name in result.stdout.decode("utf-8", "surrogateescape").split("\0") if name}
    # 淺 clone 看不到較早的刪除：查不到的路徑留給呼叫端當成 unanalyzed（exit 4），不會誤判成安全
    return known
