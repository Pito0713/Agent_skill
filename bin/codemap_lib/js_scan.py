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
LOOP_BODY_KEYWORDS = ("if", "for", "while", "with")
DECLARATION_KEYWORDS = {"function", "export", "declare", "const", "let", "var", "class", "import"}
SEPARATORS = {"sepopen", "sepclose"}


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
    if is_punct(tokens, k, "<"):  # `= <T,>(x) => ...`：泛型 arrow 型別參數裡的逗號不結束宣告
        k = (skip_angle(tokens, k, matches) or k + 1) - 1
    embedded = 0  # JSX 屬性 / template 的 `{...}` 裡：逗號、分號屬於內層運算式
    while k < len(tokens):
        token = tokens[k]
        embedded += (token.type == "sepopen") - (token.type == "sepclose")
        if embedded > 0:
            k += 1
            continue
        if token.type == "p":
            if token.value in OPENERS:
                if k not in matches:
                    return len(tokens) - 1
                k = matches[k]
                token = tokens[k]  # 換行判斷要看閉括號：`f()` 換行後是新敘述，`(` 換行則是延續
            elif token.value in (";", ","):
                return k
            elif token.value in ("}", ")", "]"):
                return k - 1
        nxt = k + 1
        if nxt < len(tokens) and tokens[nxt].line > token.line and _ends_statement(token, tokens[nxt]):
            return k
        k += 1
    return len(tokens) - 1


TYPE_CONTINUATION = ("|", "&", ".", "?", ":", "=>", ",", "=")  # `[`、`<` 開頭的下一行多半是新敘述
TYPE_END_PUNCT = (")", "]", "}", ">", ">>", ">>>")


def find_type_end(tokens: List[Token], start: int, matches: Dict[int, int]) -> int:
    """`type X = ...` 的最後一個 token。`Promise<void>` 的 `>` 是型別結尾，換行就結束（一般敘述會當成比較運算延續）。"""
    k, angle, template = start, 0, 0
    while k < len(tokens):
        token = tokens[k]
        template += (token.type == "sepopen") - (token.type == "sepclose")  # `${...}` 裡換行還沒結束
        if token.type == "p":
            if token.value in OPENERS and k in matches:
                k = matches[k]
                token = tokens[k]
            elif token.value == "<":
                angle += 1
            elif token.value in (">", ">>", ">>>"):
                angle -= len(token.value)
            elif token.value == ";" and angle <= 0:
                return k
            elif token.value in ("}", ")", "]"):
                return k - 1
        nxt = k + 1
        if angle <= 0 and template <= 0 and nxt < len(tokens) and tokens[nxt].line > token.line \
                and _type_ends_at(token, tokens[nxt]):
            return k
        k += 1
    return len(tokens) - 1


def _type_ends_at(last: Token, nxt: Token) -> bool:
    ends = last.type in ("id", "str", "num") or (last.type == "p" and last.value in TYPE_END_PUNCT)
    continues = (nxt.type == "p" and nxt.value in TYPE_CONTINUATION) or (
        nxt.type == "id" and nxt.value in ("extends", "keyof"))
    return ends and not continues and not (last.type == "id" and last.value in ("keyof", "typeof", "extends", "infer"))


def _ends_statement(prev: Token, nxt: Token) -> bool:
    if prev.type in SEPARATORS or nxt.type in SEPARATORS:
        return False  # 還在 template / JSX 的嵌入運算式裡
    prev_continues = prev.type == "p" and prev.value not in (")", "]", "}")
    next_continues = (nxt.type == "p" and nxt.value in CONTINUATION_START) or nxt.type == "jsxend"
    if nxt.type == "id" and nxt.value in CONTINUATION_START:
        next_continues = True
    return not prev_continues and not next_continues


