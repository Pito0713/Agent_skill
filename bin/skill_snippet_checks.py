"""skill 文件裡的 shell 指令必須能單獨照抄執行（ADR-042），引用的 skill 檔案必須存在（ADR-044，也檢查 README 與 governance/）。
規則不寫模型的版本號（ADR-048，也檢查入口檔與 governance/）。

harness 每次呼叫 shell 都是新的程序：前一段設的變數不會留下，工作目錄會回到使用者的專案。
由 validate-skill-index.py 呼叫，所以 pre-commit 與 skill-health 都會跑到。

已知限制：用正規表示式判讀，不是完整的 shell 剖析器。變數只認得 NAME=、for、read 三種設定方式；
由環境提供、或本來就可能沒有值的變數，寫成 ${NAME:?說明} 或 ${NAME:-預設值} 就會通過。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterator, NamedTuple

SHELL_LANGUAGES = {"bash", "sh", "zsh", "shell"}
# 任何 shell 一啟動就有的變數
KNOWN_VARIABLES = {"HOME", "PATH", "PWD", "SHELL", "TMPDIR", "USER"}
# 收件匣放的是還沒轉換的外部原文，不是 skill
EXCLUDED_PREFIX = "skills/_inbox/"

FENCE = re.compile(r"\s*(`{3,})\s*([\w-]*)[^`]*$")
INLINE_CODE = re.compile(r"(?<!`)`([^`]+)`(?!`)")
# 行內程式碼多半是檔名或名詞，這些開頭的才當成指令
INLINE_COMMAND = re.compile(
    r"(?:ls|cat|grep|rg|find|bash|sh|python3?|git|cd|cp|mv|rm|mkdir)\b|~/|\./"
)

# 組別：1 起始行、2 結束字的引號、3 結束字、4 內文、5 結束行
HEREDOC = re.compile(
    r"((?<!<)<<-?[ \t]*(['\"]?)(\w+)\2[^\n]*\n)(.*?)(^\s*\3\s*$)", re.S | re.M
)
# 依序：跳脫字元、單引號、雙引號、註解
QUOTED_OR_COMMENT = re.compile(
    r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|(?:^|(?<=[\s;(]))\#[^\n]*""", re.S | re.M
)
COMMENT = re.compile(r"(?:^|(?<=\s))#[^\n]*", re.M)

ASSIGNMENT = re.compile(r"(?:^|(?<=[\s;(&|]))([A-Za-z_]\w*)\+?=", re.M)
COMMAND_END = re.compile(r"[\n;]|&&|\|\|")
FOR_LOOP = re.compile(r"\bfor\s+(\w+)\s+in\b")
READ_COMMAND = re.compile(r"\bread\b([^\n;<|]*)")
VARIABLE_NAME = re.compile(r"(?<![-\w])[A-Za-z_]\w*")
# 第 2 組是 :- :? := :+ 這類「沒有值時怎麼辦」的寫法
EXPANSION = re.compile(r"\$(?:\{[#!]?([A-Za-z_]\w*)(:?[-+?=])?|([A-Za-z_]\w*))")

CHANGE_FOLDER = re.compile(r"\bcd\s+[\"']?([^\s\"';&|)]+)")
REPO_PATH = re.compile(
    r"(?:^|[\s\"'(=])((?:\./)?(?:skills|bin|hooks|governance|rules)/[^\s\"')]*)", re.M
)
SCRIPT_RUN = re.compile(r"\b(?:python3?|bash|sh)\s+(?:-\w+\s+)*([\w.][\w./-]*\.(?:py|sh))\b")
# 指派（A=$(find …)）不會被拆開；xargs 有 -0 時以 NUL 分隔，也不會
SPLIT_FILE_LIST = re.compile(
    r"(?<!=)\$\(\s*find\b|\bfind\b[^|;&]*\|[\s\\]*xargs\b(?![^|\n]*\s(?:-\w*0|--null)\b)"
)
# 前面帶路徑的是使用者專案裡的檔案，不算
MARKDOWN_FILE = re.compile(r"(?<![\w./-])([a-z][\w-]*)\.md\b")
# 版本紀錄寫的是當時的檔案，不改
VERSION_ROW = re.compile(r"\|\s*v\d")
MODEL_VERSION = re.compile(r"(?i)(?<![\w.])(?:gpt|gemini|claude|opus|sonnet|haiku|fable)[ -]\d[\w.-]*")
# 每個 harness 一開場就載入的入口檔
ENTRY_FILES = ("CLAUDE.md", "CLAUDE.global.md", "AGENTS.md", "GEMINI.md")
# 記的是當時的事實，不是現在要照做的規則
HISTORY_FILES = {"lessons.md", "letter-to-future-sessions.md"}

