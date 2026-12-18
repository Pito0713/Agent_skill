"""JS/TS 抽取：宣告（含 token 範圍）→ 引用 → 依範圍指派 owner。"""

from __future__ import annotations

from typing import Dict, List, Optional, Set, Tuple

from .js_imports import is_statement_start, parse_module_statements
from .js_lexer import Token, tokenize
from .js_scan import (
    arrow_function_end, build_bracket_matches, find_body_open, find_statement_end,
    is_ident, is_punct, skip_angle,
)
from .model import FileFacts, Ref, Symbol

NOT_CALLABLE = {
    "if", "for", "while", "switch", "catch", "function", "return", "typeof", "super", "import",
    "require", "with", "await", "yield", "delete", "void", "in", "of", "instanceof", "do", "else",
    "case", "as", "satisfies", "keyof", "new", "this", "async", "constructor", "throw",
}
KEYWORDS = NOT_CALLABLE | {
    "const", "let", "var", "class", "interface", "type", "enum", "export", "default", "from",
    "true", "false", "null", "undefined", "try", "finally", "break", "continue", "extends",
    "implements", "public", "private", "protected", "readonly", "static", "declare", "abstract",
    "override", "get", "set", "string", "number", "boolean", "any", "unknown", "never", "object",
}
MEMBER_MODIFIERS = {"public", "private", "protected", "static", "readonly", "async", "override", "abstract", "get", "set", "declare"}
ROUTE_METHODS = {"get", "post", "put", "patch", "delete", "all", "head", "options"}
OWNER_KINDS = {"function", "method", "class", "route", "constant", "variable"}
# 只有 import 這些 server 框架的檔案才把 `x.post('/path', ...)` 當成 route；
# 否則前端的 API client 呼叫（`api.post('/orders', body)`）會被誤認
SERVER_MODULES = ("express", "fastify", "koa", "@koa/router", "koa-router", "hono", "restify", "polka")


