#!/usr/bin/env bash
# Fixture tests for bin/skill-usage.py.
#
# Fixtures are generated at runtime rather than committed: they must contain
# absolute paths to resolve against the index, and hooks/pre-commit-audit.sh
# (correctly) refuses to let personal absolute paths into this public repo.
set -euo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SCANNER="$REPO/bin/skill-usage.py"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

CLAUDE_ROOT="$WORK/claude/projects/proj"
CODEX_ROOT="$WORK/codex/sessions/2026/08/08"
mkdir -p "$CLAUDE_ROOT" "$CODEX_ROOT"

python3 - "$REPO" "$CLAUDE_ROOT" "$CODEX_ROOT" <<'PY'
import json, sys, pathlib

repo, claude_root, codex_root = (pathlib.Path(a) for a in sys.argv[1:4])
skill = lambda rel: str(repo / "skills" / rel / "SKILL.md")
home = str(pathlib.Path.home())


def assistant(session, call_id, tool, payload, cwd, sidechain=False):
    return {
        "type": "assistant", "sessionId": session, "cwd": cwd,
        "timestamp": "2026-08-08T06:00:00.000Z", "isSidechain": sidechain,
        "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": call_id, "name": tool, "input": payload}]},
    }


def prompt(session, record_id, text, entrypoint):
    return {"type": "user", "sessionId": session, "uuid": record_id, "cwd": f"{home}/WakaWaka",
            "timestamp": "2026-08-08T06:00:00.000Z", "entrypoint": entrypoint,
            "message": {"role": "user", "content": text}}


def slash(name):
    return (f"<command-message>{name}</command-message>\n<command-name>/{name}</command-name>\n"
            "<command-args></command-args>")


downstream = f"{home}/WakaWaka"
claude_lines = [
    # explicit invocation, plus a verbatim replay and a sidechain copy of it
    assistant("S1", "c1", "Skill", {"skill": "code-review"}, downstream),
    assistant("S1", "c1", "Skill", {"skill": "code-review"}, downstream),
    assistant("S1", "c1", "Skill", {"skill": "code-review"}, downstream, sidechain=True),
    # a plugin skill that cannot be mapped onto this repo's index
    assistant("S1", "c2", "Skill", {"skill": "anthropic-skills:coding-workflow"}, downstream),
    # dependency read from a downstream project, and an edit of a skill package
    assistant("S1", "c3", "Read", {"file_path": skill("engineering/debug-flow")}, downstream),
    assistant("S1", "c4", "Edit", {"file_path": skill("productivity/handoff")}, downstream),
    # this mechanism's own outputs name skills without using them
    assistant("S1", "c5", "Read", {"file_path": skill("productivity/skill-review")}, downstream),
    # prose that mentions a skill path but is not a tool call
    {"type": "user", "sessionId": "S1", "cwd": downstream,
     "timestamp": "2026-08-08T06:00:00.000Z",
     "message": {"role": "user", "content": f"看一下 {skill('engineering/new-feature')} 的 Skill"}},
    # the user typed /name (plus a replay of the same prompt): recorded as a prompt, not as a tool call
    prompt("S1", "t1", slash("cooking-flow"), "cli"),
    prompt("S1", "t1", slash("cooking-flow"), "cli"),
    # the other tag order, as built-in commands write it
    prompt("S1", "t2", "<command-name>/mentor-tech</command-name>\n<command-args></command-args>", "cli"),
    # sent by a program (claude -p), or of unknown origin: nobody can say the user chose it
    prompt("S1", "t3", slash("skill-health"), "sdk-cli"),
    prompt("S1", "t4", slash("security-review"), None),
    # built-in commands look the same but are not skills; quoting a command is not using it
    prompt("S1", "t5", slash("usage"), "cli"),
    prompt("S1", "t6", f"我剛剛輸入 {slash('new-feature')}", "cli"),
]
with (claude_root / "s1.jsonl").open("w", encoding="utf-8") as handle:
    for record in claude_lines:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    handle.write('{"type":"assistant","message":{\n')  # truncated line


def item(kind, call_id, name, args, timestamp="2026-08-08T06:00:00.000Z"):
    key = "input" if kind == "custom_tool_call" else "arguments"
    return {"type": "response_item", "timestamp": timestamp,
            "payload": {"type": kind, "call_id": call_id, "name": name, key: args}}


