"""Generate and replay data-only regression cases against a daily health snapshot."""
import argparse
import sys
import unittest
from pathlib import Path

from skill_health_history import read_snapshot

ACTIONS = {
    "A1": "照 validate-skill-index.py 列出的每一行修正，再重跑一次。",
    "A2": "縮短超限索引，將細節移入按需載入的文件。",
    "A3": "比對全域連結目標和正本，確認目標存在。",
    "A4": "核對兩份索引的同名段落，再比對逐字差異。",
    "A5": "核對路由與檔案實際位置，修正失效引用。",
    "A6": "先檢查常駐內容增量和過期 waiver，再跑 token-budget.sh --strict。",
    "A7": "修正下游失效的連結、# @ 假註解、hook 路徑或過大的常駐載入，重跑 scan-downstream.sh。",
    "A8": "按職責拆出超限檔案的獨立模組，再跑原測試。",
    "A9": "核對引用相對於 repo 或 skill 的位置，再檢查檔案是否存在。",
    "A11": "對照觸發詞正反例與分流提示，核對預期的 skill。",
    "A12": "檢查依賴與呼叫位置，再用暫存專案實跑相關入口。",
    "A13": "照 plans/skill-usage-ledger.md §7 補登；紀錄檔損壞時先備份再修，不可直接刪除。",
    "B1": "將歧義問法和預期 skill 補入 A11 正反例，再人工複核。",
    "B2": "核對教訓對應的實作與呼叫點，補上可重現的測試並登記裁決。",
}


def generate(snapshot: dict) -> dict:
    """One assertion per issue. Never interpolate model text into executable source."""
    cases = {}
    for code, item in snapshot["issues"].items():
        check = code.split("-")[0]
        rule = "review" if check.startswith("B") else "absence"
        cases[code] = {"check": check, "rule": rule, "expected": "absent",
                       "action": ACTIONS.get(check, "核對此項檢查及對應測試。")}
    return cases


def evaluate(snapshot: dict, code: str, case: dict) -> str:
    item = snapshot["issues"][code]
    active = item["last"] == snapshot["date"] and item["state"] in ("new", "open", "reopened", "uncertain")
    check = case["check"]
    if item.get("verdict") == "false_positive":
        return "excluded"
    if case["rule"] == "review":
        if item["state"] in ("closed", "resolved"):
            if item.get("verdict") == "resolved" or snapshot.get("review") == "ok":
                return "pass"
            return "unknown"
        if active and item.get("verdict") == "confirmed":
            return "fail"
        return "manual"
    entry = snapshot["checks"].get(check, {})
    if entry.get("status") not in ("ok", "warn", "fail") or str(entry.get("summary")).startswith("略過"):
        return "unknown"
    if active:
        return "fail"
    if item["state"] not in ("closed", "resolved"):
        return "unknown"
    return "pass"


def record_cases(snapshot: dict) -> str:
    cases = generate(snapshot)
    snapshot["regressions"] = cases
    if not cases:
        return ""
    counts = dict.fromkeys(("pass", "fail", "unknown", "manual", "excluded"), 0)
    actions = {}
    for code, case in cases.items():
        result = evaluate(snapshot, code, case)
        case["result"] = result
        counts[result] += 1
        if result in ("manual", "fail", "unknown"):
            actions.setdefault(case["action"], []).append(code)
    lines = ["", "", "## 回歸檢查與改善建議",
             f"通過 {counts['pass']} · 失敗 {counts['fail']} · 未驗證 {counts['unknown']}"
             f" · 待人工複核 {counts['manual']} · 已判誤報 {counts['excluded']}"]
    lines.extend(f"- {'、'.join(ids)}　{action}" for action, ids in actions.items())
    return "\n".join(lines)


def regression_suite(snapshot: dict) -> unittest.TestSuite:
    suite = unittest.TestSuite()
    for code, case in generate(snapshot).items():
        def check(identifier: str = code, test: dict = case) -> None:
            status = evaluate(snapshot, identifier, test)
            if status in ("unknown", "manual", "excluded"):
                raise unittest.SkipTest(status)
            if status != "pass":
                raise AssertionError(test["action"])

        suite.addTest(unittest.FunctionTestCase(check, description=code))
    return suite


def exit_status(snapshot: dict, result: unittest.TestResult) -> int:
    if not result.wasSuccessful():
        return 1
    checks = snapshot["checks"]
    if snapshot.get("review") == "crash" or not checks:
        return 2
    if any(entry["status"] == "crash" or str(entry.get("summary")).startswith("略過")
           for entry in checks.values()):
        return 2
    if any(reason != "excluded" for _, reason in result.skipped):
        return 2
    for name, entry in checks.items():
        if entry["status"] == "ok":
            continue
        if not any(code.startswith(name + "-") and issue["last"] == snapshot["date"]
                   for code, issue in snapshot["issues"].items()):
            return 2
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    try:
        snapshot = read_snapshot(args.report)
        if snapshot["version"] != 2:
            raise ValueError("舊報告無問題 ID")
    except (OSError, ValueError, RecursionError) as error:
        sys.stderr.write(f"無法驗證：{error}\n")
        return 2
    result = unittest.TextTestRunner(verbosity=2).run(regression_suite(snapshot))
    status = exit_status(snapshot, result)
    if status == 2:
        sys.stderr.write("仍有未驗證項目或待人工複核的問題。\n")
    return status


if __name__ == "__main__":
    sys.exit(main())
