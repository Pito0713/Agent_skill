"""Strict B-layer report contract and repository route checks."""
import re
from pathlib import Path

FOOTER = re.compile(r"B 層審查完成（B1：(\d+) 條、B2：(\d+) 條、B3：(\d+) 條觀測）")
HEADER = re.compile(r"## (B[123])(?:\s+.*)?")
SOURCE = re.compile(
    r"(?<![\w./-])(?:[\w-][\w.-]*/)*[\w-][\w.-]*\.(?:md|txt|json|sh|py|js|ts|tsx|yml|yaml)"
    r":[1-9]\d*(?![a-zA-Z0-9_])"
)
ROUTE = re.compile(r"~/Agent_skill/((?:[\w.-]+/)*(?:[\w.-]+\.[a-zA-Z0-9]+|[\w-]+))(?![a-zA-Z0-9_./-])")


def valid_path(root: Path, name: str) -> bool:
    try:
        path = root / name
        if ".." in Path(name).parts or not path.resolve().is_relative_to(root.resolve()):
            return False
        return path.is_file() if path.suffix else path.exists()
    except (OSError, RuntimeError):
        return False


def check_routes(root: Path) -> int:
    routes = set()
    for name in ("AGENTS.md", "GEMINI.md"):
        found = ROUTE.findall((root / name).read_text(encoding="utf-8"))
        if not found:
            raise ValueError(f"{name} 找不到任何路由")
        routes.update(found)
    missing = sorted(p for p in routes if not valid_path(root, p))
    if missing:
        print("路由指向的檔案缺失")
        for path in missing:
            print(f"~/Agent_skill/{path}")
        return 11
    print(f"路由 OK（{len(routes)} 個檔案皆存在）")
    return 0


def parse_item(section: str, block: list[str]) -> dict:
    title = block[0].removeprefix("- 發現：").strip()
    evidence = [s[3:].strip() for s in block if s.startswith("證據：")]
    confidence = [s[3:].strip() for s in block if s.startswith("信心：")]
    if not title or len(evidence) != 1 or not SOURCE.search(evidence[0]):
        raise ValueError(f"{section} 發現或證據格式錯誤")
    if len(confidence) != 1 or confidence[0] not in ("高", "中", "低"):
        raise ValueError(f"{section} 信心欄位錯誤")
    keys = [s[3:].strip() for s in block if s.startswith("識別：")]
    if len(keys) != 1 or not re.fullmatch(r"[a-z0-9][a-z0-9._-]{1,95}", keys[0]):
        raise ValueError(f"{section} 缺少穩定識別或格式錯誤")
    return dict(key=keys[0], section=section, title=title, evidence=evidence[0], confidence=confidence[0])


def parse_section(section: str, lines: list[str], expected: int) -> list[dict]:
    if not lines:
        raise ValueError(f"{section} 無內容")
    if section == "B3":
        if expected == 0 and lines != ["無觀測資料"]:
            raise ValueError("B3 缺少無觀測資料標記")
        if sum(s.startswith("- ") for s in lines) != expected:
            raise ValueError("B3 觀測筆數不符")
        return []
    if not expected and (lines[0] != "無發現" or any(
        not s.startswith(("已裁決略過：", "已寫回：", "跨專案，未驗證："))
        for s in lines[1:]
    )):
        raise ValueError(f"{section} 無發現段落含未分類內容")
    starts = [i for i, s in enumerate(lines) if s.startswith("- 發現：")]
    empty = any(s.startswith("無發現") for s in lines)
    if len(starts) != expected or empty != (expected == 0):
        raise ValueError(f"{section} 發現筆數或無發現標記不符")
    if any(s.startswith(("證據", "信心")) for s in lines[:next(iter(starts), len(lines))]):
        raise ValueError(f"{section} 孤立的證據或信心")
    return [parse_item(section, lines[i:j]) for i, j in zip(starts, starts[1:] + [len(lines)])]


def validate_review(text: str) -> list[dict]:
    lines = [s.rstrip() for s in text.splitlines() if s.strip()]
    footer = FOOTER.fullmatch(lines[-1]) if lines else None
    if not footer:
        raise ValueError("完成行格式錯誤")
    sections = {}
    for line in lines[:-1]:
        if match := HEADER.fullmatch(line):
            key = match[1]
            if key in sections:
                raise ValueError(f"{key} 重複")
            sections[key] = []
        elif not sections or line.startswith(("## B", "B 層審查完成")):
            raise ValueError("章節格式錯誤")
        else:
            sections[key].append(line if key == "B3" else line.strip())
    if list(sections) != ["B1", "B2", "B3"]:
        raise ValueError("審查章節缺失或順序錯誤")
    items = []
    for section, count in zip(sections, footer.groups()):
        items.extend(parse_section(section, sections[section], int(count)))
    if len({(x["section"], x["key"]) for x in items}) != len(items):
        raise ValueError("識別重複")
    return items
