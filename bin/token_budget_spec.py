"""§1.1 量測規格的唯一實作。

權威定義在 `bin/token-budget.sh` 檔頭註解與 `plans/token-budget-optimization.md` §1.1；
本模組是它的程式碼落地。畸形輸入一律 raise SpecError，不猜測——2026-08-07 的
Codex 對抗測試證明,留白會讓 parser 把 plain scalar 算成 12 bytes、tab 縮排算成
10 bytes、CRLF 讓 body 少算,而且全部 exit 0。
"""

from __future__ import annotations  # 本機為 macOS 系統 Python 3.9

import json
import os
import re
from datetime import date

# 每個 token 約 2.2 bytes：2026-12-24 用本機 552 筆工具輸出實測，中位數 2.21。原本的 3.5 會少報 37%。
# 比例會隨 tokenizer 與中英文比例改變，重量方式見 plans/skill-usage-ledger.md §8。
# 僅供參考顯示，制度門檻一律用 bytes。
TOKEN_DIVISOR = 2.2
DELIMITER = b"---"
INDENT = b"  "
# 觸發詞放最前面：清單超量時，Claude Code 從描述尾端截，切在後段最後一個空白（ADR-045）。
# 句號後的空白是刻意留的切點，拿掉會連觸發詞一起截掉。
TRIGGER_LABEL = "觸發："
FULL_STOP = "。"
ENTRY_FILE = "CLAUDE.md"
INDEX_FILE = "skills/index.json"
WAIVER_PATTERN = re.compile(
    r"^(?P<approval_date>[0-9]{4}-[0-9]{2}-[0-9]{2}) "
    r"\S+ 核准：(?P<reason>[^\r\n]+)$"
)


class SpecError(Exception):
    """檔案不符合 §1.1 規格。報錯優於靜默算錯。"""


def waiver_error(name: str, value: object) -> str | None:
    """驗證 description waiver 的可稽核格式。"""
    prefix = f"{name}: description_waiver"
    if not isinstance(value, str):
        return f"{prefix} 必須是字串，格式為 YYYY-MM-DD <核准者> 核准：<理由>"
    if not value.strip():
        return f"{prefix} 不得為空，格式為 YYYY-MM-DD <核准者> 核准：<理由>"
    match = WAIVER_PATTERN.fullmatch(value)
    if match is None:
        return f"{prefix} 格式不符，預期 YYYY-MM-DD <核准者> 核准：<理由>"
    try:
        date.fromisoformat(match.group("approval_date"))
    except ValueError:
        return f"{prefix} 日期不存在：{match.group('approval_date')}"
    if not match.group("reason").strip():
        return f"{prefix} 理由不得為空白"
    return None


def resident_rules(repo: str) -> list[str]:
    """從 CLAUDE.md 的 `@` 常駐清單現算,不硬編。

    硬編的後果是接線改了工具照樣 exit 0,輸出看似精確的過期數字——
    正是本計劃在抱怨的那種「文件說有、實際沒有」。
    """
    with open(os.path.join(repo, ENTRY_FILE), encoding="utf-8") as handle:
        imports = re.findall(r"^@(\S+)$", handle.read(), re.M)
    if not imports:
        raise SpecError(f"{ENTRY_FILE}: 找不到任何 `@` 常駐載入行")
    resolved = [ENTRY_FILE]
    for relative in imports:
        if not os.path.isfile(os.path.join(repo, relative)):
            raise SpecError(f"{ENTRY_FILE} 常駐載入 `@{relative}`,但該檔不存在")
        resolved.append(relative)
    return resolved


