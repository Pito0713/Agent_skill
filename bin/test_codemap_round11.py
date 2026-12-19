#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第十輪對抗驗證找到的回歸（每個案例都是報告裡的反例）。

JSX 判斷只用局部、確定的訊號；檔案其他地方的同名結束標籤、字串內容不能影響型別參數的判斷。
執行：python3 bin/test_codemap_round11.py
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


def edges(body: str, path: str = "a.tsx") -> set:
    facts = extract_js(HEADER + body, path)
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.kind)
            for r in facts.refs if r.name == "dispatch" or r.kind == "render"}


CALLS_AFTER_TAIL = {("load", "dispatch", "call"), ("run", "dispatch", "call")}


class JsxGuardTest(unittest.TestCase):
    def test_object_and_string_defaults(self):
        for head in ("type F = <T = {}>(x:T) => T\n", 'type F = <T = "en">(x:T) => T\n',
                     'type F = <T extends string = "en">(x:T) => T\n', "const id = <T extends object = {}>(x:T) => x\n"):
            self.assertEqual(edges(head + TAIL), CALLS_AFTER_TAIL, head)

    def test_same_name_closing_tags_elsewhere_do_not_matter(self):
        self.assertEqual(edges("function T(p: any) { return null }\ntype F = <T>(x:T) => T\nconst v = <T>hi</T>\n"
                               "function after() {\n  dispatch()\n}\n"),
                         {("v", "T", "render"), ("after", "dispatch", "call")})
        self.assertEqual(edges('const html = "</T>"\ntype F = <T>(x:T) => T\nfunction after() { dispatch() }\n'),
                         {("after", "dispatch", "call")})
        self.assertEqual(edges("function T(p: any) { return null }\nconst v = <T>hi</T>\n"
                               "const id = <T extends object>(x:T) => x\nfunction after() { dispatch() }\n"),
                         {("v", "T", "render"), ("after", "dispatch", "call")})

    def test_line_break_or_comment_inside_type_parameters(self):
        self.assertEqual(edges("const id = <T extends object>\n  (x:T) => x\n\nfunction after() {\n  dispatch()\n}\n"),
                         {("after", "dispatch", "call")})
        for head in ("type F = <T extends object>\n  (x:T) => T\n", "type F = <T /* hi */ >(x:T) => T\n"):
            self.assertEqual(edges(head + TAIL), CALLS_AFTER_TAIL, head)

    def test_jsx_with_parenthesized_text_is_still_jsx(self):
        self.assertEqual(edges("const v = <Foo>(note)</Foo>\nfunction after() { dispatch() }\n"),
                         {("v", "Foo", "render"), ("after", "dispatch", "call")})


class ConvergenceRoundTest(unittest.TestCase):
    """第十一輪（收斂輪）Codex 找到的 guard 回歸。"""

    def test_semicolons_inside_object_types(self):
        for head in ("const id = <T extends { id: string; name: string }>(x:T) => x\n",
                     "type F = <T>(p: { a:T; b:T }) => T\n", "const id = <T extends object>(x: { a:T; b:T }) => x\n",
                     'const id =\n  <T extends {id:number; name:string} = {id:1; name:"x"}>\n  (x:T) => x\n'):
            self.assertEqual(edges(head + TAIL), CALLS_AFTER_TAIL, head)

    def test_comments_inside_type_parameters(self):
        for head in ("type F = <T>(/** user's name */ x:T) => T\n", "type F = <T> // generic callback\n  (x:T) => T\n"):
            self.assertEqual(edges(head + TAIL), CALLS_AFTER_TAIL, head)


class InlineImportTypeTest(unittest.TestCase):
    def test_multiline_annotation_ending_before_import_type(self):
        for source in ('const load: () =>\n  import("./store").Item = () => dispatch()\n',
                       'const load: null |\n  import("./store").Item = dispatch()\n'):
            facts = extract_js(HEADER + source, "a.ts")
            self.assertEqual([s.name for s in facts.symbols], ["load"], source)


class AnonymousFunctionTest(unittest.TestCase):
    def test_generic_return_type_of_function_expression(self):
        facts = extract_js(HEADER + "const load = function<T>(x:T): Record<string,T> {\n  dispatch()\n  return {x}\n}\n", "a.ts")
        self.assertEqual([(s.name, s.line, s.end_line) for s in facts.symbols], [("load", 2, 5)])
        self.assertEqual({facts.symbols[r.owner].name for r in facts.refs if r.name == "dispatch"}, {"load"})


if __name__ == "__main__":
    unittest.main()
