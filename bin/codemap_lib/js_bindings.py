"""區域綁定偵測：參數、const/let/var、catch，各自帶有效範圍（token 起迄）。

用途是詞法遮蔽：`function other(dispatch) { dispatch() }` 裡的 dispatch 是參數，
不是 import 進來的同名函式。範圍是近似：參數到函式本體結束、arrow 參數到 arrow 結束、
const/let/var 到所在的 `{}` 區塊結束（var 不提升到函式層）。
"""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Set, Tuple

from .js_lexer import Token
from .js_continuation import before_angle, line_continues
from .js_scan import _ends_statement, control_statement_end, find_body_open, find_statement_end, is_ident, is_loop_header
from .js_scan import is_punct

PARAM_FOLLOWERS = (",", ")", ":", "=", "?", "}", "]")
RETURN_TYPE_ENDS = (",", "=", "=>", ";")
CONTROL_KEYWORDS = ("if", "for", "while", "switch", "with", "return", "typeof", "await", "yield", "new")
NAME_PREFIXES = ("function", "async", "static", "get", "set", "public", "private", "protected", "override", "readonly",
                 "abstract")
DECLARATOR_FOLLOWERS = ("=", ",", ";", ":", ")", "!")  

class Binding(NamedTuple):
    name: str
    start: int
    end: int


def find_bindings(tokens: List[Token], matches: Dict[int, int], decl_names: Set[int]) -> List[Binding]:
    """宣告成符號的名稱（decl_names，例如函式內的具名 arrow）不算區域綁定，呼叫要連到該符號。"""
    blocks = _enclosing_blocks(tokens, matches)
    found: List[Tuple[int, str, int, int]] = []
    for i, token in enumerate(tokens):
        if token.type == "id" and token.value in ("const", "let", "var") and not is_punct(tokens, i - 1, ".", "?.") \
                and not is_ident(tokens, i - 1, "as"):  # `as const` 是型別斷言，不是宣告
            start, end = _declaration_scope(tokens, i, matches, blocks.get(i))
            found += [(k, name, start, end) for k, name in _declarators(tokens, i + 1, matches)]
        elif is_punct(tokens, i, "(") and i in matches:
            end = _parameter_scope_end(tokens, i, matches)
            if end is not None:
                found += [(k, name, i, end) for k, name in _pattern_names(tokens, i, matches[i])]
        elif is_ident(tokens, i) and is_punct(tokens, i + 1, "=>") and not is_punct(tokens, i - 1, ":", "."):
            found.append((i, token.value, i, _arrow_body_end(tokens, i + 1, matches)))  # `x => ...`
    return [Binding(name, start, end) for k, name, start, end in found if k not in decl_names]


def _enclosing_blocks(tokens: List[Token], matches: Dict[int, int]) -> Dict[int, Optional[int]]:
    """每個 const/let/var 關鍵字 → 最內層包住它的 `{` 索引（頂層為 None）。"""
    result: Dict[int, Optional[int]] = {}
    stack: List[int] = []
    for i, token in enumerate(tokens):
        while stack and matches[stack[-1]] < i:
            stack.pop()
        if token.type == "id" and token.value in ("const", "let", "var"):
            result[i] = stack[-1] if stack else None
        elif is_punct(tokens, i, "{") and i in matches:
            stack.append(i)
    return result


def _declaration_scope(tokens: List[Token], keyword: int, matches: Dict[int, int],
                       block: Optional[int]) -> Tuple[int, int]:
    """`for (let i ...)` 的範圍是迴圈本身；其餘到所在 `{}` 區塊結束，頂層是整個檔案。"""
    paren = keyword - 1
    if is_loop_header(tokens, keyword) and paren in matches and tokens[keyword].value != "var":  # var 是函式層
        return paren, control_statement_end(tokens, matches[paren] + 1, matches)
    return (block, matches[block]) if block is not None else (0, len(tokens) - 1)