def control_statement_end(tokens: List[Token], k: int, matches: Dict[int, int]) -> int:
    """k 指向一個敘述的開頭；回傳它最後一個 token。`if (...) stmt else stmt`、`for (...) stmt` 會整個包含。"""
    if is_punct(tokens, k, "{") and k in matches:
        return matches[k]
    if is_ident(tokens, k) and is_punct(tokens, k + 1, ":") and not is_ident(tokens, k, "default", "case"):
        return control_statement_end(tokens, k + 2, matches)  # `label: stmt`
    if is_ident(tokens, k, "do"):
        end = control_statement_end(tokens, k + 1, matches)
        paren = end + 2 if is_ident(tokens, end + 1, "while") else None
        if paren in matches:
            close = matches[paren]
            return close + 1 if is_punct(tokens, close + 1, ";") else close
        return end
    if is_ident(tokens, k, "try") and is_punct(tokens, k + 1, "{") and k + 1 in matches:
        end = matches[k + 1]
        while is_ident(tokens, end + 1, "catch", "finally"):
            block = end + 2
            if is_punct(tokens, block, "(") and block in matches:
                block = matches[block] + 1
            if block not in matches:
                break
            end = matches[block]
        return end
    if is_ident(tokens, k, "switch") and k + 1 in matches and matches[k + 1] + 1 in matches:
        return matches[matches[k + 1] + 1]
    if is_ident(tokens, k, *LOOP_BODY_KEYWORDS):
        paren = k + 1 if is_punct(tokens, k + 1, "(") else k + 2  # `for await (`
        if paren in matches:
            end = control_statement_end(tokens, matches[paren] + 1, matches)
            if is_ident(tokens, k, "if") and is_ident(tokens, end + 1, "else"):
                return control_statement_end(tokens, end + 2, matches)
            return end
    end = find_statement_end(tokens, k, matches)
    while is_punct(tokens, end, ","):  # `do a(), b();`：逗號運算式還是同一個敘述
        following = find_statement_end(tokens, end + 1, matches)
        if following <= end:
            break  # 逗號後面沒有東西（未完成的程式碼）：停在逗號，避免原地打轉
        end = following
    return end if end >= k else k


def is_loop_header(tokens: List[Token], keyword: int) -> bool:
    """keyword（const / let / var）是 `for (` 或 `for await (` 標頭裡的宣告。"""
    return is_punct(tokens, keyword - 1, "(") and (
        is_ident(tokens, keyword - 2, "for") or is_ident(tokens, keyword - 3, "for"))


def find_body_open(tokens: List[Token], index: int, matches: Dict[int, int]) -> Optional[int]:
    """index 指向參數 `)` 之後；跳過回傳型別，回傳函式本體 `{` 的索引。"""
    k = index
    limit = min(len(tokens), index + MAX_TYPE_SCAN)
    while k < limit:
        token = tokens[k]
        if token.type == "p":
            if token.value == "{":
                if is_punct(tokens, k - 1, *TYPE_LITERAL_PREV) or is_ident(tokens, k - 1, "keyof", "typeof", "extends") or (
                        is_ident(tokens, k - 1, "is") and is_ident(tokens, k - 2) and not is_punct(tokens, k - 3, "(")):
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
        elif token.type == "id" and token.value in DECLARATION_KEYWORDS:
            return None  # 越過下一個宣告：這個函式沒有本體（overload、declare）
        elif token.type == "id" and _starts_next_member(tokens, k):
            return None  # 沒分號的 overload / abstract：`m(a): void` 換行接下一個成員
        k += 1
    return None


TYPE_OPERATOR_WORDS = ("keyof", "typeof", "is", "extends", "infer", "readonly", "unique", "asserts", "in", "as",
                       "abstract", "new")


def _starts_next_member(tokens: List[Token], k: int) -> bool:
    """回傳型別在上一行已經結束（型別結尾 token），這一行以名稱開頭：是下一個宣告，不是型別的延續。"""
    previous = tokens[k - 1]
    is_member_name = is_punct(tokens, k + 1, "(", "<")  # `is(x) {}` 是叫 is 的方法，不是型別述詞
    if previous.line >= tokens[k].line or (tokens[k].value in TYPE_OPERATOR_WORDS and not is_member_name):
        return False
    if previous.type == "id":
        return previous.value not in TYPE_OPERATOR_WORDS
    return previous.type in ("str", "num") or (
        previous.type == "p" and previous.value in (")", "]", "}", ">", ">>", ">>>"))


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
