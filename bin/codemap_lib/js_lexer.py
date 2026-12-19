"""JS/TS/JSX tokenizer：去掉註解、字串內容與 JSX 文字，只留抽取需要的 token。

不是完整 parser。目的是讓後續的樣式比對不會被字串、註解、regex、JSX 文字
（例如 `<p>Don't</p>` 的單引號）誤導。
"""

from __future__ import annotations

from typing import List, NamedTuple

from .js_jsx_guard import is_type_parameter_list


class Token(NamedTuple):
    type: str  # id / str / num / p / regex / jsx / jsxend / sepopen / sepclose
    value: str
    line: int


PUNCTUATORS = sorted(
    [
        "=>", "...", "?.", "??=", "??", "===", "!==", "==", "!=", "<=", ">=", "&&=", "||=",
        "&&", "||", "++", "--", "+=", "-=", "*=", "/=", "%=", "**", "<<", ">>>", ">>",
        "{", "}", "(", ")", "[", "]", ";", ",", "<", ">", "+", "-", "*", "/", "%",
        "&", "|", "^", "!", "~", "?", ":", "=", ".", "@", "#",
    ],
    key=len,
    reverse=True,
)
# 這些 token 之後出現的 `/` 是 regex、`<` 可能是 JSX
EXPRESSION_START_PUNCT = {
    "(", "[", "{", ",", ";", ":", "=", "!", "&", "|", "?", "+", "-", "*", "%", "<", ">",
    "~", "^", "=>", "&&", "||", "??", "==", "===", "!=", "!==", "+=", "-=", "*=", "/=",
    "%=", "&&=", "||=", "??=", "...",
}
EXPRESSION_START_KEYWORDS = {
    "return", "typeof", "instanceof", "in", "of", "new", "delete", "void", "throw",
    "case", "do", "else", "yield", "await", "default",
}


def _is_ident_start(ch: str) -> bool:
    return ch.isalpha() or ch in "_$" or ord(ch) > 127


def _is_ident_char(ch: str) -> bool:
    return ch.isalnum() or ch in "_$" or ord(ch) > 127