def _declarators(tokens: List[Token], k: int, matches: Dict[int, int]) -> List[Tuple[int, str]]:
    """`const a = 1, { b } = o, c` 的每個宣告；`Map<A, B>` 裡的逗號不會被當成下一個宣告。"""
    names: List[Tuple[int, str]] = []
    first = True
    while k < len(tokens):
        ends_line = k + 1 >= len(tokens) or tokens[k + 1].line > tokens[k].line  # `let a` 換行（ASI）
        if is_ident(tokens, k) and (is_punct(tokens, k + 1, *DECLARATOR_FOLLOWERS) or ends_line
                                    or (first and is_ident(tokens, k + 1, "of", "in"))):
            names.append((k, tokens[k].value))
            after = k + 1
        elif is_punct(tokens, k, "{", "[") and k in matches:
            names += _pattern_names(tokens, k, matches[k])
            after = matches[k] + 1
        else:
            break
        if is_ident(tokens, k) and ends_line and (not is_punct(tokens, k + 1, *DECLARATOR_FOLLOWERS)
                                                  or is_punct(tokens, k + 1, "!")):
            break  # `let a` 換行就結束宣告，下一行是別的敘述
        end = find_statement_end(tokens, after, matches)
        if not is_punct(tokens, end, ","):
            break
        k, first = end + 1, False
    return names


def _parameter_scope_end(tokens: List[Token], open_paren: int, matches: Dict[int, int]) -> Optional[int]:
    """`(` 是參數串列時回傳函式範圍的結尾索引；不是參數串列（呼叫、條件式）回傳 None。"""
    close = matches[open_paren]
    if is_punct(tokens, close + 1, "=>"):
        return _arrow_body_end(tokens, close + 1, matches)
    if is_punct(tokens, close + 1, ":"):  # 回傳型別：`function f(a): T {` 或 `(a): T => ...`
        if _has_no_body(tokens, open_paren):
            return close  # `abstract m(a): T`、`declare function f(a): T`：參數只在括號內
        if _is_function_head(tokens, open_paren):
            body = find_body_open(tokens, close + 1, matches)
            return matches.get(body, close) if body is not None else close  # 沒有本體（overload）
        arrow = _skip_type_annotation(tokens, close + 2, len(tokens), RETURN_TYPE_ENDS)
        return _arrow_body_end(tokens, arrow, matches) if is_punct(tokens, arrow, "=>") else None
    if is_punct(tokens, close + 1, "{") and close + 1 in matches:
        if is_ident(tokens, open_paren - 1, "catch"):
            return None if is_punct(tokens, open_paren - 2, ".", "?.") else matches[close + 1]
        return matches[close + 1] if _is_function_head(tokens, open_paren) else None
    return None


def _has_no_body(tokens: List[Token], open_paren: int) -> bool:
    """名稱前面（同一行）有 abstract / declare。名稱本身不算：`declare(x) {}` 是叫 declare 的方法。"""
    k = open_paren - 1
    if is_punct(tokens, k, ">", ">>"):
        k = before_angle(tokens, k)
    k -= 1
    while k >= 0 and is_ident(tokens, k) and tokens[k].line == tokens[open_paren].line:
        if tokens[k].value in ("abstract", "declare"):
            return True
        k -= 1
    return False


def _is_function_head(tokens: List[Token], open_paren: int) -> bool:
    """`function (`、`function f<T>(`、`async method(`、`{ method(` 這類宣告的參數括號。"""
    name = open_paren - 1
    if is_punct(tokens, name, ">", ">>", ">>>"):
        name = before_angle(tokens, name)
    if is_ident(tokens, name, "function"):
        return True
    if not is_ident(tokens, name) or tokens[name].value in CONTROL_KEYWORDS + ("catch",):
        return False
    before = name - 1
    if is_punct(tokens, before, "*"):  # generator `*gen(`
        before -= 1
    if is_ident(tokens, before, *NAME_PREFIXES) or is_punct(tokens, before, "{", "}", ";", ",") or before < 0:
        return True
    # 換行開頭的 `name(` 是類別成員；前一行以運算子結尾（`flag ?`、`a +`、`await`）則是運算式的延續
    return tokens[before].line < tokens[name].line and not line_continues(tokens, before)


