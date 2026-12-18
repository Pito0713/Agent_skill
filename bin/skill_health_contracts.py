"""A11 deterministic routing probes and A12 static dependency/call-site checks."""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

from skill_health_validation import valid_path


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def candidates(index: dict, prompt: str) -> set[str]:
    matches = []
    for name, item in index.items():
        for raw in item["triggers"].split("、"):
            term = normalized(raw.split("（")[0])
            if not term:
                continue
            prefix = r"(?<![a-z0-9_])" if term[0].isascii() else ""
            suffix = r"(?![a-z0-9_])" if term[-1].isascii() else ""
            if re.search(prefix + re.escape(term) + suffix, normalized(prompt)):
                matches.append((len(term), name))
    best = max((length for length, _ in matches), default=0)
    return {name for length, name in matches if length == best}


def routing(index: dict, rules: dict, guidance: str) -> list[str]:
    errors = []
    owners = {}
    for name, item in index.items():
        for raw in item["triggers"].split("、"):
            term = normalized(raw.split("（")[0])
            if term:
                owners.setdefault(term, set()).add(name)
        if name not in rules["routes"] and name not in ("debug", "coding-workflow-core"):
            errors.append(f"缺觸發樣本 {name}")
    for term, names in owners.items():
        if len(names) > 1:
            errors.append(f"重疊 {term} {'/'.join(sorted(names))}")
    for name, prompt in rules["routes"].items():
        actual = candidates(index, prompt)
        if len(actual) > 1 and name in actual:
            hint = rules.get("tie_breaks", {}).get(prompt)
            named = re.findall(r"(?<![a-z0-9-])[a-z][a-z0-9-]*(?![a-z0-9-])", hint or "")
            choices = [s for s in named if s in actual]
            if hint and hint in guidance and choices[:1] == [name] and set(choices) == actual:
                continue
        if actual != {name}:
            errors.append(f"觸發 {name} 實得 {'/'.join(sorted(actual)) or '無'}")
    for prompt in rules["negative"]:
        if candidates(index, prompt):
            errors.append(f"誤觸 {prompt}")
    return errors


def read_source(root: Path, name: str) -> str:
    if not valid_path(root, name) or not (root / name).is_file():
        raise ValueError(f"無法讀取 {name}")
    return (root / name).read_text(encoding="utf-8")


def command_lines(body: str) -> list[str]:
    """Restrict the static probe to simple shell calls. No execution of repository inputs."""
    lines = []
    end = ""
    for source in body.splitlines():
        line = source.strip()
        if end:
            if line == end:
                end = ""
        elif line.startswith("#"):
            continue
        elif match := re.search(r"<<-?\s*['\"]?(\w+)", line):
            end = match[1]
        elif re.match(r"if\s+false\s*;\s*then", line):
            end = "fi"
        elif re.fullmatch(r"exit(?:\s+\d+)?", line):
            break
        else:
            lines.append(line)
    return lines


def shell_examples(text: str) -> str:
    blocks, fence, shell = [], "", False
    for line in text.splitlines():
        if fence:
            if line.strip() == fence:
                fence = ""
            elif shell:
                blocks.append(line)
        elif match := re.match(r"^\s*(`{3,}|~{3,})(.*)$", line):
            fence, language = match.groups()
            shell = language.strip() in {"bash", "sh", "zsh", "shell"}
    return "\n".join(blocks)


def check_command(root: Path, body: str, command: str) -> bool:
    target = command.split()[-1].strip('"').replace("$SCRIPT_DIR/", "bin/").removeprefix("~/Agent_skill/")
    if not valid_path(root, target) or not (root / target).is_file():
        return False
    if " " not in command and not os.access(root / target, os.X_OK):
        return False
    return any(re.match(re.escape(command) + r"(?:\s|$)", line.strip()) for line in command_lines(body))


def wiring(root: Path, index: dict, rules: dict) -> list[str]:
    docs = {name: read_source(root, item["path"]) for name, item in index.items()}
    errors = []
    for name, required in rules["dependencies"].items():
        for dependency in required:
            doc = docs.get(name, "")
            path = index.get(dependency, {}).get("path")
            if not path or not (f"`{path}`" in doc or f"| `{dependency}` 模式" in doc):
                errors.append(f"依賴 {name} → {dependency}")
    for name, commands in rules["commands"].items():
        examples = shell_examples(docs.get(name, ""))
        for command in commands:
            if not check_command(root, examples, command):
                errors.append(f"技能指令 {name} → {command}")
    for caller, commands in rules["automation"].items():
        body = read_source(root, caller)
        for command in commands:
            if not check_command(root, body, command):
                errors.append(f"自動入口 {caller} → {command}")
    return errors


def main(root: Path, mode: str) -> int:
    entries = json.loads(read_source(root, "skills/index.json"))["skills"]
    index = {entry["name"]: entry for entry in entries}
    rules = json.loads(read_source(root, "bin/skill_health_contracts.json"))
    if not index or len(index) != len(entries) or not all(
        rules[k] for k in ("routes", "negative", "dependencies", "commands", "automation")
    ):
        raise ValueError("索引或驗證設定缺漏")
    if mode == "routes":
        errors = routing(index, rules, read_source(root, "skills/llms.txt"))
        summary = f"觸發樣本 {len(rules['routes'])} 正例、{len(rules['negative'])} 反例"
    else:
        errors = wiring(root, index, rules)
        counts = [sum(map(len, rules[k].values())) for k in ("dependencies", "commands", "automation")]
        summary = "靜態核對依賴 %d、技能指令 %d、自動入口 %d" % tuple(counts)
    print(f"{summary}，{len(errors)} 項異常")
    for error in sorted(errors):
        print(error)
    return 10 if errors else 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]), sys.argv[2]))