workdir = f"{home}/lake-ui-kit"
codex_lines = [
    {"type": "session_meta", "timestamp": "2026-08-08T06:00:00.000Z",
     "payload": {"session_id": "X1", "cwd": workdir}},
    # one command reading two different skills -> two events, not one
    item("function_call", "k1", "exec_command", json.dumps(
        {"cmd": f"sed -n '1,240p' {skill('engineering/code-review')} && "
                f"sed -n '1,240p' {skill('engineering/tech-lead-mode')}",
         "workdir": workdir})),
    # the other Codex tool schema must be recognised too
    item("custom_tool_call", "k2", "exec", json.dumps(
        {"cmd": f"cat {skill('engineering/debug')}", "workdir": workdir})),
    # scanning transcripts writes skill paths into transcripts: must not count
    item("function_call", "k3", "exec_command", json.dumps(
        {"cmd": f"grep -r SKILL.md {home}/.claude/projects && cat {skill('engineering/new-feature')}",
         "workdir": workdir})),
    # $HOME-prefixed paths: shell commands reach us verbatim, and the farm symlink
    # must still resolve back onto the canonical package
    item("function_call", "k6", "exec_command", json.dumps(
        {"cmd": "cat $HOME/.codex/skills/testing-strategy/SKILL.md && "
                "cat ${HOME}/.claude/skills/deploy-prep/SKILL.md",
         "workdir": workdir})),
    # a real patch against a skill package -> maintenance
    item("custom_tool_call", "k4", "apply_patch",
         f"*** Begin Patch\n*** Update File: {skill('productivity/version-log')}\n"
         f"@@\n-old line\n+new line\n*** End Patch"),
    # a patch against something else whose body quotes many skill paths:
    # those are content, not targets, and must not become edit events
    item("custom_tool_call", "k5", "apply_patch",
         f"*** Begin Patch\n*** Update File: {home}/WakaWaka/AGENTS.md\n@@\n"
         f"+載入 {skill('learning/mentor-neuro')}\n"
         f"+載入 {skill('learning/mentor-science')}\n*** End Patch"),
    {"type": "response_item", "timestamp": "2026-08-08T06:00:00.000Z",
     "payload": {"type": "message", "role": "assistant",
                 "content": [{"type": "output_text", "text": f"我讀了 {skill('engineering/documentation')}"}]}},
]
with (codex_root / "rollout-a.jsonl").open("w", encoding="utf-8") as handle:
    for record in codex_lines:
        handle.write(json.dumps(record, ensure_ascii=False) + "\n")

# a rollout with no session_meta and no workdir -> scope must stay unknown
with (codex_root / "rollout-nocwd.jsonl").open("w", encoding="utf-8") as handle:
    handle.write(json.dumps(item("custom_tool_call", "k9", "exec", json.dumps(
        {"cmd": f"cat {skill('productivity/smart-init')}"})), ensure_ascii=False) + "\n")
PY

echo "== scanning fixtures =="
python3 "$SCANNER" --repo "$REPO" --claude-root "$WORK/claude/projects" \
  --codex-root "$WORK/codex/sessions" --ledger "$WORK/ledger.json" --days 0 --json > "$WORK/out.json"

python3 - "$WORK/out.json" "$REPO" <<'PY'
import json, sys

report = json.loads(open(sys.argv[1], encoding="utf-8").read())
# Derived, never hard-coded: adding a skill to the index must not break this test.
indexed = json.loads(open(f"{sys.argv[2]}/skills/index.json", encoding="utf-8").read())["skills"]
rows = {row["name"]: row for row in report["skills"]}
failures = []


def check(label, actual, expected):
    if actual != expected:
        failures.append(f"{label}: expected {expected!r}, got {actual!r}")


