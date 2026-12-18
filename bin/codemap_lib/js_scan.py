"""token 串列的結構輔助：括號配對、敘述結尾、函式本體、泛型角括號、arrow 判斷。"""

from __future__ import annotations

from typing import Dict, List, Optional

from .js_lexer import Token

OPENERS = {"(": ")", "[": "]", "{": "}"}
# 下一行開頭若是這些 token，代表敘述延續（不觸發 ASI）
CONTINUATION_START = {
    ".", "?.", "?", ":", "=>", "&&", "||", "??", "+", "-", "*", "/", "%", "|", "&", "^",
    "=", "==", "===", "!=", "!==", "<", ">", "<=", ">=", ",", ")", "]", "}", "instanceof",
    "in", "as", "satisfies",
}
# 型別字面值 `{` 只會出現在這些 token 之後；其餘位置的 `{` 視為函式本體
TYPE_LITERAL_PREV = {":", "|", "&", "<", ",", "(", "=>", "[", "?", "=", "keyof", "typeof"}
MAX_TYPE_SCAN = 400


def build_bracket_matches(tokens: List[Token]) -> Dict[int, int]:
    """開括號索引 → 閉括號索引；不配對的括號略過（容錯，不丟例外）。"""
    matches: Dict[int, int] = {}
    stack: List[int] = []
    for index, token in enumerate(tokens):
        if token.type != "p":
            continue
        if token.value in OPENERS:
            stack.append(index)
        elif token.value in (")", "]", "}"):
            while stack and OPENERS[tokens[stack[-1]].value] != token.value:
                stack.pop()
            if stack:
                matches[stack.pop()] = index
    return matches


def is_punct(tokens: List[Token], index: int, *values: str) -> bool:
    return 0 <= index < len(tokens) and tokens[index].type == "p" and tokens[index].value in values


def is_ident(tokens: List[Token], index: int, *values: str) -> bool:
    if not 0 <= index < len(tokens) or tokens[index].type != "id":
        return False
    return not values or tokens[index].value in values


def skip_angle(tokens: List[Token], index: int, matches: Dict[int, int]) -> Optional[int]:
    """index 指向 `<`；回傳對應 `>` 之後的索引，看起來不像泛型時回傳 None。"""
    depth, k = 0, index
    while k < len(tokens) and k - index < 80:
        token = tokens[k]
        if token.type == "p":
            if token.value == "<":
                depth += 1
            elif token.value in (">", ">>", ">>>"):
                depth -= len(token.value)
                if depth < 0:  # `>>` 同時關掉外層泛型：這個 `<` 在別人的型別參數裡
                    return None
                if depth == 0:
                    return k + 1
            elif token.value in OPENERS and k in matches:
                k = matches[k]
            elif token.value in (";", "=>", "&&", "||"):
                return None
        k += 1
    return None


def find_statement_end(tokens: List[Token], start: int, matches: Dict[int, int]) -> int:
    """回傳敘述最後一個 token 的索引（處理 `;`、`,`、外層 `}` 與換行 ASI）。"""
    k = start
    while k < len(tokens):
        token = tokens[k]
        if token.type == "p":
            if token.value in OPENERS:
                if k not in matches:
                    return len(tokens) - 1
                k = matches[k]
            elif token.value in (";", ","):
                return k
            elif token.value in ("}", ")", "]"):
                return k - 1
        nxt = k + 1
        if nxt < len(tokens) and tokens[nxt].line > token.line and _ends_statement(token, tokens[nxt]):
            return k
        k += 1
    return len(tokens) - 1


def _ends_statement(prev: Token, nxt: Token) -> bool:
    prev_continues = prev.type == "p" and prev.value not in (")", "]", "}")
    next_continues = (nxt.type == "p" and nxt.value in CONTINUATION_START) or nxt.type == "jsxend"
    if nxt.type == "id" and nxt.value in CONTINUATION_START:
        next_continues = True
    return not prev_continues and not next_continues


def find_body_open(tokens: List[Token], index: int, matches: Dict[int, int]) -> Optional[int]:
    """index 指向參數 `)` 之後；跳過回傳型別，回傳函式本體 `{` 的索引。"""
    k = index
    limit = min(len(tokens), index + MAX_TYPE_SCAN)
    while k < limit:
        token = tokens[k]
        if token.type == "p":
            if token.value == "{":
                if is_punct(tokens, k - 1, *TYPE_LITERAL_PREV) or is_ident(tokens, k - 1, "keyof", "typeof"):
                    if k not in matches:
                        return None
                    k = matches[k] + 1
                    continue
                return k
            if token.value in ("(", "[") and k in matches:
                k = matches[k] + 1
                continue
            if token.value in (";", "}"):
                return None
        k += 1
    return None


def arrow_function_end(tokens: List[Token], start: int, matches: Dict[int, int]) -> Optional[int]:
    """start 指向初始值第一個 token；若是函式（arrow / function / 包一層的 hook），回傳其 `=>` 或 `function` 索引。"""
    k = start
    if is_ident(tokens, k, "async"):
        k += 1
    if is_ident(tokens, k, "function"):
        return k
    if is_punct(tokens, k, "<"):
        after = skip_angle(tokens, k, matches)
        if after is None:
            return None
        k = after
    if is_ident(tokens, k) and is_punct(tokens, k + 1, "=>"):
        return k + 1
    if is_punct(tokens, k, "(") and k in matches:
        close = matches[k]
        if is_punct(tokens, close + 1, "=>"):
            return close + 1
        if is_punct(tokens, close + 1, ":"):
            return _find_arrow_after_type(tokens, close + 2, matches)
        return None
    call_open = find_wrapped_call_start(tokens, k)
    if call_open >= 0 and _is_function_wrapper(tokens[call_open - 1].value) and not is_punct(tokens, call_open + 1, ")"):
        # `memo(() => ...)`、`useCallback(async () => ...)`：第一個參數是函式就算
        return arrow_function_end(tokens, call_open + 1, matches)
    return None


def _find_arrow_after_type(tokens: List[Token], k: int, matches: Dict[int, int]) -> Optional[int]:
    limit = min(len(tokens), k + MAX_TYPE_SCAN)
    while k < limit:
        if is_punct(tokens, k, "=>"):
            return k
        if is_punct(tokens, k, "(", "[", "{") and k in matches:
            k = matches[k]
        elif is_punct(tokens, k, ";", "="):
            return None
        k += 1
    return None


FUNCTION_WRAPPERS = {"memo", "forwardRef", "useCallback", "observer", "debounce", "throttle", "lazy", "asyncHandler"}


def _is_function_wrapper(name: str) -> bool:
    """只認常見的函式包裝；`items.map(x => ...)` 這類回傳值不是函式。"""
    return name in FUNCTION_WRAPPERS or (name.startswith("with") and name[4:5].isupper())


def find_wrapped_call_start(tokens: List[Token], start: int) -> int:
    """`React.memo(` → 回傳 `(` 的索引；不是呼叫時回傳 -1。"""
    k = start
    while is_ident(tokens, k) and is_punct(tokens, k + 1, "."):
        k += 2
    if is_ident(tokens, k) and is_punct(tokens, k + 1, "("):
        return k + 1
    return -1
