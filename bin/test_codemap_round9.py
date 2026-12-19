#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第八輪對抗驗證找到的阻擋項與新回歸（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round9.py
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

HEADER = "import { dispatch } from './store'\n"


def extract(body: str, path: str = "a.ts"):
    return extract_js(HEADER + textwrap.dedent(body), path)


def dispatch_refs(body: str, path: str = "a.ts") -> list:
    """(行號, owner) 的清單：沒被遮蔽、會連到 import 的 dispatch 引用。"""
    facts = extract(body, path)
    return sorted({(r.line, facts.symbols[r.owner].name if r.owner is not None else None)
                   for r in facts.refs if r.name == "dispatch"})


class BlockerTest(unittest.TestCase):
    def test_tsx_generic_function_type_alias(self):
        body = ("type Fetcher = <T>(url: string) => Promise<T>;\n\nexport function load() {\n  dispatch()\n}\n\n"
                "export class C {\n  run() { dispatch() }\n  f() { this.run() }\n}\n")
        self.assertEqual(dispatch_refs(body, "a.tsx"), [(5, "load"), (9, "run")])
        self.assertEqual(dispatch_refs("const f = <T,>(x: T) => dispatch(x)\n", "a.tsx"), [(2, "f")])
        self.assertEqual(dispatch_refs("const f = <T extends unknown>(x: T) => dispatch(x)\n", "a.tsx"), [(2, "f")])
        facts = extract("const el = <Widget a={1}>{dispatch()}</Widget>\n", "a.tsx")
        self.assertIn(("Widget", "render"), {(r.name, r.kind) for r in facts.refs})

    def test_generic_fields_with_template_literals_and_mapped_modifiers(self):
        for field in ("Record<`data-${string}`, string>", "Record<string, `${number}px`>",
                      "Map<string, Set<`${string}`>>", "Array<<T>(x: T) => T>", "Array<{ [K in 'a']-?: number }>"):
            body = f"class C {{\n  field!: {field}\n  run(dispatch: () => void) {{ dispatch() }}\n  f() {{ this.run() }}\n}}\n"
            self.assertEqual([s.name for s in extract(body).symbols], ["C", "run", "f"], field)
            self.assertEqual(dispatch_refs(body), [], field)


class RegressionTest(unittest.TestCase):
    def test_type_alias_followed_by_an_expression_statement(self):
        self.assertEqual(dispatch_refs("type Item = { name: string }\n[1, 2].forEach(() => dispatch())\n"), [(3, None)])
        self.assertEqual(dispatch_refs("type X = Promise<void>\n[dispatch()]\n"), [(3, None)])
        self.assertEqual(dispatch_refs("type A = number\nis(dispatch) && dispatch()\n"), [(3, None)])

    def test_type_alias_with_its_own_type_parameters(self):
        self.assertEqual(dispatch_refs("type F<T> = Promise<\n  T\n> & { dep: typeof dispatch }\n"), [])
        self.assertEqual(dispatch_refs("type A<\n  T,\n  U\n> = { x: typeof dispatch }\n"), [])

    def test_multiline_template_literal_type(self):
        self.assertEqual(dispatch_refs("type A = `prefix-${\n  string\n}-${ReturnType<typeof dispatch>}`\n"), [])

    def test_many_optional_fields_do_not_exhaust_the_stack(self):
        body = "class C {\n" + "".join(f"x{i}?\n" for i in range(600)) + "run(){}\n}\n"
        self.assertIn("run", [s.name for s in extract(body).symbols])

    def test_string_annotation_lines(self):
        header = "from typing import Annotated\nfrom models import helper\n"
        cases = [('def f(x: """\nAnnotated[\n int,\n helper()\n]"""): pass\n', 6),
                 ('def f(x: "Annotated[int,\\n helper()]"): pass\n', 3)]
        for source, line in cases:
            facts = extract_python(header + source, "x.py")
            self.assertEqual([r.line for r in facts.refs if r.name == "helper"], [line], source)


if __name__ == "__main__":
    unittest.main()
