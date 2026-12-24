"""What the events from lib_skill_usage.py prove about each skill.

Four kinds of evidence are deliberately never merged into one number:

  typed `/name` sent by the user    — the user explicitly chose this skill
  inv   Claude `Skill` tool call    — the model explicitly chose this skill
  read  SKILL.md opened for reading — may be a dependency read, not a choice
  edit  SKILL.md written to         — maintaining the skill, not using it

Anything that cannot be attributed stays `unknown` (printed as `?`). The reasons are
in plans/skill-usage-and-self-correction.md
"""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from lib_skill_usage import Event

# Output column -> the `kind:scope` buckets it counts.
EVIDENCE = {
    "typed": ("typed:usage",),
    "inv": ("invocation:usage",),
    "read": ("read:usage",),
    "edit": ("edit:maintenance",),
    "unknown": ("read:unknown", "typed:unknown"),
}


def log_times(root: Path, pattern: str) -> list[datetime]:
    """When each matching log was last active. Codex keeps the mtime when it compresses one."""
    times = []
    for path in root.rglob(pattern):
        try:
            times.append(datetime.fromtimestamp(path.stat().st_mtime, timezone.utc))
        except FileNotFoundError:
            continue  # compressed or cleaned up while we were listing; the next scan sees the result
    return sorted(times)


def classify_scope(event: Event, repository: Path) -> str:
    """usage / maintenance / unknown — never guess when the evidence is missing."""
    if event.kind == "edit":
        return "maintenance"
    if event.kind == "typed":
        return "usage" if event.by_user else "unknown"
    if event.kind == "invocation":
        return "usage"  # an explicit choice counts even inside this repository
    if not event.workdir:
        return "unknown"
    try:
        inside_repo = Path(event.workdir).expanduser().resolve().is_relative_to(repository)
    except OSError:
        return "unknown"
    # A read inside this repo may be authoring or genuine use; refuse to decide.
    return "unknown" if inside_repo else "usage"


def aggregate(events, repository: Path, cutoff: datetime | None) -> dict:
    """Sessions and latest moment per skill, both keyed by `kind:scope` so kinds stay apart."""
    buckets: dict[str, dict] = defaultdict(
        lambda: {"sessions": defaultdict(set), "harnesses": set(), "last": {}}
    )
    unresolved: dict[str, set] = defaultdict(set)
    seen_calls: set[tuple] = set()
    for event in events:
        fingerprint = (event.harness, event.call_id, event.label, event.kind)
        if event.call_id and fingerprint in seen_calls:
            continue  # transcript replay, sidechain copy or forked session
        seen_calls.add(fingerprint)
        if cutoff and event.moment and event.moment < cutoff:
            continue
        scope = classify_scope(event, repository)
        if event.skill is None:
            unresolved[event.label].add(event.session_id)
            continue
        bucket, key = buckets[event.skill], f"{event.kind}:{scope}"
        bucket["sessions"][key].add(event.session_id)
        bucket["harnesses"].add(event.harness)
        if event.moment:
            bucket["last"][key] = max(event.moment, bucket["last"].get(key, event.moment))
    return {"skills": buckets, "unresolved": unresolved}
