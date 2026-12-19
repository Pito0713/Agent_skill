"""TSX 裡 `<名稱` 不是 JSX 的情況：泛型函式型別 `<T>(x: T) => T`、泛型 arrow `<T,>` / `<T = X>` / `<const T,>`。

lexer 一旦把 `<T>` 當成 JSX 開標籤，後面整份檔案都會被當成 JSX 文字，宣告與呼叫全部消失。
只採用局部、確定的訊號（JSX 標籤不可能長這樣），判斷不了就照舊當 JSX：
不看檔案其他地方（同名結束標籤、字串內容會讓無關的程式互相影響，對抗驗證第十輪的教訓）。
"""

from __future__ import annotations

import re

_NAME = re.compile(r"[A-Za-z_$][\w$]*")
_COMMENT = re.compile(r"/\*.*?\*/|//[^\n]*", re.S)
TYPE_PARAMETER_MODIFIERS = ("const", "in", "out")
# `<const T,>`、`<in T>`、`<out T extends U>`：修飾字後面是型別參數的形狀；`<out a={1}/>` 是 JSX 屬性
_MODIFIED_PARAMETER = re.compile(r"\s+[A-Za-z_$][\w$]*\s*(,|>|extends\s|=(?!\s*[{\"']))")
LOOKAHEAD = 600
PAIRS = {"(": ")", "[": "]", "{": "}", "<": ">"}


def is_type_parameter_list(src: str, index: int) -> bool:
    """src[index] 是 `<`、後面接名稱：回傳 True 表示這是型別參數串列，不是 JSX 開標籤。"""
    match = _NAME.match(src, index + 1)
    if not match:
        return False
    rest = _COMMENT.sub(" ", src[match.end() : match.end() + LOOKAHEAD])
    after = rest.lstrip()
    if after[:1] in (",", "="):
        return True  # `<T,>`、`<T = {}>`：JSX 標籤名稱後面不會直接接 `,` 或 `=`
    if match.group(0) in TYPE_PARAMETER_MODIFIERS and _MODIFIED_PARAMETER.match(rest):
        return True
    close = _balanced_end(src, index, "<")
    if close is None:
        return False
    params = _skip_space(src, close + 1)
    if src[params : params + 1] != "(":
        return False
    end = _balanced_end(src, params, "(")
    if end is None:
        return False
    following = _skip_space(src, end + 1)
    return src.startswith("=>", following) or src[following : following + 1] == ":"  # `<T>(x: T) => T`、`<T>(x): T`


def _skip_comment(src: str, k: int) -> int:
    """k 是註解開頭時回傳註解之後的索引，否則原樣回傳（註解裡的引號、括號不算數）。"""
    if src.startswith("/*", k):
        end = src.find("*/", k + 2)
        return len(src) if end < 0 else end + 2
    if src.startswith("//", k):
        end = src.find("\n", k)
        return len(src) if end < 0 else end + 1
    return k


def _skip_space(src: str, k: int) -> int:
    limit = min(len(src), k + LOOKAHEAD)
    while k < limit:
        after = _skip_comment(src, k)
        if after != k:
            k = after
        elif src[k].isspace():
            k += 1
        else:
            break
    return k


def _balanced_end(src: str, start: int, opener: str) -> "int | None":
    """src[start] 是 opener；回傳對應閉合字元的索引（略過字串與 `=>` 的 `>`），找不到回傳 None。"""
    stack, k, limit = [PAIRS[opener]], start + 1, min(len(src), start + LOOKAHEAD)
    while k < limit:
        after = _skip_comment(src, k)
        if after != k:
            k = after
            continue
        ch = src[k]
        if ch in "\"'`":
            end = src.find(ch, k + 1)
            if end < 0:
                return None
            k = end + 1
            continue
        if ch == "=" and src.startswith("=>", k):
            k += 2
            continue
        if ch in PAIRS:
            stack.append(PAIRS[ch])
        elif ch in ")]}>":
            if ch != stack[-1]:
                return None
            stack.pop()
            if not stack:
                return k
        elif ch == ";" and stack[-1] != "}":
            return None  # 物件型別 `{ a: T; b: T }` 裡的分號是成員分隔；外面的分號代表敘述已經結束
        k += 1
    return None
