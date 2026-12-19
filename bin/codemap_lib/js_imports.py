"""import / export / require 敘述的解析。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set, Tuple

from .js_lexer import Token
from .js_scan import find_statement_end, is_ident, is_punct
from .model import Import


@dataclass
class ModuleFacts:
    imports: List[Import] = field(default_factory=list)
    # `export { a, b as c }` 與 `export default a` 標記的本地名稱
    exported_names: Set[str] = field(default_factory=set)
    default_export_name: Optional[str] = None
    # 不產生引用的 token 範圍（import / export-from 敘述本身）
    skip_ranges: List[Tuple[int, int]] = field(default_factory=list)


def is_statement_start(tokens: List[Token], index: int) -> bool:
    if index == 0:
        return True
    prev = tokens[index - 1]
    if prev.type == "p" and prev.value in (";", "{", "}"):
        return True
    return prev.line < tokens[index].line and not (prev.type == "p" and prev.value in (".", "?."))


def parse_module_statements(tokens: List[Token], matches: Dict[int, int]) -> ModuleFacts:
    facts = ModuleFacts()
    for index, token in enumerate(tokens):
        if token.type != "id":
            continue
        if token.value == "import" and is_statement_start(tokens, index) and not is_punct(tokens, index + 1, "(", "."):
            end = find_statement_end_by_from(tokens, index, matches)
            facts.imports.extend(_parse_import(tokens, index + 1, end))
            facts.skip_ranges.append((index, end))
        elif token.value == "export" and is_statement_start(tokens, index):
            _parse_export(tokens, index, matches, facts)
        elif token.value in ("require", "import") and is_punct(tokens, index + 1, "(") and _string_at(tokens, index + 2):
            if not is_punct(tokens, index - 1, "."):
                facts.imports.extend(_parse_call_import(tokens, index))
    return facts


def find_statement_end_by_from(tokens: List[Token], start: int, matches: Dict[int, int]) -> int:
    """import 敘述結尾：模組字串那個 token（多行 `{ ... }` 也能正確結束）。"""
    k = start + 1
    while k < len(tokens):
        if tokens[k].type == "str" and (is_ident(tokens, k - 1, "from", "import") or k == start + 1):
            return k + 1 if is_punct(tokens, k + 1, ";") else k
        if is_punct(tokens, k, "{") and k in matches:
            k = matches[k]
        elif is_punct(tokens, k, ";"):
            return k
        k += 1
    return find_statement_end(tokens, start, matches)


def _string_at(tokens: List[Token], index: int) -> bool:
    return 0 <= index < len(tokens) and tokens[index].type == "str"


def _module_of(tokens: List[Token], start: int, end: int) -> Optional[Tuple[str, int]]:
    for k in range(start, min(end + 1, len(tokens))):
        if tokens[k].type == "str":
            return tokens[k].value, tokens[k].line
    return None


def _parse_import(tokens: List[Token], k: int, end: int) -> List[Import]:
    module = _module_of(tokens, k, end)
    if module is None:
        return []
    path, line = module
    is_type = is_ident(tokens, k, "type") and not is_ident(tokens, k + 1, "from")
    if is_type:
        k += 1
    results: List[Import] = []
    if tokens[k].type == "str":
        return [Import(None, None, path, line)]
    if is_ident(tokens, k) and tokens[k].value != "from":
        results.append(Import(tokens[k].value, "default", path, line, is_type))
        k += 1
        if is_punct(tokens, k, ","):
            k += 1
    if is_punct(tokens, k, "*") and is_ident(tokens, k + 1, "as"):
        results.append(Import(tokens[k + 2].value, "*", path, line, is_type))
    elif is_punct(tokens, k, "{"):
        results.extend(_named_list(tokens, k, path, line, is_type, is_reexport=False))
    if not results:  # `import {} from './x'` 仍會在執行期載入模組
        results.append(Import(None, None, path, line, is_type))
    return results


def _named_list(tokens, k, path, line, is_type, is_reexport) -> List[Import]:
    """`{ a, b as c, type d }` → Import 串列。"""
    results: List[Import] = []
    k += 1
    while k < len(tokens) and not is_punct(tokens, k, "}"):
        item_is_type = is_type
        if is_ident(tokens, k, "type") and is_ident(tokens, k + 1) and not is_punct(tokens, k + 1, ","):
            item_is_type, k = True, k + 1
        if tokens[k].type in ("id", "str"):
            imported = tokens[k].value
            local = imported
            if is_ident(tokens, k + 1, "as"):
                local, k = tokens[k + 2].value, k + 2
            results.append(Import(local, imported, path, line, item_is_type, is_reexport))
        k += 1
    return results


def _parse_export(tokens: List[Token], index: int, matches: Dict[int, int], facts: ModuleFacts) -> None:
    k = index + 1
    is_type = is_ident(tokens, k, "type") and is_punct(tokens, k + 1, "{", "*")
    if is_type:
        k += 1
    if is_punct(tokens, k, "*"):
        end = find_statement_end_by_from(tokens, index, matches)
        module = _module_of(tokens, k, end)
        if module:
            local = tokens[k + 2].value if is_ident(tokens, k + 1, "as") else None
            facts.imports.append(Import(local, "*", module[0], module[1], is_type, True))
        facts.skip_ranges.append((index, end))
    elif is_punct(tokens, k, "{") and k in matches:
        close = matches[k]
        if is_ident(tokens, close + 1, "from"):
            end = close + 2
            module = _module_of(tokens, close + 1, end)
            if module:
                facts.imports.extend(_named_list(tokens, k, module[0], module[1], is_type, True))
        else:
            end = close
            for item in _named_list(tokens, k, "", 0, False, False):
                facts.exported_names.add(item.imported_name or "")
        facts.skip_ranges.append((index, end))
    elif is_ident(tokens, k, "default") and is_ident(tokens, k + 1) and _is_plain_name(tokens, k + 1):
        facts.default_export_name = tokens[k + 1].value


def _is_plain_name(tokens: List[Token], index: int) -> bool:
    if tokens[index].value in ("function", "class", "async", "abstract"):
        return False
    nxt = index + 1
    return nxt >= len(tokens) or is_punct(tokens, nxt, ";") or tokens[nxt].line > tokens[index].line


def _parse_call_import(tokens: List[Token], index: int) -> List[Import]:
    """`const x = require('m')`、`const { a } = require('m')`、`import('m')`。"""
    path, line = tokens[index + 2].value, tokens[index].line
    if is_punct(tokens, index - 1, "=") and is_ident(tokens, index - 2):
        return [Import(tokens[index - 2].value, "default", path, line)]
    if is_punct(tokens, index - 1, "=") and is_punct(tokens, index - 2, "}"):
        k = index - 3
        names: List[Import] = []
        while k >= 0 and not is_punct(tokens, k, "{"):
            if is_ident(tokens, k) and not is_punct(tokens, k + 1, ":"):
                # `{ a: b }`：b 是本地名稱、a 是匯出名稱
                imported = tokens[k - 2].value if is_punct(tokens, k - 1, ":") else tokens[k].value
                names.append(Import(tokens[k].value, imported, path, line))
            k -= 1
        return names
    return [Import(None, None, path, line)]
