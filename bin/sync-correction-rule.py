"""同步 ADR-039 的常駐規則。預設只檢查，--staged 只讀 Git index。"""

import argparse
import re
import subprocess
import sys
from pathlib import Path

SOURCE = Path("governance/enforcement-layers.md")
ENTRIES = (Path("AGENTS.md"), Path("GEMINI.md"), Path("CLAUDE.global.md"))
MARKER = "**每次使用者糾正時**"
NUMBERED = re.compile(r"^([0-9]+\. )" + re.escape(MARKER))


def read_document(path: Path, staged: bool) -> str:
    if not staged:
        if path.is_symlink():
            raise ValueError(f"{path} 不應為 symlink")
        return path.read_bytes().decode("utf-8")
    result = subprocess.run(
        ["git", "show", f":{path}"], capture_output=True, check=False
    )
    if result.returncode:
        raise ValueError(f"無法讀取暫存區的 {path}")
    return result.stdout.decode("utf-8")


def entry_update(path: Path, rule: str, staged: bool) -> tuple[str, str]:
    document = read_document(path, staged)
    lines = document.splitlines(keepends=True)
    matches = [i for i, line in enumerate(lines) if NUMBERED.match(line)]
    if len(matches) != 1:
        raise ValueError(f"{path} 須恰有一條編號的糾正規則，找到 {len(matches)} 條")
    index = matches[0]
    prefix, _, body = lines[index].partition(MARKER)
    ending = body[len(body.rstrip("\r\n")):]
    lines[index] = prefix + rule + ending
    return document, "".join(lines)


def synchronize(staged: bool, write: bool) -> None:
    source = read_document(SOURCE, staged)
    rules = [line for line in source.splitlines() if line.startswith(MARKER)]
    if len(rules) != 1 or not rules[0][len(MARKER):].strip():
        raise ValueError(f"{SOURCE} 須恰有一條完整的糾正規則")
    updates = {}
    for path in ENTRIES:
        original, updated = entry_update(path, rules[0], staged)
        if original != updated:
            updates[path] = updated
    if updates and not write:
        raise ValueError("與正本不同的入口有 " + ", ".join(map(str, updates)))
    for path, content in updates.items():
        path.write_bytes(content.encode("utf-8"))
        print(f"已同步 {path}")
    print("糾正規則同步 3/3")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--staged", action="store_true", help="檢查 Git 暫存區")
    mode.add_argument("--write", action="store_true", help="以正本更新工作區的既有規則")
    options = parser.parse_args()
    try:
        synchronize(options.staged, options.write)
    except (OSError, ValueError) as error:
        print(f"糾正規則檢查失敗，{error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
