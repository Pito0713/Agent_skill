"""Aggregate comparable daily observations, with explicit coverage and no guessed labels."""
import json
import re
from collections import Counter

TOKEN_FIELDS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")


def usage_counts(raw: object) -> dict:
    if not isinstance(raw, dict):
        return {}
    return {k: v for k, v in raw.items() if k in TOKEN_FIELDS and type(v) is int and 0 <= v < 10**12}


def unpack_review(output: str) -> tuple[str, dict]:
    """Support Claude JSON and pre-existing plaintext wrappers."""
    usage = {}
    if output.lstrip().startswith("{"):
        envelope = json.loads(output)
        if envelope.get("is_error") is not False or not isinstance(envelope.get("result"), str):
            raise ValueError("Claude 未完成或 result 格式錯誤")
        usage = usage_counts(envelope.get("usage"))
        output = envelope["result"].strip()
        output.encode("utf-8")
    if not output or "B 層審查完成" not in output.splitlines()[-1]:
        raise ValueError("輸出不完整（缺完成行）")
    return output.replace("<!--", "&lt;!--"), usage


def startup_bytes(snapshot: dict) -> int:
    entry = snapshot["checks"].get("A6", {})
    summary = entry.get("summary")
    if entry.get("status") not in ("ok", "warn") or not isinstance(summary, str):
        return -1
    match = re.fullmatch(r"固定開場成本 (\d{1,12}) / \d+ bytes.*", summary)
    return int(match[1]) if match else -1


def issue_metrics(window: list[dict]) -> dict:
    occurrences: Counter = Counter()
    decisions = {}
    reopened = 0
    for report in window:
        for code, issue in report.get("issues", {}).items():
            if issue["last"] == report["date"] and issue["state"] in ("new", "open", "reopened", "uncertain"):
                occurrences[code] += 1
                reopened += int(issue["state"] == "reopened")
            if issue.get("verdict") in ("confirmed", "false_positive"):
                decisions[code, issue["last"]] = issue["verdict"]
    labels = [v for (code, date), v in decisions.items() if date >= window[0]["date"]]
    return dict(distinct=len(occurrences), repeated=sum(v >= 2 for v in occurrences.values()),
                reopened=reopened, adjudicated=len(labels), false_positives=labels.count("false_positive"),
                tracked_days=sum(r.get("version") == 2 for r in window))


def trends(reports: list[dict], current: dict, skipped: int = 0) -> dict:
    window = reports[-25:] + [current]
    budgets = [value for report in window if (value := startup_bytes(report)) >= 0]
    usage = [usage_counts(report.get("usage")) for report in window]
    tokens = {key: [u[key] for u in usage if key in u] for key in TOKEN_FIELDS}
    return dict(skipped=skipped, days=len(window), since=window[0]["date"], **issue_metrics(window),
                startup_samples=len(budgets), startup_now=startup_bytes(current),
                startup_delta=budgets[-1] - budgets[0] if len(budgets) >= 2 and startup_bytes(current) >= 0 else None,
                tokens={k: {"total": sum(v), "samples": len(v)} for k, v in tokens.items() if v})


def trend_section(metrics: dict) -> str:
    if metrics["days"] == 1 and not metrics["tokens"] and not metrics["skipped"]:
        return ""
    total, wrong = metrics["adjudicated"], metrics["false_positives"]
    rate = f"{wrong}/{total}（{wrong / total:.1%}）" if total else "無裁決資料"
    delta = metrics["startup_delta"]
    change = f"{delta:+d} bytes" if delta is not None else "無可比較資料"
    labels = ("輸入", "輸出", "快取寫入", "快取讀取")
    used = metrics["tokens"]
    tokens = "、".join(f"{name} {used[k]['total']}（{used[k]['samples']} 份）"
                      for k, name in zip(TOKEN_FIELDS, labels) if k in used)
    excluded = f" · 略過 {metrics['skipped']} 份損壞報告" if metrics["skipped"] else ""
    tracked = (f"有 ID 的報告 {metrics['tracked_days']} 份，{metrics['distinct']} 個問題中"
               f" {metrics['repeated']} 個跨日重複，復發 {metrics['reopened']} 次。"
               if metrics["tracked_days"] else "舊版報告無問題 ID，無法統計重複和復發。")
    return (f"\n\n## 近期趨勢（自 {metrics['since']}，{metrics['days']} 份報告）{excluded}"
            f"\n- {tracked}"
            f"\n- 人工判定誤報率 {rate}。"
            f"\n- 固定開場成本首末差 {change}（{metrics['startup_samples']} 筆）。"
            f"\n- B 層累計 token 用量 {tokens or '無資料'}。")
