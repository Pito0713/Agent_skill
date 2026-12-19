#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第七輪對抗驗證找到的阻擋項與新回歸（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round8.py
"""

from __future__ import annotations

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


def owners_of(source: str, name: str) -> set:
    facts = extract_js(source, "a.ts")
    return {facts.symbols[r.owner].name if r.owner is not None else None for r in facts.refs if r.name == name}


def py_refs(source: str) -> set:
    facts = extract_python(textwrap.dedent(source), "x.py")
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.kind, r.line) for r in facts.refs}


class BlockerTest(unittest.TestCase):
    def test_generic_type_alias_ends_at_the_line(self):
        self.assertEqual(owners_of("type Fn = () => Promise<void>\nexport class C {\n  run() { go() }\n"
                                   "  f() { this.run() }\n}\n", "go"), {"run"})
        self.assertEqual(owners_of("type Jobs = Array<string>\nexport function f() { go() }\n", "go"), {"f"})
        self.assertEqual(owners_of("type U = A\n  | B\nexport function f() { go() }\n", "go"), {"f"})
        self.assertEqual(owners_of("type F = (x: number) =>\n  Promise<Map<string, number>>\nfunction f() { go() }\n",
                                   "go"), {"f"})

    def test_property_named_like_a_modifier_ends_the_member(self):
        for field in ("x = api.get", "x = api.set", "x = api?.get", "x = api.async"):
            source = f"class C {{\n  {field}\n  run() {{ go() }}\n  f() {{ this.run() }}\n}}\n"
            self.assertEqual(owners_of(source, "go"), {"run"}, field)

    def test_parameters_after_member_endings_shadow_imports(self):
        for field in ('x = document.getElementById("app")!', "x?", "x = api.delete", "x = obj!"):
            self.assertEqual(dispatch_lines(f"class C {{\n  {field}\n  run(dispatch: () => void) {{\n"
                                            "    dispatch()\n  }\n}\n"), [], field)


class RegressionTest(unittest.TestCase):
    def test_decorator_on_the_same_line(self):
        for decorator in ("@dec()", "@dec", "@dec() public"):
            source = f"class C {{\n  {decorator} run() {{ go() }}\n  f() {{ this.run() }}\n}}\n"
            self.assertEqual(owners_of(source, "go"), {"run"}, decorator)

    def test_multiline_ternary_and_operators_in_field_initializers(self):
        self.assertEqual(dispatch_lines("class C {\n  x =\n    flag ?\n    dispatch() : 0\n}\n"), [5])
        self.assertEqual(dispatch_lines("class C {\n  y = a *=\n    dispatch()\n}\n"), [4])
        self.assertEqual(owners_of("class C {\n  x = 1; y?\n  run() { go() }\n}\n", "go"), {"run"})

    def test_negative_literal_after_arrow_or_conditional(self):
        for field in ("Array<() => -1>", "Array<T extends number ? -1 : 0>"):
            self.assertEqual(dispatch_lines(f"class C<T> {{\n  field!: {field}\n"
                                            "  run(dispatch: () => void) { dispatch() }\n}\n"), [], field)

    def test_property_named_this_is_not_the_class(self):
        facts = extract_js("class C {\n  x() {}\n  f(o) {\n    o.this.x()\n  }\n}\n", "a.ts")
        self.assertEqual({r.qualifier for r in facts.refs if r.name == "x" and r.kind == "call"}, {"?"})

    def test_typing_module_aliases(self):
        refs = py_refs('import typing as ty\nfrom models import Order, helper\n'
                       'def f(x: ty.Literal["Order"], y: ty.Annotated[int, "helper()"]):\n    pass\n')
        self.assertFalse({r for r in refs if r[1] in ("Order", "helper")})

    def test_multiline_string_annotation_lines(self):
        refs = py_refs('from typing import Annotated\nfrom models import helper\ndef f(x: """Annotated[\n int,\n'
                       ' helper()\n]"""): pass\n')
        self.assertIn(("f", "helper", "call", 5), refs)


if __name__ == "__main__":
    unittest.main()