Finding = tuple[int, str]  # （在指令中的位置, 說明）


class Snippet(NamedTuple):
    is_block: bool  # False 是行內的 `指令`
    line: int  # 第一行在文件中的行號
    text: str


def iter_snippets(markdown: str) -> Iterator[Snippet]:
    fence = language = ""
    start = 0
    body: list[str] = []
    for number, line in enumerate(markdown.split("\n"), 1):
        opening = FENCE.match(line)
        if not fence and opening:
            fence, language, start, body = opening.group(1), opening.group(2), number + 1, []
        elif not fence:
            for command in INLINE_CODE.findall(line):
                if INLINE_COMMAND.match(command):
                    yield Snippet(False, number, command)
        elif opening and len(opening.group(1)) >= len(fence) and not line.strip().strip("`"):
            if language in SHELL_LANGUAGES:
                yield Snippet(True, start, "\n".join(body))
            fence = ""
        else:
            body.append(line)
    if fence and language in SHELL_LANGUAGES:  # 沒有收尾的區塊，Markdown 視為延續到檔尾
        yield Snippet(True, start, "\n".join(body))


def _blank(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def _mask_heredoc(match: re.Match[str]) -> str:
    opening, quote, _, body, closing = match.groups()
    # 結束字沒加引號時變數照樣展開，只有內文裡的引號與 # 不具語法作用
    masked = _blank(body) if quote else re.sub(r"['\"#]", " ", body)
    return opening + masked + closing


def _mask_quoted(match: re.Match[str]) -> str:
    text = match.group()
    if text[0] != '"':
        return _blank(text)
    plain, substitution, command = text.partition("$(")
    plain = re.sub(r"\\.", "  ", plain, flags=re.S)
    return plain + substitution + re.sub(r"'[^']*'", lambda quoted: _blank(quoted.group()), command)


def mask_literals(script: str) -> str:
    """把 shell 不會展開變數的文字換成空白，每個字的位置不變。"""
    return QUOTED_OR_COMMENT.sub(_mask_quoted, HEREDOC.sub(_mask_heredoc, script))


def _definitions(masked: str) -> list[tuple[str, int]]:
    """（變數名稱, 從哪個位置起有值）。NAME=x 要到該指令結束後才生效，`A="$A" 指令` 才抓得到。"""
    found = []
    for match in ASSIGNMENT.finditer(masked):
        end = COMMAND_END.search(masked, match.end())
        found.append((match.group(1), end.start() if end else len(masked)))
    found += [(match.group(1), match.end()) for match in FOR_LOOP.finditer(masked)]
    for match in READ_COMMAND.finditer(masked):
        found += [(name, match.end()) for name in VARIABLE_NAME.findall(match.group(1))]
    return found


def undefined_variables(script: str) -> Iterator[Finding]:
    masked = mask_literals(script)
    definitions = _definitions(masked)
    for match in EXPANSION.finditer(masked):
        name, handles_unset = match.group(1) or match.group(3), match.group(2)
        if handles_unset or name in KNOWN_VARIABLES:
            continue
        if any(name == known and start <= match.start() for known, start in definitions):
            continue
        # vault 路徑不在環境變數裡，寫成 :? 只會通過檢查，仍然讀不到
        fix = (
            "用 $(~/Agent_skill/bin/vault-env.sh) 取得" if "VAULT" in name
            else f"在這段裡設定；由環境提供的寫成 ${{{name}:?說明}}"
        )
        yield match.start(), f"${name} 沒有在同一段指令裡設定，前一段設的值留不到這裡（{fix}）"


def _first_folder_change(script: str, before: int) -> str:
    match = CHANGE_FOLDER.search(script, 0, before)
    return match.group(1) if match else ""


def _is_absolute(path: str) -> bool:
    return path.startswith(("/", "~", "$"))


def relative_repo_paths(script: str, repository: Path) -> Iterator[Finding]:
    for match in REPO_PATH.finditer(script):
        literal = re.split(r"[<$*{]", match.group(1))[0]
        if not (repository / literal).exists():
            continue
        if _is_absolute(_first_folder_change(script, match.start(1))):
            continue
        yield match.start(1), (
            f"「{match.group(1)}」只在 Agent_skill 根目錄有效"
            "（改用 ~/Agent_skill/ 開頭的完整路徑，或在這段先 cd ~/Agent_skill）"
        )


def own_scripts_without_cd(script: str, package: Path, repository: Path) -> Iterator[Finding]:
    for match in SCRIPT_RUN.finditer(script):
        candidates = (package / "scripts", package)
        folder = next((path for path in candidates if (path / match.group(1)).is_file()), None)
        changed_to = _first_folder_change(script, match.start())
        # cd skills/… 由 relative_repo_paths 回報，不重複算
        if folder is None or _is_absolute(changed_to) or REPO_PATH.match(changed_to):
            continue
        yield match.start(), (
            f"執行 {match.group(1)} 前沒有切換到它的資料夾，從別的專案執行會找不到檔案"
            f"（在這段先 cd ~/Agent_skill/{folder.relative_to(repository).as_posix()}）"
        )


def split_file_lists(script: str) -> Iterator[Finding]:
    masked = mask_literals(script)
    for match in SPLIT_FILE_LIST.finditer(masked):
        is_quoted = masked.count('"', 0, match.start()) % 2 == 1
        if is_quoted and match.group().startswith("$("):
            continue
        yield match.start(), (
            "find 的結果會在檔名的空格處斷開（掃描整個專案時讓 codex-ro.sh 自己讀檔；"
            "計算用 git grep -cI；真的要逐檔處理就用 -print0 | xargs -0）"
        )


def _package_of(document: Path, repository: Path) -> Path:
    """含 SKILL.md 的最近一層；不屬於任何 skill 的文件（_shared/）用它自己的資料夾。"""
    for folder in document.parents:
        if folder == repository:
            break
        if (folder / "SKILL.md").is_file():
            return folder
    return document.parent


def document_errors(document: Path, repository: Path) -> list[str]:
    errors: list[str] = []
    package = _package_of(document, repository)
    for snippet in iter_snippets(document.read_text(encoding="utf-8")):
        findings = list(undefined_variables(snippet.text))
        if snippet.is_block:
            script = COMMENT.sub(lambda comment: _blank(comment.group()), snippet.text)
            findings += relative_repo_paths(script, repository)
            findings += own_scripts_without_cd(script, package, repository)
            findings += split_file_lists(snippet.text)
        for position, message in sorted(findings):
            line = snippet.line + snippet.text.count("\n", 0, position)
            error = f"{document.relative_to(repository).as_posix()}:{line}: {message}"
            if error not in errors:  # 同一行的同一個問題只報一次
                errors.append(error)
    return errors


def missing_skill_files(document: Path, repository: Path, skills: set[str]) -> Iterator[str]:
    """skill 是資料夾，內文在 <名稱>/SKILL.md；寫成 <名稱>.md 會讓人去找不存在的檔案。"""
    for number, line in enumerate(document.read_text(encoding="utf-8").split("\n"), 1):
        if VERSION_ROW.match(line):
            continue
        for name in dict.fromkeys(MARKDOWN_FILE.findall(line)):  # 同一行的同一個名稱只報一次
            if name in skills and not (document.parent / f"{name}.md").exists():
                yield (
                    f"{document.relative_to(repository).as_posix()}:{number}: "
                    f"沒有 {name}.md 這個檔案（引用 skill 只寫名稱 `{name}`；使用者專案裡的檔案要寫出路徑）"
                )


def model_versions(document: Path, repository: Path) -> Iterator[str]:
    """模型換版後，寫死版本號的規則會叫人去用已經停用的模型。"""
    for number, line in enumerate(document.read_text(encoding="utf-8").split("\n"), 1):
        for name in dict.fromkeys(MODEL_VERSION.findall(line)):
            yield (
                f"{document.relative_to(repository).as_posix()}:{number}: 「{name}」寫了模型版本號，換版後會過期"
                "（只寫家族名，選法見 governance/model-orchestration.md 第 5 節；版本與實測數據寫進 ADR）"
            )


def _rules(repository: Path) -> list[Path]:
    """skill 以外，agent 會照著做的規則檔。"""
    rules = [repository / name for name in ENTRY_FILES]
    rules += sorted((repository / "governance").glob("*.md"))
    return [rule for rule in rules if rule.is_file() and rule.name not in HISTORY_FILES]


def _guides(repository: Path) -> list[Path]:
    """skill 以外會引用 skill 的說明文件。教訓只增不改，會引用當時的寫法，所以不查。"""
    guides = [repository / "README.md", *sorted((repository / "governance").glob("*.md"))]
    return [guide for guide in guides if guide.is_file() and guide.name != "lessons.md"]


def snippet_errors(repository: Path) -> list[str]:
    documents = [
        document for document in sorted((repository / "skills").rglob("*.md"))
        if not document.relative_to(repository).as_posix().startswith(EXCLUDED_PREFIX)
    ]
    skills = {document.parent.name for document in documents if document.name == "SKILL.md"}
    errors: list[str] = []
    for document in documents:
        errors.extend(document_errors(document, repository))
    for document in documents + _guides(repository):
        errors.extend(missing_skill_files(document, repository, skills))
    for document in documents + _rules(repository):
        errors.extend(model_versions(document, repository))
    return errors