class _Extractor:
    def __init__(self, tokens: List[Token], has_server_framework: bool = False) -> None:
        self.t = tokens
        self.has_server_framework = has_server_framework
        self.m = build_bracket_matches(tokens)
        self.symbols: List[Symbol] = []
        self.refs: List[Ref] = []
        self.ranges: List[Tuple[int, int, int]] = []  # (起, 迄, symbol 索引)
        self.skip: List[Tuple[int, int]] = []
        self.decl_names: Set[int] = set()
        self.class_bodies: Dict[int, int] = {}  # 類別本體 `{` 索引 → class symbol 索引

    # ---- 共用 ----
    def add_symbol(self, name_idx: int, kind: str, start: int, end: int, parent: Optional[int] = None) -> int:
        exported, default = self.export_flags(start)
        line = self.t[name_idx].line
        self.symbols.append(Symbol(self.t[name_idx].value, kind, line, self.t[end].line, parent, exported, default))
        self.decl_names.add(name_idx)
        if kind in OWNER_KINDS:
            self.ranges.append((start, end, len(self.symbols) - 1))
        return len(self.symbols) - 1

    def export_flags(self, start: int) -> Tuple[bool, bool]:
        """start 是含修飾字的宣告起點（_decl_start），`export` / `default` 就在開頭。"""
        exported = is_ident(self.t, start, "export")
        return exported, exported and is_ident(self.t, start + 1, "default")

    # ---- 宣告 ----
    def collect_declarations(self) -> None:
        if self.has_server_framework:
            self.collect_routes()  # 先建 route 範圍，handler 內的區域變數才不會被當成頂層
        for i, tok in enumerate(self.t):
            if tok.type != "id" or is_punct(self.t, i - 1, ".", "?."):
                continue
            value = tok.value
            if value == "function" and is_ident(self.t, i + 1):
                self.declare_function(i, i + 1)
            elif value == "class" and is_ident(self.t, i + 1) and self.t[i + 1].value not in ("extends", "implements"):
                self.declare_class(i)
            elif value in ("interface", "enum") and is_ident(self.t, i + 1) and is_statement_start(self.t, self._decl_start(i)):
                self.declare_block(i, "interface" if value == "interface" else "enum")
            elif value == "type" and is_ident(self.t, i + 1) and is_punct(self.t, i + 2, "=", "<") and is_statement_start(self.t, self._decl_start(i)):
                end = find_statement_end(self.t, i + 3, self.m)
                self.add_symbol(i + 1, "type_alias", self._decl_start(i), end)
                self.skip.append((i, end))
            elif value in ("const", "let", "var") and is_ident(self.t, i + 1) and is_punct(self.t, i + 2, "=", ":"):
                self.declare_variable(i)

    def _decl_start(self, index: int) -> int:
        k = index
        while is_ident(self.t, k - 1, "export", "declare", "default", "abstract", "async"):
            k -= 1
        return k

    def declare_function(self, keyword: int, name_idx: int, kind: str = "function", parent: Optional[int] = None) -> None:
        k = name_idx + 1
        if is_punct(self.t, k, "<"):
            k = skip_angle(self.t, k, self.m) or k
        if not is_punct(self.t, k, "(") or k not in self.m:
            return
        body = find_body_open(self.t, self.m[k] + 1, self.m)
        if body is None or body not in self.m:
            return
        self.add_symbol(name_idx, kind, self._decl_start(keyword), self.m[body], parent)

    def declare_class(self, keyword: int) -> None:
        k = keyword + 2
        while k < len(self.t) and not is_punct(self.t, k, "{"):
            k += 1
        if k not in self.m:
            return
        index = self.add_symbol(keyword + 1, "class", self._decl_start(keyword), self.m[k])
        self.class_bodies[k] = index
        self.heritage_refs(keyword + 2, k, index)
        self.declare_members(k, index)

    def heritage_refs(self, start: int, end: int, owner: int) -> None:
        kind = None
        for k in range(start, end):
            if is_ident(self.t, k, "extends", "implements"):
                kind = self.t[k].value
            elif kind and is_ident(self.t, k) and not is_punct(self.t, k + 1, "."):
                if not is_punct(self.t, k - 1, "<"):
                    self.refs.append(Ref(self.t[k].value, kind, self.t[k].line, owner))
            if is_punct(self.t, k, "<"):
                kind = kind if kind != "extends" else None

    def declare_members(self, body: int, class_index: int) -> None:
        k, end = body + 1, self.m[body]
        while k < end:
            if is_punct(self.t, k, "{", "(", "[") and k in self.m:
                k = self.m[k] + 1
                continue
            if is_ident(self.t, k) and self.t[k].value not in MEMBER_MODIFIERS | {"constructor"} and self._member_start(k):
                after = k + 1
                if is_punct(self.t, after, "<"):
                    after = skip_angle(self.t, after, self.m) or after
                if is_punct(self.t, after, "("):
                    self.declare_function(k, k, "method", class_index)
                elif is_punct(self.t, after, "=") and arrow_function_end(self.t, after + 1, self.m) is not None:
                    stop = find_statement_end(self.t, after + 1, self.m)
                    self.add_symbol(k, "method", k, stop, class_index)
            k += 1

    def _member_start(self, k: int) -> bool:
        prev = k - 1
        while is_ident(self.t, prev) and self.t[prev].value in MEMBER_MODIFIERS:
            prev -= 1
        return is_punct(self.t, prev, "{", ";", "}") or self.t[prev].line < self.t[k].line

    def declare_block(self, keyword: int, kind: str) -> None:
        k = keyword + 2
        while k < len(self.t) and not is_punct(self.t, k, "{", ";"):
            k += 1
        if k not in self.m:
            return
        index = self.add_symbol(keyword + 1, kind, self._decl_start(keyword), self.m[k])
        if kind == "interface":
            self.heritage_refs(keyword + 2, k, index)
        self.skip.append((keyword, self.m[k]))

    def declare_variable(self, keyword: int) -> None:
        name_idx = keyword + 1
        eq: Optional[int] = name_idx + 1
        if is_punct(self.t, eq, ":"):  # 有型別註記：往後找 `=`
            eq = self._find_assign(name_idx + 2)
            if eq is None:
                return
        end = find_statement_end(self.t, eq + 1, self.m)
        is_function = arrow_function_end(self.t, eq + 1, self.m) is not None
        top_level = not any(s <= keyword <= e for s, e, _ in self.ranges)
        if not is_function and not top_level:
            return
        name = self.t[name_idx].value
        kind = "function" if is_function else ("constant" if name.upper() == name else "variable")
        if is_ident(self.t, eq + 1, "class"):
            kind = "class"
        self.add_symbol(name_idx, kind, self._decl_start(keyword), max(end, name_idx))

    def _find_assign(self, k: int) -> Optional[int]:
        limit = min(len(self.t), k + 200)
        while k < limit:
            if is_punct(self.t, k, "="):
                return k
            if is_punct(self.t, k, "{", "(", "[") and k in self.m:
                k = self.m[k]
            elif is_punct(self.t, k, ";"):
                return None
            k += 1
        return None

    def collect_routes(self) -> None:
        """Express 風格：`router.post('/x', ...)` → route；`app.use('/p', router)` → mount。"""
        for i, tok in enumerate(self.t):
            if not (is_ident(self.t, i) and is_punct(self.t, i + 1, ".") and is_ident(self.t, i + 2)):
                continue
            method = self.t[i + 2].value
            if not is_punct(self.t, i + 3, "(") or i + 3 not in self.m:
                continue
            arg = i + 4
            if arg >= len(self.t) or self.t[arg].type != "str" or not self.t[arg].value.startswith("/"):
                continue
            close = self.m[i + 3]
            if method in ROUTE_METHODS:
                self.decl_names.add(i)  # receiver（router）不算 route 的引用
                self.symbols.append(Symbol(f"{method.upper()} {self.t[arg].value}", "route", tok.line, self.t[close].line))
                self.ranges.append((i, close, len(self.symbols) - 1))
            elif method == "use" and is_ident(self.t, close - 1) and is_punct(self.t, close - 2, ","):
                self.refs.append(Ref(self.t[close - 1].value, "mount", tok.line, None, None, self.t[arg].value))

    # ---- 引用 ----
    def collect_refs(self, skip_ranges: List[Tuple[int, int]]) -> List[Tuple[int, Ref]]:
        skipped = bytearray(len(self.t))
        for start, end in self.skip + skip_ranges:
            for k in range(max(0, start), min(end + 1, len(self.t))):
                skipped[k] = 1
        found: List[Tuple[int, Ref]] = []
        for i, tok in enumerate(self.t):
            if skipped[i] or i in self.decl_names:
                continue
            if tok.type == "jsx":
                name = tok.value.split(".")[-1]
                if name[:1].isupper():
                    found.append((i, Ref(name, "render", tok.line)))
            elif tok.type == "id" and tok.value not in KEYWORDS:
                ref = self.ref_at(i)
                if ref is not None:
                    found.append((i, ref))
        return found

    def ref_at(self, i: int) -> Optional[Ref]:
        tok = self.t[i]
        after_dot = is_punct(self.t, i - 1, ".", "?.")
        call_paren = i + 1
        if is_punct(self.t, call_paren, "<"):
            call_paren = skip_angle(self.t, call_paren, self.m) or call_paren
        if is_punct(self.t, call_paren, "?."):
            call_paren += 1
        if is_punct(self.t, call_paren, "(") and tok.value not in NOT_CALLABLE:
            kind = "new" if is_ident(self.t, i - 1, "new") else "call"
            return Ref(tok.value, kind, tok.line, None, self.qualifier(i) if after_dot else None)
        if after_dot or is_punct(self.t, i + 1, ":") and is_punct(self.t, i - 1, "{", ","):
            return None  # 屬性存取或物件 key
        return Ref(tok.value, "ref", tok.line)

    def qualifier(self, i: int) -> str:
        prev = i - 2
        if is_ident(self.t, prev):
            return self.t[prev].value
        return "?"  # `foo().bar()`、`a[0].b()`：接收者型別不明

    # ---- owner ----
    def assign_owners(self, found: List[Tuple[int, Ref]]) -> None:
        ranges = sorted(self.ranges, key=lambda r: (r[0], -r[1]))
        stack: List[Tuple[int, int, int]] = []
        pointer = 0
        seen_refs: Set[Tuple[Optional[int], str]] = set()
        for index, ref in sorted(found, key=lambda item: item[0]):
            while pointer < len(ranges) and ranges[pointer][0] <= index:
                stack.append(ranges[pointer])
                pointer += 1
            while stack and stack[-1][1] < index:
                stack.pop()
            ref.owner = stack[-1][2] if stack else None
            if ref.kind == "ref":  # 單純引用每個 owner 只記一次
                key = (ref.owner, ref.name)
                if key in seen_refs:
                    continue
                seen_refs.add(key)
            self.refs.append(ref)


def extract_js(source: str, path: str) -> FileFacts:
    language = "typescript" if path.endswith((".ts", ".tsx", ".mts", ".cts")) else "javascript"
    allow_jsx = not path.endswith((".ts", ".mts", ".cts"))
    tokens = tokenize(source, allow_jsx)
    extractor = _Extractor(tokens)
    module = parse_module_statements(tokens, extractor.m)
    extractor.has_server_framework = any(
        item.module == name or item.module.startswith(name + "/") for item in module.imports for name in SERVER_MODULES
    )
    extractor.collect_declarations()
    found = extractor.collect_refs(module.skip_ranges)
    extractor.assign_owners(found)
    for symbol in extractor.symbols:
        if symbol.name in module.exported_names:
            symbol.is_exported = True
        if symbol.name == module.default_export_name:
            symbol.is_exported = symbol.is_default_export = True
    return FileFacts(language, extractor.symbols, extractor.refs, module.imports)
