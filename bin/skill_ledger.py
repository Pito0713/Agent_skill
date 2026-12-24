#!/usr/bin/env python3
"""記下每份 skill 最後一次被使用的日期，因為對話紀錄會消失。

Claude 的對話檔預設 30 天後刪除，Codex 的閒置約 7 天後壓縮成這裡讀不了的 .zst。體檢（週二、五）每次
把看到的日期併進同一個檔案，日期只會往後推。理由見 memory/project-context.md ADR-043，
補登步驟見 plans/skill-usage-ledger.md §7。

stdout 首行是摘要。exit 0 = 正常、10 = 有紀錄沒被計入、其他 = 執行失敗（與體檢的檢查函式相同）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from lib_skill_tally import EVIDENCE, aggregate, log_times
from lib_skill_usage import ScanStats, iter_claude_events, iter_codex_events, load_index
from skill_health_report import write_atomically

# 預設保留 30 天（https://code.claude.com/docs/en/claude-directory），少算 1 天避開當天已刪除的部分
CLAUDE_KEEPS = timedelta(days=29)
# 算得上使用的證據，由強到弱。edit 是維護，不記
KINDS = ("typed", "inv", "read", "unknown")


def default_path() -> Path:
    folder = os.environ.get("SKILL_HEALTH_REPORT_DIR") or Path.home() / ".agent-reports/skill-health"
    return Path(folder) / "skill-last-used.json"


def load(path: Path) -> dict:
    """內容不對就報錯。當成空的重寫，會弄丟已消失的對話留下的日期。"""
    if not path.exists():
        return {"version": 1, "coverage": {}, "skills": {}}
    ledger = json.loads(path.read_text(encoding="utf-8"))
    is_valid = isinstance(ledger, dict) and ledger.get("version") == 1 and all(
        isinstance(ledger.get(key), dict) for key in ("coverage", "skills"))
    if not is_valid:
        raise ValueError("格式或版本不符")
    return ledger


def last_known(dates: dict) -> str:
    """最後一次確定的使用與證據種類；無法歸類的讀取（?）較新時另外列出，不讓它蓋掉前者。"""
    known = {kind: dates[kind] for kind in KINDS if kind in dates and kind != "unknown"}
    latest = max(known.values(), default="")
    parts = [f"{latest} {next(kind for kind in known if known[kind] == latest)}"] if known else []
    if dates.get("unknown", "") > latest:
        parts.append(f"{dates['unknown']} ?")
    return ", ".join(parts)


def merge_dates(skills: dict, tallies: dict) -> None:
    """每種證據各記一個日期，只會往後推。"""
    for name, bucket in tallies.items():
        for kind in KINDS:
            seen = [bucket["last"][key].date().isoformat() for key in EVIDENCE[kind] if key in bucket["last"]]
            if seen:
                dates = skills.setdefault(name, {})
                dates[kind] = max(*seen, dates.get(kind, ""))


def unread_logs(compressed: list[datetime], covered: dict | None) -> list[datetime]:
    """壓縮之前從來沒被掃到的紀錄。"""
    if not covered:
        return compressed
    since, until = date.fromisoformat(covered["since"]), datetime.fromisoformat(covered["until"])
    return [moment for moment in compressed if moment.date() < since or moment > until]


def extend_coverage(covered: dict | None, complete_from: date, now: datetime) -> dict:
    """complete_from 起的紀錄這次都讀得到。接得上上次掃描就沿用較早的起點，接不上就重新起算。"""
    if covered and complete_from <= datetime.fromisoformat(covered["until"]).date():
        complete_from = min(complete_from, date.fromisoformat(covered["since"]))
    return {"since": complete_from.isoformat(), "until": now.isoformat(timespec="seconds")}


def update_coverage(coverage: dict, roots: dict[str, Path], now: datetime) -> list[str]:
    """更新兩邊的涵蓋期間，回傳要讓使用者知道的問題。"""
    problems = [f"找不到 {name} 紀錄資料夾" for name, root in roots.items() if not root.is_dir()]
    if roots["Claude"].is_dir():
        coverage["claude"] = extend_coverage(coverage.get("claude"), (now - CLAUDE_KEEPS).date(), now)
    if roots["Codex"].is_dir():
        compressed = log_times(roots["Codex"], "*.jsonl.zst")
        missed = unread_logs(compressed, coverage.get("codex"))
        oldest = min(compressed + log_times(roots["Codex"], "*.jsonl"), default=now).date()
        complete_from = missed[-1].date() + timedelta(days=1) if missed else oldest
        coverage["codex"] = extend_coverage(coverage.get("codex"), complete_from, now)
        if missed:
            problems.append(f"{len(missed)} 份 Codex 紀錄沒有計入（{missed[0].date()} 至 {missed[-1].date()}），"
                            "補登步驟見 plans/skill-usage-ledger.md §7")
    return problems


def describe(ledger: dict, names: list[str]) -> list[str]:
    unknown = [name for name in names if not ledger["skills"].get(name)]
    spans = "、".join(f"{key.capitalize()} {covered['since']} 至 {covered['until'][:10]}"
                     for key, covered in sorted(ledger["coverage"].items()))
    lines = [f"{len(names)} 份 skill 有 {len(names) - len(unknown)} 份有最後使用日（{spans}）"]
    return lines + (["沒有任何紀錄：" + "、".join(unknown)] if unknown else [])


def main() -> int:
    parser = argparse.ArgumentParser(description="把這次看到的使用日期併進紀錄檔。")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--claude-root", type=Path, default=Path.home() / ".claude/projects")
    parser.add_argument("--codex-root", type=Path, default=Path.home() / ".codex/sessions")
    parser.add_argument("--ledger", type=Path, default=default_path())
    arguments = parser.parse_args()

    now = datetime.now(timezone.utc)  # 掃描前取：掃描途中才寫入的內容算下一次的
    try:
        ledger = load(arguments.ledger)
    except (OSError, ValueError) as error:
        print(f"紀錄檔讀不了，沒有更動它：{error}", file=sys.stderr)
        return 1
    repository, stats = arguments.repo.resolve(), ScanStats()
    entries, directories = load_index(repository)
    names = [entry["name"] for entry in entries]
    events = [*iter_claude_events(arguments.claude_root, set(names), directories, stats),
              *iter_codex_events(arguments.codex_root, directories, stats)]
    merge_dates(ledger["skills"], aggregate(events, repository, None)["skills"])
    problems = update_coverage(
        ledger["coverage"], {"Claude": arguments.claude_root, "Codex": arguments.codex_root}, now)
    if stats.broken_lines:
        problems.append(f"{stats.broken_lines} 行紀錄讀不了，裡面的使用沒有計入")

    arguments.ledger.parent.mkdir(parents=True, exist_ok=True)
    write_atomically(str(arguments.ledger), json.dumps(ledger, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    print("\n".join((["；".join(problems)] if problems else []) + describe(ledger, names)))
    return 10 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