class _Lexer:
    def __init__(self, source: str, allow_jsx: bool) -> None:
        self.src = source
        self.n = len(source)
        self.i = 0
        self.line = 1
        self.allow_jsx = allow_jsx
        self.tokens: List[Token] = []
        # frame：["code", 未閉合的 { 數] / ["tmpl"] / ["jsx", 已開啟元素數, "tag"|"children"]
        self.stack: list = [["code", 0]]

    def open_expression(self) -> None:
        """進入 `${`、JSX 的 `{`：之後的 `<` 可能是 JSX、`/` 是 regex。"""
        self.stack.append(["code", 0])
        self.emit("sepopen", "", self.line)

    # ---- 共用 ----
    def emit(self, kind: str, value: str, line: int) -> None:
        self.tokens.append(Token(kind, value, line))

    def advance_to(self, end: int) -> None:
        self.line += self.src.count("\n", self.i, end)
        self.i = end

    def expression_may_start(self) -> bool:
        if not self.tokens:
            return True
        last = self.tokens[-1]
        if last.type == "sepopen":
            return True
        if last.type == "p":
            return last.value in EXPRESSION_START_PUNCT
        return last.type == "id" and last.value in EXPRESSION_START_KEYWORDS

    def skip_quoted(self, quote: str, allow_escape: bool = True) -> str:
        start = self.i
        j = self.i + 1
        while j < self.n:
            ch = self.src[j]
            if allow_escape and ch == "\\":
                j += 2
                continue
            if ch == quote or (ch == "\n" and quote != "`" and allow_escape):
                break
            j += 1
        value = self.src[start + 1 : j]
        self.advance_to(min(j + 1, self.n))
        return value

    # ---- 模式 ----
    def run(self) -> List[Token]:
        while self.i < self.n:
            mode = self.stack[-1][0]
            if mode == "code":
                self.step_code()
            elif mode == "tmpl":
                self.step_template()
            elif self.stack[-1][2] == "tag":
                self.step_jsx_tag()
            else:
                self.step_jsx_children()
        return self.tokens

    def step_code(self) -> None:
        src, i, ch = self.src, self.i, self.src[self.i]
        if ch == "\n":
            self.line += 1
            self.i += 1
        elif ch.isspace():
            self.i += 1
        elif src.startswith("//", i):
            end = src.find("\n", i)
            self.i = self.n if end == -1 else end
        elif src.startswith("/*", i):
            end = src.find("*/", i + 2)
            self.advance_to(self.n if end == -1 else end + 2)
        elif ch in "'\"":
            line = self.line
            self.emit("str", self.skip_quoted(ch), line)
        elif ch == "`":
            self.i += 1
            self.stack.append(["tmpl", self.line, []])
        elif _is_ident_start(ch):
            j = i + 1
            while j < self.n and _is_ident_char(src[j]):
                j += 1
            self.emit("id", src[i:j], self.line)
            self.i = j
        elif ch.isdigit() or (ch == "." and i + 1 < self.n and src[i + 1].isdigit()):
            j = i + 1
            while j < self.n and (src[j].isalnum() or src[j] in "._"):
                j += 1
            self.emit("num", src[i:j], self.line)
            self.i = j
        elif ch == "/" and self.expression_may_start():
            self.read_regex()
        elif ch == "<" and self.allow_jsx and self.expression_may_start() and self.jsx_can_open():
            self.i += 1
            self.stack.append(["jsx", 0, "tag"])
            self.read_jsx_tag_name()
        else:
            self.read_punct()

    def read_punct(self) -> None:
        for punct in PUNCTUATORS:
            if self.src.startswith(punct, self.i):
                break
        else:
            punct = self.src[self.i]
        frame = self.stack[-1]
        if punct == "{":
            frame[1] += 1
        elif punct == "}":
            if frame[1] == 0 and len(self.stack) > 1:
                self.stack.pop()  # 結束 ${...} 或 JSX 的 {...}
                # 分隔相鄰的 JSX 屬性：`a={f}` 之後的 `b={() => 1}` 不能讓 f 看起來像 f()
                self.emit("sepclose", "", self.line)
                self.i += 1
                return
            frame[1] = max(0, frame[1] - 1)
        self.emit("p", punct, self.line)
        self.i += len(punct)

    def read_regex(self) -> None:
        j, in_class = self.i + 1, False
        while j < self.n and self.src[j] != "\n":
            ch = self.src[j]
            if ch == "\\":
                j += 2
                continue
            if ch == "[":
                in_class = True
            elif ch == "]":
                in_class = False
            elif ch == "/" and not in_class:
                break
            j += 1
        j += 1
        while j < self.n and self.src[j].isalpha():
            j += 1
        self.emit("regex", "", self.line)
        self.advance_to(min(j, self.n))

    def step_template(self) -> None:
        frame = self.stack[-1]
        src, j = self.src, self.i
        while j < self.n:
            ch = src[j]
            if ch == "\\":
                j += 2
                continue
            if ch == "`":
                frame[2].append(src[self.i : j])
                # 沒有 ${} 的 template 視同字串（route、module 路徑）；有 ${} 的發空字串當作值。
                # 行號用結尾行，多行 template（SQL）之後的 ASI 判斷才正確
                value = frame[2][0] if len(frame[2]) == 1 else ""
                self.stack.pop()
                self.advance_to(j + 1)
                self.emit("str", value, self.line)
                return
            if src.startswith("${", j):
                frame[2].extend([src[self.i : j], ""])
                self.advance_to(j + 2)
                self.open_expression()
                return
            j += 1
        self.advance_to(self.n)

    # ---- JSX ----
    def jsx_can_open(self) -> bool:
        nxt = self.src[self.i + 1 : self.i + 2]
        if nxt == ">":
            return True
        if nxt == "" or not _is_ident_start(nxt):
            return False
        return not is_type_parameter_list(self.src, self.i)

    def read_jsx_tag_name(self) -> None:
        j = self.i
        while j < self.n and (_is_ident_char(self.src[j]) or self.src[j] in ".-:"):
            j += 1
        name = self.src[self.i : j]
        if name:
            self.emit("jsx", name, self.line)
        self.i = j

    def step_jsx_tag(self) -> None:
        frame, src, ch = self.stack[-1], self.src, self.src[self.i]
        if ch == "\n":
            self.line += 1
            self.i += 1
        elif ch.isspace() or ch == "=":
            self.i += 1
        elif ch in "'\"":
            self.skip_quoted(ch, allow_escape=False)
        elif ch == "{":
            self.i += 1
            self.open_expression()
        elif src.startswith("/>", self.i):
            self.i += 2
            self.close_jsx_element(frame, opened=False)
        elif ch == ">":
            self.i += 1
            frame[1] += 1
            frame[2] = "children"
        else:
            j = self.i + 1
            while j < self.n and (_is_ident_char(src[j]) or src[j] in "-:"):
                j += 1
            self.i = j

    def step_jsx_children(self) -> None:
        frame, src = self.stack[-1], self.src
        j = self.i
        while j < self.n and src[j] not in "<{":
            j += 1
        self.advance_to(j)
        if j >= self.n:
            return
        if src[j] == "{":
            self.i += 1
            self.open_expression()
        elif src.startswith("</", j):
            end = src.find(">", j)
            self.advance_to(self.n if end == -1 else end + 1)
            self.close_jsx_element(frame, opened=True)
        else:
            self.i += 1
            frame[2] = "tag"
            self.read_jsx_tag_name()

    def close_jsx_element(self, frame: list, opened: bool) -> None:
        if opened:
            frame[1] -= 1
        if frame[1] <= 0:
            self.stack.pop()
            self.emit("jsxend", "", self.line)  # 之後的 `/` 是除號、`<` 是比較
        else:
            frame[2] = "children"


def tokenize(source: str, allow_jsx: bool) -> List[Token]:
    return _Lexer(source, allow_jsx).run()
