"""Versioned daily reports. A missing observation is not a resolution."""
import datetime
import hashlib
import json
import re
from pathlib import Path

COMMENT = re.compile(r"<!-- skill-health-json: (.*) -->")
IDENTIFIER = re.compile(r"(?:A[1-9]\d*|B[12])-[0-9a-f]{16}")
LABELS = {"uncertain": "本次發現（歷史中斷）", "new": "新增", "open": "持續", "resolved": "已解決", "reopened": "再次發生",
          "unknown": "未複查", "closed": "歷史已解決"}


def read_snapshot(path: Path) -> dict:
    if path.is_symlink() or not path.is_file():
        raise ValueError("報告須為一般檔案")
    lines = path.read_text(encoding="utf-8").rstrip().split("\n")
    match = COMMENT.fullmatch(lines[-1]) if lines else None
    if not match:
        raise ValueError("缺少機器可讀結果，無法比對")
    data = json.loads(match[1])
    json.dumps(data, ensure_ascii=False, allow_nan=False).encode("utf-8")
    if not isinstance(data, dict) or type(data.get("version")) is not int or data["version"] not in (1, 2):
        raise ValueError("未知報告版本")
    if data.get("date") != path.stem or not isinstance(data.get("checks"), dict):
        raise ValueError("日期或 checks 無效")
    for entry in data["checks"].values():
        if not isinstance(entry, dict) or entry.get("status") not in ("ok", "warn", "fail", "crash"):
            raise ValueError("檢查狀態無效")
    if data["version"] == 1:
        return {k: data[k] for k in ("date", "version", "checks")}
    issues = data.get("issues")
    if not isinstance(issues, dict):
        raise ValueError("問題清單無效")
    for code, issue in issues.items():
        if not IDENTIFIER.fullmatch(code) or not isinstance(issue, dict):
            raise ValueError("問題 ID 無效")
        if issue.get("state") not in tuple(LABELS) or not isinstance(issue.get("title"), str):
            raise ValueError("問題內容無效")
        if not isinstance(issue.get("last"), str) or not isinstance(issue.get("first"), str):
            raise ValueError("問題日期無效")
        if issue.get("verdict") not in (None, "confirmed", "false_positive", "resolved"):
            raise ValueError("未知裁決")
        first, last = issue["first"], issue["last"]
        active = issue["state"] in ("new", "open", "reopened", "uncertain")
        if active != (last == path.stem):
            raise ValueError("問題狀態與日期不一致")
        if not (canonical_date(first) <= canonical_date(last) <= path.stem):
            raise ValueError("問題日期順序錯誤")
        if not isinstance(issue.get("key"), str) or issue_id(code.split("-")[0], issue["key"]) != code:
            raise ValueError("問題 ID 與鍵不符")
    return data


def canonical_date(value: str) -> str:
    if not isinstance(value, str) or datetime.date.fromisoformat(value).isoformat() != value:
        raise ValueError("日期必須是 YYYY-MM-DD")
    return value


def has_gap(reports: list[dict], errors: list[str]) -> bool:
    return bool(errors and (not reports or errors[-1][:10] > reports[-1]["date"]))


def history(directory: str, date: str) -> tuple[list[dict], list[str]]:
    reports, errors = [], []
    for path in sorted(Path(directory).glob("????-??-??.md")):
        if path.stem >= date or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", path.stem):
            continue
        try:
            datetime.date.fromisoformat(path.stem)
            reports.append(read_snapshot(path))
        except (ValueError, OSError, RecursionError) as error:
            errors.append(f"{path.name} 損壞（{error}）")
    return reports, errors


def issue_id(check: str, key: str) -> str:
    return check + "-" + hashlib.sha256(key.encode()).hexdigest()[:16]


def observations(results: dict, review: dict) -> tuple[dict, set[str]]:
    seen, covered = {}, set()
    for check, entry in results.items():
        summary = entry["summary"]
        if entry["status"] == "crash" or summary.startswith("略過"):
            continue
        covered.add(check)
        if entry["status"] == "ok":
            continue
        if check in ("A2", "A3"):
            for title in filter(None, summary.split("；")):
                key = title.split(" ")[0]
                seen[issue_id(check, key)] = {"title": title, "key": key}
        elif check in ("A5", "A7", "A8", "A9", "A11", "A12") and entry["detail"]:
            for line in entry["detail"]:
                key = re.sub(r"（\d+）$", "", line) if check in ("A7", "A8") else line
                if check == "A11":
                    key = line.partition(" 實得 ")[0]
                seen[issue_id(check, key)] = {"title": line, "key": key}
        else:
            seen[issue_id(check, check)] = {"title": summary, "key": check}
    if review["status"] == "ok":
        covered.add("B1")
        for item in review["items"]:
            seen[issue_id(item["section"], item["key"])] = item
    return seen, covered


def advance(previous: dict, observed: tuple, date: str, *, gap: bool = False) -> dict:
    seen, covered = observed
    state = {}
    if gap:
        covered = set()
    for code in sorted(previous.keys() | seen.keys()):
        old = previous.get(code)
        closed = old and old["state"] in ("resolved", "closed")
        if code in seen:
            status = "new" if not old else "reopened" if closed else "open"
            if gap:
                status = "uncertain"
            state[code] = dict(seen[code], state=status, last=date,
                               first=old["first"] if old else date)
        elif old:
            check = code.split("-")[0]
            status = "closed" if closed else "resolved" if check in covered else "unknown"
            state[code] = dict(old, state=status)
    return state


def apply_feedback(issues: dict, directory: str) -> list[str]:
    path = Path(directory) / "feedback.json"
    if not path.exists():
        return []
    try:
        if path.is_symlink() or not path.is_file():
            raise ValueError("非一般檔案")
        feedback = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(feedback, dict):
            raise ValueError("應為物件")
        for code, decision in feedback.items():
            if not IDENTIFIER.fullmatch(code) or not isinstance(decision, dict):
                raise ValueError("問題 ID 格式錯誤")
            if decision.get("verdict") not in ("confirmed", "false_positive", "resolved"):
                raise ValueError("裁決值錯誤")
            canonical_date(decision["last"])
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        return [f"feedback.json 無法採用（{error}）"]
    for code, item in issues.items():
        decision = feedback.get(code, {})
        if decision.get("last") != item["last"]:
            continue
        item["verdict"] = decision["verdict"]
        if item["state"] == "unknown" and decision["verdict"] in ("false_positive", "resolved"):
            item["state"] = "resolved"
    return []


def issue_section(issues: dict) -> str:
    rows = [f"- {LABELS[item['state']]} {code} · {item['title']}"
            for code, item in issues.items() if item["state"] != "closed"]
    return "\n\n## 問題追蹤\n" + "\n".join(rows) if rows else ""


def render_machine_json(snapshot: dict) -> str:
    payload = json.dumps(snapshot, ensure_ascii=False, allow_nan=False)
    return "<!-- skill-health-json: %s -->" % payload.replace("--", "\\u002d\\u002d")
