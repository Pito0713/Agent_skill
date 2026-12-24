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

from lib_skill_tally import EVIDENCE, aggregate, log_times
from lib_skill_usage import ScanStats, iter_claude_events, iter_codex_events, load_index

CODEX_COLUMNS = ("read", "edit", "unknown")  # `typed` and `inv` only exist in Claude logs


def redact(text: str) -> str:
    """Personal absolute paths must not leave this scanner verbatim.

    Output gets pasted into reviews and (in later phases) committed to a public
    repository, where hooks/pre-commit-audit.sh would rightly reject them.
    """
    return text.replace(str(Path.home()), "~")


def compressed_warning(times: list[datetime]) -> str:
    return (f"{len(times)} compressed Codex log(s), last active {times[0].date()} to {times[-1].date()}, "
            "could not be read. Counts are minimums, and `-` does not mean zero")


def build_rows(entries: list[dict], tallies: dict, has_unread_logs: bool) -> list[dict]:
    rows = []
    for entry in entries:
        bucket = tallies["skills"].get(entry["name"]) or {"sessions": {}, "last": {}, "harnesses": ()}
        row = {"name": entry["name"], "lifecycle": entry.get("lifecycle") or ""}
        for column, keys in EVIDENCE.items():
            count = len(set().union(*(bucket["sessions"].get(key, ()) for key in keys)))
            is_unproven_zero = not count and has_unread_logs and column in CODEX_COLUMNS
            row[column] = None if is_unproven_zero else count
        last = max((m for key, m in bucket["last"].items() if key not in EVIDENCE["edit"]), default=None)
        row["last_usage"] = last.date().isoformat() if last else ""
        row["harnesses"] = ",".join(sorted(bucket["harnesses"]))
        rows.append(row)
    rows.sort(key=lambda row: (-((row["typed"] + row["inv"]) * 3 + (row["read"] or 0)), row["name"]))
    return rows


def render_table(rows: list[dict], tallies: dict, stats: ScanStats, window: str) -> str:
    lines = [f"# Skill usage — window: {window} (UTC)", ""]
    header = (f"{'skill':<28}{'typed':>6}{'inv':>5}{'read':>6}{'edit':>6}{'?':>4}  "
              f"{'last-usage':<12}{'harness':<14}lifecycle")
    lines += [header, "-" * len(header)]
    for row in rows:
        typed, inv, read, edit, unknown = ("-" if row[column] is None else row[column] for column in EVIDENCE)
        lines.append(
            f"{row['name']:<28}{typed:>6}{inv:>5}{read:>6}{edit:>6}{unknown:>4}  "
            f"{row['last_usage']:<12}{row['harnesses']:<14}{row['lifecycle']}"
        )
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
    if compressed:
        stats.warnings.append(compressed_warning(compressed))
    rows = build_rows(entries, tallies, has_unread_logs=bool(compressed))
    window = f"last {arguments.days}d" if arguments.days else "all history"

    if arguments.json:
        payload = {
            "window": window,
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "skills": rows,
            "unresolved": {redact(k): len(v) for k, v in tallies["unresolved"].items()},
            "skipped_lines": stats.broken_lines,
            "warnings": stats.warnings,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(render_table(rows, tallies, stats, window))

    if not arguments.claude_root.is_dir() and not arguments.codex_root.is_dir():
        print("ERROR: neither transcript root exists; nothing was scanned", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