check("replayed+sidechain invocation counted once", rows["code-review"]["inv"], 1)
check("codex read of code-review", rows["code-review"]["read"], 1)
check("second skill in the same command", rows["tech-lead-mode"]["read"], 1)
check("custom_tool_call schema recognised", rows["debug"]["read"], 1)
check("read from a downstream project", rows["debug-flow"]["read"], 1)
check("edit classified as maintenance", rows["handoff"]["edit"], 1)
check("edit is not counted as usage", rows["handoff"]["read"], 0)
check("edit does not move last_usage", rows["handoff"]["last_usage"], "")
check("apply_patch classified as maintenance", rows["version-log"]["edit"], 1)
check("patch body quoting a skill is not an edit", rows["mentor-neuro"]["edit"], 0)
check("patch body quoting a skill is not a read", rows["mentor-science"]["read"], 0)
check("missing workdir stays unknown", rows["smart-init"]["unknown"], 1)
check("missing workdir is not usage", rows["smart-init"]["read"], 0)
check("prose mention is not a tool call", rows["new-feature"]["read"], 0)
check("prose mention is not an invocation", rows["new-feature"]["inv"], 0)
check("codex prose mention ignored", rows["documentation"]["read"], 0)
check("typed command counted once", rows["cooking-flow"]["typed"], 1)
check("typed command is not merged into inv", rows["cooking-flow"]["inv"], 0)
check("typed command moves last_usage", rows["cooking-flow"]["last_usage"], "2026-08-08")
check("typed command, other tag order", rows["mentor-tech"]["typed"], 1)
check("command sent by a program is not typed", rows["skill-health"]["typed"], 0)
check("command sent by a program stays unknown", rows["skill-health"]["unknown"], 1)
check("command of unknown origin stays unknown", rows["security-review"]["unknown"], 1)
check("quoting a command is not typing it", rows["new-feature"]["typed"], 0)
check("built-in command is not reported as a skill",
      [key for key in report["unresolved"] if "usage" in key], [])
check("skills with zero events still listed", rows["mentor-neuro"]["inv"], 0)
check("every indexed skill is present", len(report["skills"]), len(indexed))
check("no skill missing from the report",
      sorted(entry["name"] for entry in indexed if entry["name"] not in rows), [])
check("$HOME prefix resolves through the codex farm", rows["testing-strategy"]["read"], 1)
check("${HOME} prefix resolves through the claude farm", rows["deploy-prep"]["read"], 1)
check("$HOME path is not left unresolved",
      [key for key in report["unresolved"] if "HOME" in key], [])
check("lifecycle surfaced", rows["deploy-prep"]["lifecycle"], "critical-on-demand")
check("foreign skill goes to unresolved",
      report["unresolved"].get("anthropic-skills:coding-workflow"), 1)
check("foreign skill is not invented as a row",
      "anthropic-skills:coding-workflow" in rows, False)
if report["skipped_lines"] < 1:
    failures.append("truncated line was not counted as skipped")
if report["warnings"]:
    failures.append(f"unexpected warnings: {report['warnings']}")

for failure in failures:
    print(f"FAIL: {failure}")
print(f"{'FAILED' if failures else 'PASS'}: {len(failures)} failure(s)")
sys.exit(1 if failures else 0)
PY

echo "== compressed Codex logs must not look like zero use =="
# The scanner cannot read .zst, so the content does not matter. Codex keeps the original mtime.
touch -t 202608150000 "$CODEX_ROOT/rollout-old.jsonl.zst"
scan() {
  python3 "$SCANNER" --repo "$REPO" --claude-root "$WORK/claude/projects" --codex-root "$WORK/codex/sessions" \
    --ledger "$WORK/ledger.json" "$@"
}
scan --days 0 --json > "$WORK/zst.json"
scan --days 0 > "$WORK/zst.txt"
scan --days 30 --json > "$WORK/zst-recent.json"  # the compressed log is older than this window
# A ledger that saw the log before it was compressed, then a damaged one
cat > "$WORK/ledger.json" <<'JSON'
{"version": 1, "skills": {"mentor-neuro": {"read": "2026-08-10", "unknown": "2026-08-20"}},
 "coverage": {"claude": {"since": "2026-08-02", "until": "2026-09-01T00:00:00+00:00"},
              "codex": {"since": "2026-08-01", "until": "2026-09-01T00:00:00+00:00"}}}
JSON
scan --days 0 --json > "$WORK/ledger-ok.json"
scan --days 0 > "$WORK/ledger-ok.txt"
echo '{broken' > "$WORK/ledger.json"
scan --days 30 --json > "$WORK/ledger-bad.json"
scan --days 30 --json --claude-root "$WORK/nope" > "$WORK/no-claude.json"
scan --days 30 --json --codex-root "$WORK/nope" > "$WORK/no-codex.json"
mkdir -p "$WORK/home/ledger.json"  # a folder in place of the file: the error message quotes its path
HOME="$WORK/home" python3 "$SCANNER" --repo "$REPO" --claude-root "$WORK/claude/projects" \
  --codex-root "$WORK/codex/sessions" --ledger "$WORK/home/ledger.json" --days 30 --json > "$WORK/ledger-dir.json"

