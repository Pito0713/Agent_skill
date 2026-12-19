#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第九輪對抗驗證找到的阻擋項（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round10.py
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

from codemap_lib.js_extract import extract_js  # noqa: E402

HEADER = "import { dispatch } from './store'\n"
TAIL = "\nexport function load() {\n  dispatch()\n}\n\nexport class C {\n  run() { dispatch() }\n  f() { this.run() }\n}\n"


def dispatch_owners(body: str, path: str = "a.tsx") -> set:
    facts = extract_js(HEADER + body, path)
    return {facts.symbols[r.owner].name if r.owner is not None else None for r in facts.refs if r.name == "dispatch"}


class TsxGenericTest(unittest.TestCase):
    def test_generic_function_types_do_not_open_jsx(self):
        for head in ("type Props = {\n  map: <T>(x: T) => T\n}\n", "type F = (<T>(x: T) => T) | undefined\n",
                     "type F = () => <T>(x: T) => T\n", "type F = <T>(cb: <U>(x: U) => U) => T\n",
                     "type F<T extends Record<string, Array<number>>> =\n  <U>(x: U) => T\n",
                     "const id = <const T,>(x: T) => x\n", "const id = <T = string>(x: T) => x\n",
                     "const id = <T extends\n  string>(x: T) => x\n"):
            self.assertEqual(dispatch_owners(head + TAIL), {"load", "run"}, head)

    def test_real_jsx_still_renders(self):
        facts = extract_js("const a = <Foo>{dispatch()}</Foo>\nconst b = <Foo.Bar x={1} />\n"
                           "const d = <>{dispatch()}</>\nconst e = <Foo extends />\nconst g = <Foo extends>x</Foo>\n", "a.tsx")
        self.assertEqual([r.name for r in facts.refs if r.kind == "render"], ["Foo", "Bar", "Foo", "Foo"])
        self.assertEqual({facts.symbols[r.owner].name for r in facts.refs if r.name == "dispatch"}, {"a", "d"})


class JsxGuardProbeTest(unittest.TestCase):
    """第十輪 Codex 探測（報告未完成，從執行紀錄取出的案例）。"""

    def test_modifier_named_tags_and_spaced_closing_tags_are_jsx(self):
        self.assertEqual(dispatch_owners("const View = () => <out a={1}/>\nconst next=dispatch()\n"), {"next"})
        self.assertEqual(dispatch_owners("const View = () => <out a={1}>{dispatch()}</out>\nconst next=dispatch()\n"),
                         {"View", "next"})
        self.assertEqual(dispatch_owners("const Obj = { Bar: () => null }\nconst View=()=> <Obj.Bar>{dispatch()}</Obj . Bar>\n"), {"View"})
        self.assertEqual(dispatch_owners("const V = () => <Foo a=\"1\">{dispatch()}</Foo>\nconst next=dispatch()\n"),
                         {"V", "next"})

    def test_type_parameter_defaults_after_constraints(self):
        self.assertEqual(dispatch_owners("type F = <T extends string = string>(x:T)=>T;\nfunction after(){dispatch()}\n"),
                         {"after"})
        self.assertEqual(dispatch_owners("const id = <const T,>(x: T) => x\nfunction after(){dispatch()}\n"), {"after"})

    def test_assignment_inside_a_comparison_is_not_a_type_default(self):
        body = ("function f(a:any,b:any,c:any,flag:any,compute:any,other:any){\n const test=a < b\n"
                " const x= flag ? c >\n  compute(dispatch) : other\n {dispatch()}\n}\n")
        self.assertEqual(dispatch_owners(body, "a.ts"), {"f"})


class GenericFieldTest(unittest.TestCase):
    def test_fields_with_defaults_and_readonly_modifiers(self):
        for field in ("Array<{ -readonly [K in keyof T]: T[K] }>", "Array<{ +readonly [K in keyof T]-?: T[K] }>",
                      "Array<<T = string>(x: T) => T>", "Array<{ m<T = number>(): T }>",
                      "Map<string, <T = unknown>(x: T) => T>", "Array<1e-3>", "Array<T extends -1 ? 0 : 1>"):
            body = f"class C<T> {{\n  field!: {field}\n  run(dispatch: () => void) {{ dispatch() }}\n  f() {{ this.run() }}\n}}\n"
            facts = extract_js(HEADER + body, "a.ts")
            self.assertEqual([s.name for s in facts.symbols], ["C", "run", "f"], field)
            self.assertEqual(dispatch_owners(body, "a.ts"), set(), field)


class GenericArrowOwnerTest(unittest.TestCase):
    def test_commas_in_type_parameters_and_return_types(self):
        self.assertEqual(dispatch_owners("const load = async <T,>(x: T) => {\n  dispatch(x)\n}\n"), {"load"})
        self.assertEqual(dispatch_owners("const load = <T,>(x: T): Record<string, T> => {\n  dispatch(x)\n}\n"), {"load"})
        self.assertEqual(dispatch_owners("const View = () =>\n  <Foo cb={<T,>(x: T) => dispatch(x)} />\n"), {"View"})

    def test_declaration_without_initializer_does_not_take_the_next_one(self):
        facts = extract_js("declare const Foo: any\nconst View = () => 1\n", "a.ts")
        self.assertEqual([(s.name, s.line, s.end_line) for s in facts.symbols], [("View", 2, 2)])


if __name__ == "__main__":
    unittest.main()