def split_frontmatter(data: bytes, label: str) -> tuple[list[bytes], bytes]:
    """切出 frontmatter 行與 body。逐字比對 delimiter,禁止 split('---')。"""
    if b"\r\n" in data:
        raise SpecError(f"{label}: 含 CRLF 行尾,不符規格（會導致 body 少算）")
    lines = data.split(b"\n")
    if not lines or lines[0] != DELIMITER:
        raise SpecError(f"{label}: 第 1 行不是 ---")
    offset = len(lines[0]) + 1
    for index in range(1, len(lines)):
        if lines[index] == DELIMITER:
            return lines[1:index], data[offset + len(lines[index]) + 1:]
        offset += len(lines[index]) + 1
    raise SpecError(f"{label}: 找不到收尾的 --- 行")


def _description_marker(frontmatter: list[bytes], label: str) -> int:
    for index, line in enumerate(frontmatter):
        if line.startswith(b"description:"):
            marker = line[len(b"description:"):].strip()
            if marker != b"|":
                shown = marker.decode("utf-8", "replace") or "(空)"
                raise SpecError(
                    f"{label}: description 必須是 block scalar `|`,實際為 `{shown}`"
                )
            return index
    raise SpecError(f"{label}: frontmatter 缺 description")


def extract_description(frontmatter: list[bytes], label: str) -> str:
    """取 block scalar `|` 的值。

    續行須以恰好 2 個半形空格開頭,移除該 2 bytes 後原樣保留（不 strip、
    不過濾空行）。多行以 `\\n` 接合——`|` 是 literal block,保留換行;折疊成
    空格是 `>` 的語意。最後只 strip 尾隨換行。
    """
    start = _description_marker(frontmatter, label)
    collected: list[bytes] = []
    for line in frontmatter[start + 1:]:
        if line.startswith(b"\t"):
            raise SpecError(f"{label}: description 續行使用 tab 縮排,不符規格")
        if not line.startswith(INDENT):
            break
        collected.append(line[len(INDENT):])

    value = b"\n".join(collected).rstrip(b"\n")
    if not value.strip():
        raise SpecError(f"{label}: description 內容為空")
    return value.decode("utf-8")


def compose_description(entry: dict) -> str:
    """index.json 的兩個欄位合成 frontmatter 的 description，格式只在這裡定義。"""
    for field in ("description", "triggers"):
        if TRIGGER_LABEL in entry[field]:
            raise SpecError(f"{entry['name']}: index.json 的 {field} 不能含「{TRIGGER_LABEL}」")
    # 說明結尾的句號移到觸發詞後面，總長才不會比舊格式多
    capability = entry["description"].removesuffix(FULL_STOP)
    return f"{TRIGGER_LABEL}{entry['triggers']}{FULL_STOP} {capability}"


def read_index(repo: str) -> list[dict]:
    """讀 index.json 並驗證 name / path 唯一——重複會靜默重複計費。"""
    with open(os.path.join(repo, INDEX_FILE), "rb") as handle:
        payload = json.loads(handle.read().decode("utf-8"))
    skills = payload.get("skills")
    if not isinstance(skills, list) or not skills:
        raise SpecError(f"{INDEX_FILE}: 未讀到任何 skill")
    for field in ("name", "path"):
        values = [entry[field] for entry in skills]
        duplicates = sorted({v for v in values if values.count(v) > 1})
        if duplicates:
            raise SpecError(f"{INDEX_FILE}: {field} 重複 {duplicates}")
    for entry in skills:
        if "description_waiver" not in entry:
            continue
        error = waiver_error(entry.get("name", "?"), entry["description_waiver"])
        if error:
            raise SpecError(error)
    return skills


def collect_skills(repo: str) -> list[dict]:
    """每個 skill 的 description / body byte 數,一律 raw bytes。"""
    rows = []
    for entry in read_index(repo):
        with open(os.path.join(repo, entry["path"]), "rb") as handle:
            data = handle.read()
        frontmatter, body = split_frontmatter(data, entry["path"])
        description = extract_description(frontmatter, entry["path"])
        rows.append({
            "name": entry["name"],
            "path": entry["path"],
            "description_waiver": entry.get("description_waiver"),
            "description_bytes": len(description.encode("utf-8")),
            "body_bytes": len(body),
        })
    return rows