def _arrow_body_end(tokens: List[Token], arrow: int, matches: Dict[int, int]) -> int:
    """arrow 指向 `=>`；回傳 arrow 本體最後一個 token 的索引。"""
    k = arrow + 1
    if is_punct(tokens, k, "{") and k in matches:
        return matches[k]
    depth = 0
    while k < len(tokens):
        token = tokens[k]
        if token.type == "sepopen":
            depth += 1
        elif token.type == "sepclose":
            depth -= 1
            if depth < 0:
                return k - 1  # JSX 屬性或 template 的嵌入運算式結束
        elif token.type == "p" and depth == 0:
            if token.value in ("(", "[", "{") and k in matches:
                k = matches[k]
            elif token.value in (",", ";", ")", "]", "}"):
                return k - 1
        if depth == 0 and k + 1 < len(tokens) and tokens[k + 1].line > tokens[k].line \
                and _ends_statement(tokens[k], tokens[k + 1]):
            return k  # 換行 ASI
        k += 1
    return len(tokens) - 1


def _pattern_names(tokens: List[Token], start: int, end: int) -> List[Tuple[int, str]]:
    """參數串列或解構樣式裡的綁定名稱：後面接 `,` `)` `:` `=` 等，且不是 `{ key: value }` 的 key。"""
    names: List[Tuple[int, str]] = []
    k = start + 1
    while k < end:
        if is_punct(tokens, k, "=") and k + 1 < end:
            k = _skip_default_value(tokens, k + 1, end)  # 預設值是運算式，不是綁定
            continue
        if is_punct(tokens, k, ":") and not _inside_object_pattern(tokens, start, k):
            k = _skip_type_annotation(tokens, k + 1, end)  # `x: Row[]` 的 Row 是型別，不是綁定
            continue
        if is_ident(tokens, k) and is_punct(tokens, k + 1, *PARAM_FOLLOWERS):
            is_object_key = is_punct(tokens, k + 1, ":") and _inside_object_pattern(tokens, start, k)
            if not is_object_key and not is_punct(tokens, k - 1, ".") and tokens[k].value != "this":
                names.append((k, tokens[k].value))
        k += 1
    return names


def _skip_default_value(tokens: List[Token], k: int, end: int) -> int:
    depth = 0
    while k < end:
        if is_punct(tokens, k, "(", "[", "{"):
            depth += 1
        elif is_punct(tokens, k, ")", "]", "}"):
            if depth == 0:
                return k
            depth -= 1
        elif is_punct(tokens, k, ",") and depth == 0:
            return k
        k += 1
    return k


def _skip_type_annotation(tokens: List[Token], k: int, end: int, stops: Tuple[str, ...] = (",", "=")) -> int:
    """略過型別到同層的 stops；`<>` 也算括號，`Record<A, B>` 的逗號不算結束。"""
    depth = 0
    while k < end:
        if is_punct(tokens, k, "(", "[", "{", "<"):
            depth += 1
        elif is_punct(tokens, k, ">", ">>", ">>>"):
            depth -= len(tokens[k].value)  # `Map<K, Array<V>>` 的 `>>` 是單一 token
        elif is_punct(tokens, k, ")", "]", "}"):
            if depth <= 0:
                return k
            depth -= 1
        elif is_punct(tokens, k, *stops) and depth <= 0:
            return k
        k += 1
    return k


def _inside_object_pattern(tokens: List[Token], start: int, k: int) -> bool:
    """k 是否位在 start（含）之後某個未閉合的 `{` 裡（物件解構的 key 後面接 `:`）。"""
    depth = 0
    for j in range(k - 1, start - 1, -1):
        if is_punct(tokens, j, "}", ")", "]"):
            depth += 1
        elif is_punct(tokens, j, "{", "(", "["):
            if depth == 0:
                return tokens[j].value == "{"
            depth -= 1
    return False
