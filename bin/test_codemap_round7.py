#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第六輪對抗驗證找到的阻擋項與新回歸（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round7.py
"""

from __future__ import annotations

import signal
import sys
import textwrap
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

from codemap_lib.js_extract import extract_js  # noqa: E402
from codemap_lib.py_extract import extract_python  # noqa: E402


def dispatch_lines(body: str) -> list:
    """沒被遮蔽、會連到 import 的 dispatch 引用行號（第 1 行是 import）。"""
    source = "import { dispatch } from './store'\n" + textwrap.dedent(body)
    return sorted({r.line for r in extract_js(source, "a.ts").refs if r.name == "dispatch"})


def symbol_names(source: str) -> set:
    return {s.name for s in extract_js(source, "a.ts").symbols}


def py_refs(source: str) -> set:
    facts = extract_python(textwrap.dedent(source), "x.py")
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.kind, r.qualifier)
            for r in facts.refs}


class BlockerTest(unittest.TestCase):
    def test_void_type_alias_does_not_swallow_the_next_declaration(self):
        facts = extract_js("type Fn = () => void\nexport function f() { dispatch() }\n", "a.ts")
        owners = {facts.symbols[r.owner].name for r in facts.refs if r.name == "dispatch" and r.owner is not None}
        self.assertEqual(owners, {"f"})

    def test_member_endings_keep_the_next_method(self):
        for field in ('x = document.getElementById("app")!', "x?", "x = api.delete", "cb!: () => string | void"):
            names = symbol_names(f"class C {{\n  {field}\n  run() {{ go() }}\n  f() {{ this.run() }}\n}}\n")
            self.assertIn("run", names, field)
        self.assertIn("run", symbol_names("class C {\n  x?\n  run = () => go()\n}\n"))
        self.assertEqual(dispatch_lines("class C {\n  cb!: () => string | void\n"
                                        "  run(dispatch: () => void) { dispatch() }\n}\n"), [])

    def test_unfinished_comma_does_not_hang(self):
        def timeout(*_):
            raise TimeoutError("extraction did not finish")
        previous = signal.signal(signal.SIGALRM, timeout)
        signal.alarm(5)
        try:
            extract_js("for (const x of xs) f(x),", "a.ts")
            extract_js("function f(xs) {\n  for (let x of xs) g(x),\n}\n", "a.ts")
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)


class RegressionTest(unittest.TestCase):
    def test_keyword_property_does_not_merge_statements(self):
        facts = extract_js("const api = {delete: 1}\nconst del = api.delete\nconst x = dispatch()\n", "a.ts")
        owners = {facts.symbols[r.owner].name for r in facts.refs if r.name == "dispatch" and r.owner is not None}
        self.assertEqual(owners, {"x"})
        self.assertEqual(dispatch_lines("const f = (dispatch) => dispatch.delete\ndispatch()\n"), [3])

    def test_return_type_named_is(self):
        self.assertIn("f", symbol_names("interface is {}\nfunction f(): is { return go() }\n"))

    def test_property_named_this(self):
        facts = extract_js("class C {\n  delete() {}\n  f(o) {\n    o.this.delete()\n  }\n}\n", "a.ts")
        self.assertNotIn(("delete", "this"), {(r.name, r.qualifier) for r in facts.refs if r.kind == "call"})

    def test_subtraction_is_not_a_negative_literal_type(self):
        self.assertEqual(dispatch_lines("function f(a, b, c, compute, other) {\n  return b ? a < c - 1 >\n"
                                        "    compute(dispatch) : other\n}\n"), [4])

    def test_unary_not_on_the_next_line_is_a_new_statement(self):
        self.assertEqual(dispatch_lines("function f(fn) {\n  let a\n  !fn() && fn(), dispatch\n  dispatch()\n}\n"), [4, 5])

    def test_handler_in_a_nested_class(self):
        refs = py_refs("from models import err\nclass C:\n    try:\n        1 / 0\n    except Exception as err:\n"
                       "        class D:\n            try:\n                1 / 0\n            except Exception:\n"
                       "                err()\n")
        self.assertIn(("D", "err", "call", None), refs)

    def test_typing_alias_does_not_match_other_modules(self):
        refs = py_refs('from typing import Literal as L\nfrom models import Order\nimport models\n'
                       'def f(x: models.L["Order"]):\n    pass\n')
        self.assertIn(("f", "Order", "ref", None), refs)


if __name__ == "__main__":
    unittest.main()
