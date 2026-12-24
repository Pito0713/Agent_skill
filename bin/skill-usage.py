#!/usr/bin/env python3
"""Skill usage scanner — read-only, writes nothing but stdout.

Mines Claude Code transcripts and Codex rollouts for evidence that a skill was
used. Extraction lives in lib_skill_usage.py; the kinds of evidence, and why they are
never merged into one number, in lib_skill_tally.py. Design and known biases: see
plans/skill-usage-and-self-correction.md
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import skill_ledger
from lib_skill_tally import EVIDENCE, aggregate, log_times
from lib_skill_usage import ScanStats, iter_claude_events, iter_codex_events, load_index

CODEX_COLUMNS = ("read", "edit", "unknown")  # `typed` and `inv` only exist in Claude logs


def redact(text: str) -> str:
    """Personal absolute paths must not leave this scanner verbatim.

    Output gets pasted into reviews and (in later phases) committed to a public
    repository, where hooks/pre-commit-audit.sh would rightly reject them.
    """
    return text.replace(str(Path.home()), "~")


def compressed_warnings(times: list[datetime], covered: dict | None) -> list[str]:
    if not times:
        return []
    notes = [f"{len(times)} compressed Codex log(s), last active {times[0].date()} to {times[-1].date()}, "
             "could not be read. Counts are minimums, and `-` does not mean zero"]
    never_recorded = skill_ledger.unread_logs(times, covered)
    if never_recorded:
        notes.append(f"{len(never_recorded)} of them were never recorded in the usage ledger, so last-known may be "
                     "too old. Fix: plans/skill-usage-ledger.md, section 7")
    return notes


def load_ledger(path: Path, stats: ScanStats) -> dict:
    try:
        return skill_ledger.load(path)
    except (OSError, ValueError) as error:
        stats.warnings.append(f"usage ledger unreadable, so last-known only shows this scan: {redact(str(error))}")
        return {"coverage": {}, "skills": {}}


def unproven_columns(has_claude_logs: bool, can_read_all_codex_logs: bool) -> set[str]:
    """Columns where 0 may only mean that some logs could not be read."""
    if not has_claude_logs:
        return set(EVIDENCE)  # Claude logs feed every column
    return set() if can_read_all_codex_logs else set(CODEX_COLUMNS)


def build_rows(entries: list[dict], tallies: dict, ledger: dict, unproven: set[str]) -> list[dict]:
    rows = []
    for entry in entries:
        bucket = tallies["skills"].get(entry["name"]) or {"sessions": {}, "last": {}, "harnesses": ()}
        row = {"name": entry["name"], "lifecycle": entry.get("lifecycle") or ""}
        for column, keys in EVIDENCE.items():
            count = len(set().union(*(bucket["sessions"].get(key, ()) for key in keys)))
            row[column] = None if not count and column in unproven else count
        last = max((m for key, m in bucket["last"].items() if key not in EVIDENCE["edit"]), default=None)
        row["last_usage"] = last.date().isoformat() if last else ""
        row["last_known"] = skill_ledger.last_known(ledger["skills"].get(entry["name"], {}))
        row["harnesses"] = ",".join(sorted(bucket["harnesses"]))
        rows.append(row)
    weight = lambda row: ((row["typed"] or 0) + (row["inv"] or 0)) * 3 + (row["read"] or 0)
    rows.sort(key=lambda row: (-weight(row), row["name"]))
    return rows


def describe_ledger(coverage: dict) -> str:
    spans = [f"{harness.capitalize()} {covered['since']} to {covered['until'][:10]}"
             for harness, covered in sorted(coverage.items())]
    return "recorded " + ", ".join(spans) if spans else "none yet; run python3 bin/skill_ledger.py"


def render_table(rows: list[dict], tallies: dict, stats: ScanStats, ledger: dict, window: str) -> str:
    lines = [f"# Skill usage — window: {window} (UTC)", ""]
    header = (f"{'skill':<28}{'typed':>6}{'inv':>5}{'read':>6}{'edit':>6}{'?':>4}  "
              f"{'last-usage':<12}{'harness':<14}{'lifecycle':<20}last-known")
    lines += [header, "-" * len(header)]
    for row in rows:
        typed, inv, read, edit, unknown = ("-" if row[column] is None else row[column] for column in EVIDENCE)
        lines.append((
            f"{row['name']:<28}{typed:>6}{inv:>5}{read:>6}{edit:>6}{unknown:>4}  "
            f"{row['last_usage']:<12}{row['harnesses']:<14}{row['lifecycle']:<20}{row['last_known']}"
        ).rstrip())
    unresolved = tallies["unresolved"]
    lines += ["", f"## unresolved — not in skills/index.json ({len(unresolved)})"]
    for label, sessions in sorted(unresolved.items(), key=lambda item: -len(item[1]))[:15]:
        lines.append(f"  {len(sessions):>3}  {redact(label)}")
    lines += [
        "",
        "## coverage",
        "  typed = `/name` sent by the user (explicit choice)",
        "  inv   = Claude `Skill` tool call (explicit choice)",
        "  read  = SKILL.md read; may be a dependency read, not a choice",
        "  edit  = SKILL.md written to; maintenance, not usage",
        "  ?     = read whose workdir is missing or inside this repo, or `/name` sent by a program —",
        "          deliberately unclassified",
        "  counts are distinct sessions, not raw hits",
        "  last-usage = newest use in this window; last-known = newest use in the ledger or this window",
        f"  usage ledger: {describe_ledger(ledger['coverage'])}",
        "  NOT covered: agy (Antigravity), whose conversations are sqlite blobs; SKILL.md read by Claude",
        "  through a shell command; Claude transcripts already deleted (kept 30 days by default)",
    ]
    if stats.broken_lines:
        lines.append(f"  skipped {stats.broken_lines} unparsable line(s)")
    for note in stats.warnings:
        lines.append(f"  WARNING: {note}")
    return "\n".join(lines)


def main() -> int:
    default_repo = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description="Read-only skill usage scanner.")
    parser.add_argument("--repo", type=Path, default=default_repo)
    parser.add_argument("--claude-root", type=Path, default=Path.home() / ".claude/projects")
    parser.add_argument("--codex-root", type=Path, default=Path.home() / ".codex/sessions")
    parser.add_argument("--ledger", type=Path, default=skill_ledger.default_path())
    parser.add_argument("--days", type=int, default=30, help="0 means the whole history")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    arguments = parser.parse_args()

    repository = arguments.repo.resolve()
    entries, directories = load_index(repository)
    names = {entry["name"] for entry in entries}
    stats = ScanStats()
    cutoff = datetime.now(timezone.utc) - timedelta(days=arguments.days) if arguments.days else None

    events = list(iter_claude_events(arguments.claude_root, names, directories, stats))
    events += list(iter_codex_events(arguments.codex_root, directories, stats))
    tallies = aggregate(events, repository, cutoff)
    compressed = [t for t in log_times(arguments.codex_root, "*.jsonl.zst") if not cutoff or t >= cutoff]
    ledger = load_ledger(arguments.ledger, stats)
    stats.warnings += compressed_warnings(compressed, ledger["coverage"].get("codex"))
    skill_ledger.merge_dates(ledger["skills"], tallies["skills"])  # in memory only: this scanner never writes
    unproven = unproven_columns(arguments.claude_root.is_dir(), arguments.codex_root.is_dir() and not compressed)
    rows = build_rows(entries, tallies, ledger, unproven)
    window = f"last {arguments.days}d" if arguments.days else "all history"

    if arguments.json:
        payload = {
            "window": window,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "skills": rows,
            "unresolved": {redact(k): len(v) for k, v in tallies["unresolved"].items()},
            "skipped_lines": stats.broken_lines,
            "ledger_coverage": ledger["coverage"],
            "warnings": stats.warnings,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_table(rows, tallies, stats, ledger, window))

    if not arguments.claude_root.is_dir() and not arguments.codex_root.is_dir():
        print("ERROR: neither transcript root exists; nothing was scanned", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
