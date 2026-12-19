"""JS/TS 換行判斷：一行的最後一個 token 之後，運算式是否延續到下一行；`>` 是泛型結尾還是比較運算。

class 成員判定（js_extract）與參數範圍（js_bindings）共用，兩邊規則一致才不會一邊認成新成員、一邊認成延續。
"""

from __future__ import annotations

from typing import List

from .js_lexer import Token
from .js_scan import is_ident, is_punct
from .js_words import CONTINUING_OPERATORS, MEMBER_MODIFIERS

MAX_LOOKBACK = 50

# `let a!: T` 是明確賦值斷言
# 前一行以這些字結尾時，下一行還是同一個運算式（`flag ? await\n compute(x)`）
EXPRESSION_KEYWORDS = ("await", "yield", "typeof", "new", "in", "of", "instanceof", "delete", "return",
                       "case", "throw", "extends", "keyof")  # 不含 void：`cb!: () => void` 換行是下一個成員
# 泛型 `<...>` 裡可能出現的 token；出現 `+`、`&&` 這類運算子就是比較運算，不是型別
GENERIC_PUNCT = (".", ",", "[", "]", "<", ">", ">>", ">>>", "|", "&", "(", ")", "=>", "?", ":", "{", "}", ";", "...")


def line_continues(tokens: List[Token], index: int, depth: int = 0) -> bool:
    """tokens[index] 是一行的最後一個 token：運算式是否延續到下一行。class 成員判定與參數範圍共用這條規則。

    白名單：`x!`、`x?`、`api.delete`、`() => void`、`Array<T>` 都是合法的成員結尾，不能當成延續。
    """
    token = tokens[index]
    if token.type == "id":
        if is_punct(tokens, index - 1, ".", "?."):
            return False  # `api.delete`、`api.get`：屬性名稱，不是關鍵字
        if token.value == "void":  # `() => void` 是型別結尾；`flag ? void` 是運算子
            return not is_punct(tokens, index - 1, "=>", ":", "|", "&", ",", "<")
        return token.value in EXPRESSION_KEYWORDS
    if token.type != "p":
        return False
    if token.value in (">", ">>", ">>>"):
        return not _closes_generic(tokens, index)
    if token.value == "?":  # `flag ?` 是三元；`x?`（名稱自成一個成員）是可選欄位
        # 往前追的層數設上限：數百個連續的 `x?` 不能把遞迴堆疊用完；追不完就當成可選欄位
        return depth < MAX_LOOKBACK and not (is_ident(tokens, index - 1) and starts_member(tokens, index - 1, depth + 1))
    return token.value in CONTINUING_OPERATORS


def starts_member(tokens: List[Token], k: int, depth: int = 0) -> bool:
    """名稱 k 前面（略過修飾字）是 `{ ; }` 或上一行已結束：它是一個成員的開頭。"""
    prev = k - 1
    while is_ident(tokens, prev, *MEMBER_MODIFIERS) and not is_punct(tokens, prev - 1, ".", "?."):
        prev -= 1
    if prev < 0 or is_punct(tokens, prev, "{", ";", "}"):
        return True
    return tokens[prev].line < tokens[k].line and not line_continues(tokens, prev, depth)


def _closes_generic(tokens: List[Token], index: int) -> bool:
    """`field: Array<number>` 結尾的 `>`：對應的 `<` 接在名稱後面、中間只有型別會用的 token，是型別不是比較運算。"""
    if not is_punct(tokens, index, ">", ">>", ">>>"):
        return False
    before = before_angle(tokens, index)
    if before < 0 or not is_ident(tokens, before):
        return False
    depth = 0  # 括號要成對、`;` 只能在物件型別裡：否則 `<` 和 `>` 分屬不同敘述（`if (a < b) ...; c >`）
    for j in range(before + 2, index):
        token = tokens[j]
        if token.type in ("id", "str", "num", "sepopen", "sepclose"):  # 含 template literal type
            continue
        if token.type == "p" and token.value in ("-", "+") and (is_punct(tokens, j + 1, "?") or is_ident(tokens, j + 1, "readonly")):
            continue  # 映射型別的 `-?` / `+?` / `-readonly`
        if token.type == "p" and token.value == "-" and (is_ident(tokens, j - 1, "extends") or (
                tokens[j - 1].type == "num" and tokens[j - 1].value[-1:] in ("e", "E"))):
            continue  # `T extends -1 ? ...`、`Array<1e-3>`
        if token.type == "p" and token.value == "=" and is_ident(tokens, j - 1) and (
                is_punct(tokens, j - 2, "<", "<<", ",") or _after_constraint(tokens, j - 1)):
            continue  # 型別參數預設值 `<T = string>`、`<T extends U = V>`；`x = …` 是賦值，不是型別
        if token.type == "p" and token.value == "<<":
            continue  # `Array<<T>(x: T) => T>`：兩個 `<` 被 lexer 合成一個 token
        negative_literal = token.value == "-" and tokens[j + 1].type == "num" and tokens[j - 1].type == "p" \
            and tokens[j - 1].value in ("<", "|", "&", ",", "[", "(", ":", "=>", "?")  # `Array<1 | -1>`；`c - 1` 是減法
        if token.type != "p" or (token.value not in GENERIC_PUNCT and not negative_literal):
            return False
        depth += token.value in ("(", "[", "{")
        depth -= token.value in (")", "]", "}")
        if depth < 0 or (token.value == ";" and depth == 0):
            return False
    return True


def _after_constraint(tokens: List[Token], k: int) -> bool:
    """k 是 `=` 前面的名稱：`T extends U = V` 的 U（往前找到 extends，中間只有型別名稱與 `.`）。"""
    while k > 0 and (tokens[k].type == "id" or is_punct(tokens, k, ".")) and not is_ident(tokens, k, "extends"):
        k -= 1
    return is_ident(tokens, k, "extends")


def before_angle(tokens: List[Token], close: int) -> int:
    """close 指向泛型結尾的 `>`；回傳對應 `<` 前一個 token 的索引。"""
    depth = 0
    for k in range(close, -1, -1):
        if is_punct(tokens, k, ">", ">>", ">>>"):
            depth += len(tokens[k].value)
        elif is_punct(tokens, k, "<", "<<"):
            depth -= len(tokens[k].value)
            if depth <= 0:
                return k - 1
    return -1