python3 - "$WORK" <<'PY'
import json, pathlib, sys

work = pathlib.Path(sys.argv[1])
load = lambda name: json.loads((work / name).read_text(encoding="utf-8"))
everything, recent = load("zst.json"), load("zst-recent.json")
rows = {row["name"]: row for row in everything["skills"]}
unused = rows["mentor-neuro"]
line = next(x for x in (work / "zst.txt").read_text(encoding="utf-8").splitlines() if x.startswith("mentor-neuro "))
failures = []


def check(label, actual, expected):
    if actual != expected:
        failures.append(f"{label}: expected {expected!r}, got {actual!r}")


check("unreadable period is not reported as 0", [unused[k] for k in ("read", "edit", "unknown")], [None] * 3)
check("Claude-only counts stay real zeros", [unused["inv"], unused["typed"]], [0, 0])
check("uses that were seen are still counted", rows["code-review"]["read"], 1)
check("table shows - instead of 0", line.split()[1:6], ["0", "0", "-", "-", "-"])
check("warning gives count and date",
      all(part in everything["warnings"][0] for part in ("1 compressed", "2026-08-1")), True)
check("logs that no ledger ever saw get their own warning", "1 of them" in "".join(everything["warnings"][1:]), True)
recorded, broken = load("ledger-ok.json"), load("ledger-bad.json")
by_name = {row["name"]: row for row in recorded["skills"]}
table = (work / "ledger-ok.txt").read_text(encoding="utf-8")
check("ledger date is shown with its evidence", by_name["mentor-neuro"]["last_known"],
      "2026-08-10 read, 2026-08-20 ?")
check("no use anywhere stays empty", by_name["mentor-science"]["last_known"], "")
check("a use the ledger has not recorded yet still counts", by_name["code-review"]["last_known"], "2026-08-08 inv")
check("table shows the ledger date",
      any(x.startswith("mentor-neuro ") and x.endswith("2026-08-10 read, 2026-08-20 ?") for x in table.splitlines()), True)
check("table states what the ledger covers", 
      "Claude 2026-08-02 to 2026-09-01, Codex 2026-08-01 to 2026-09-01" in table, True)
check("covered logs only warn about counts", len(recorded["warnings"]), 1)
check("damaged ledger is reported", ["ledger unreadable" in note for note in broken["warnings"]], [True])
check("damaged ledger leaves dates empty", {row["last_known"] for row in broken["skills"]}, {""})
note = "".join(load("ledger-dir.json")["warnings"])
check("home folder is not printed", ["ledger unreadable" in note, str(work / "home") in note], [True, False])
check("table carries the warning too", "WARNING: 1 compressed" in (work / "zst.txt").read_text(encoding="utf-8"), True)
check("no warning when the window starts later", recent["warnings"], [])
check("real zeros when the window starts later", {row["read"] for row in recent["skills"]}, {0})
zeros = lambda name: {column for row in load(name)["skills"] for column in ("typed", "inv", "read") if row[column] == 0}
check("no Claude folder: no column may claim zero", zeros("no-claude.json"), set())
check("no Codex folder: only Claude-only columns may claim zero", zeros("no-codex.json"), {"typed", "inv"})
for failure in failures:
    print(f"FAIL: {failure}")
print(f"{'FAILED' if failures else 'PASS'}: {len(failures)} failure(s)")
sys.exit(1 if failures else 0)
PY

echo "== missing roots must fail loudly, not traceback =="
set +e
STDERR="$(python3 "$SCANNER" --repo "$REPO" --claude-root "$WORK/nope-a" \
  --codex-root "$WORK/nope-b" --days 0 2>&1 >/dev/null)"
STATUS=$?
set -e
if [ "$STATUS" -ne 1 ]; then echo "FAIL: expected exit 1, got $STATUS"; exit 1; fi
case "$STDERR" in
  *Traceback*) echo "FAIL: tracebacked instead of reporting"; exit 1 ;;
  *"neither transcript root exists"*) echo "PASS: missing roots reported cleanly" ;;
  *) echo "FAIL: unexpected stderr: $STDERR"; exit 1 ;;
esac

echo "ALL TESTS PASSED"
