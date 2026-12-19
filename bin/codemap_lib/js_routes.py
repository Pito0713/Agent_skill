"""Express 風格的 route 抽取（給 JS 抽取器繼承）：`router.post('/x', ...)` → route 符號，`app.use('/p', router)` → mount。"""

from __future__ import annotations

from .js_scan import is_ident, is_punct
from .js_words import ROUTE_METHODS
from .model import Ref, Symbol


class RouteMixin:
    """使用抽取器的 t（tokens）、m（括號配對）、symbols、ranges、refs、decl_names、route_receivers。"""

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
                self.route_receivers[len(self.symbols) - 1] = tok.value
            elif method == "use" and is_ident(self.t, close - 1) and is_punct(self.t, close - 2, ","):
                self.refs.append(Ref(self.t[close - 1].value, "mount", tok.line, None, None, self.t[arg].value))

    def link_routes_to_routers(self) -> None:
        """route 的 parent 設為同檔的頂層 router 變數：同檔多個 router 時，mount 只標記被掛的那個。"""
        top_level = {sym.name: index for index, sym in enumerate(self.symbols) if sym.parent is None and sym.kind != "route"}
        for route, receiver in self.route_receivers.items():
            if receiver in top_level:
                self.symbols[route].parent = top_level[receiver]
