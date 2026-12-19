#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第四輪對抗驗證找到的問題（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round5.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

from codemap_lib.js_extract import extract_js  # noqa: E402
from codemap_lib.py_extract import extract_python  # noqa: E402

GIT = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false"]
CODEMAP = [sys.executable, "-B", str(BIN / "codemap.py")]


def dispatch_lines(body: str) -> list:
    """沒被遮蔽、會連到 import 的 dispatch 引用行號（第 1 行是 import）。"""
    source = "import { dispatch } from './store'\n" + textwrap.dedent(body)
    return sorted({r.line for r in extract_js(source, "a.ts").refs if r.name == "dispatch"})


def py_refs(source: str) -> set:
    facts = extract_python(textwrap.dedent(source), "x.py")
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.kind, r.qualifier)
            for r in facts.refs}


class JsRegressionTest(unittest.TestCase):
    def test_return_type_keywords_continue_on_the_next_line(self):
        self.assertEqual(dispatch_lines("function f(dispatch: () => void): abstract\n  new () => object {\n"
                                        "  dispatch()\n  return class {}\n}\n"), [])

    def test_bodiless_member_is_a_declaration_not_a_call(self):
        self.assertEqual(dispatch_lines("abstract class C {\n  abstract dispatch(x: string): void\n  run() {}\n}\n"), [])
        self.assertEqual(dispatch_lines("class C {\n  dispatch(x: string): void\n  dispatch(x: string) {}\n}\n"), [])

    def test_void_field_ends_the_member(self):
        self.assertEqual(dispatch_lines("class C {\n  cb!: () => void\n  run(dispatch: () => void) {\n"
                                        "    dispatch()\n  }\n}\n"), [])

    def test_comparison_is_not_a_generic(self):
        self.assertEqual(dispatch_lines("function f(flag, a, b, c, compute, other) {\n  const x = flag ? a < b + c >\n"
                                        "    compute(dispatch) : other\n  { dispatch() }\n}\n"), [4, 5])

    def test_declaration_ended_by_newline_does_not_swallow_the_next_statement(self):
        self.assertEqual(dispatch_lines("function f(fn) {\n  let x\n  fn(), dispatch\n  dispatch()\n}\n"), [4, 5])
        self.assertEqual(dispatch_lines("function f(o) {\n  const {\n    a\n  } = o, dispatch = 1\n  dispatch()\n}\n"), [])

    def test_overloads_named_like_type_words_or_with_deep_generics(self):
        self.assertEqual(dispatch_lines("class C {\n  is(dispatch: string): void\n  is(x: string) { dispatch() }\n}\n"),
                         [4])
        self.assertEqual(dispatch_lines("class C {\n  m(dispatch: string): Array<Array<Array<number>>>\n"
                                        "  m(x: string) { dispatch(); return [] }\n}\n"), [4])

    def test_fields_with_multiline_or_deep_generics(self):
        self.assertEqual(dispatch_lines("class C {\n  field!: Array<\n    number>\n"
                                        "  run(dispatch: () => void) { dispatch() }\n}\n"), [])
        self.assertEqual(dispatch_lines("class C {\n  field!: Array<Array<Array<number>>>\n"
                                        "  run(dispatch: () => void) { dispatch() }\n}\n"), [])

    def test_braceless_loop_bodies(self):
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs) do dispatch();\n"
                                        "  while (dispatch());\n  dispatch()\n}\n"), [5])  # do-while 的條件也在迴圈內
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs)\n"
                                        "    try { dispatch() } finally {} dispatch()\n}\n"), [4])
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs) label: { dispatch() } dispatch()\n}\n"),
                         [3])
        self.assertEqual(dispatch_lines("function f(xs, ok) {\n  for (const dispatch of xs) switch (ok) {\n"
                                        "  case true: dispatch()\n} dispatch()\n}\n"), [5])

    def test_conditional_return_type_with_object_constraint(self):
        self.assertEqual(dispatch_lines("function f<T>(dispatch: () => void):\n  T extends { a: number } ? number : string {\n"
                                        "  dispatch()\n  return 1 as any\n}\n"), [])

    def test_loop_variables_and_module_symbols(self):
        names = {s.name for s in extract_js("for (let dispatch = () => {}; false;) {}\n", "a.ts").symbols}
        self.assertNotIn("dispatch", names)
        names = {s.name for s in extract_js("for (var helper = 0; helper < 1; helper++) {}\nexport { helper }\n",
                                            "a.ts").symbols}
        self.assertIn("helper", names)

    def test_method_named_like_a_modifier_is_a_symbol(self):
        facts = extract_js("class C {\n  declare(d: () => void): void {\n    d()\n  }\n  f() {\n"
                           "    this.declare(() => {})\n  }\n}\n", "a.ts")
        self.assertIn(("declare", "method"), {(s.name, s.kind) for s in facts.symbols})
        self.assertIn(("declare", "this"), {(r.name, r.qualifier) for r in facts.refs if r.kind == "call"})


class PyRegressionTest(unittest.TestCase):
    def test_string_annotation_that_cannot_be_parsed(self):
        facts = extract_python('from typing import Literal\ndef f(x: Literal["\\x00"]):\n    run()\n', "x.py")
        self.assertIn("run", {r.name for r in facts.refs})

    def test_walrus_in_lambda_default_binds_the_outer_scope(self):
        refs = py_refs("from m import helper\ndef f():\n    [(lambda x=(helper := print): x) for i in [0]]\n"
                       "    helper()\n")
        self.assertNotIn(("f", "helper", "call", None), refs)

    def test_class_level_except_alias_is_invisible_to_methods(self):
        refs = py_refs("from m import err\nclass K:\n    try:\n        1 / 0\n    except Exception as err:\n"
                       "        def f(self):\n            err()\n")
        self.assertIn(("f", "err", "call", None), refs)

    def test_import_after_a_handler_alias(self):
        refs = py_refs("def f():\n    try:\n        1 / 0\n    except Exception as err:\n        pass\n"
                       "    from m import err\n    err()\n")
        self.assertIn(("f", "err", "call", None), refs)

    def test_literal_and_annotated_strings_are_values(self):
        self.assertFalse({r for r in py_refs('from m import Order\nfrom typing import Literal\n'
                                             'def f(x: Literal["Order"]):\n    pass\n') if r[1] == "Order"})
        self.assertFalse({r for r in py_refs('from m import helper\nfrom typing import Annotated\n'
                                             'def f(x: Annotated[int, "helper()"]):\n    pass\n') if r[1] == "helper"})

    def test_same_name_from_two_modules(self):
        refs = py_refs("import models\nimport alt\ndef f(x: models.Order, y: alt.Order):\n    pass\n")
        self.assertEqual({r[3] for r in refs if r[1] == "Order"}, {"models", "alt"})

    def test_only_the_first_parameter_is_the_receiver(self):
        refs = py_refs("class A:\n    def f(self, cls):\n        cls.run()\n    @staticmethod\n"
                       "    def g(self):\n        self.run()\n    def h(self):\n        self.run()\n")
        self.assertEqual({(r[0], r[3]) for r in refs if r[1] == "run"}, {("f", "?"), ("g", "?"), ("h", "self")})


class CliInputTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        (self.repo / " x.ts").write_text("export function u() {}\n")
        (self.repo / "x.ts").write_text("export function v() {}\n")
        (self.repo / "old.ts").write_text("export function w() {}\n")
        (self.repo / "u.test.ts").write_text("import { u } from './ x'\ntest('t', () => u())\n")
        (self.repo / "w.test.ts").write_text("import { w } from './old'\ntest('t', () => w())\n")
        subprocess.run(GIT + ["init", "-q"], cwd=self.repo, check=True)
        subprocess.run(GIT + ["add", "-A"], cwd=self.repo, check=True)
        subprocess.run(GIT + ["commit", "-qm", "init"], cwd=self.repo, check=True)
        subprocess.run(CODEMAP + ["index"], cwd=self.repo, check=True, capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def affected(self, stdin: str):
        result = subprocess.run(CODEMAP + ["affected", "--stdin", "--json"], cwd=self.repo, input=stdin,
                                capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout)

    def test_leading_space_in_a_file_name(self):
        code, data = self.affected(" x.ts\n")
        self.assertEqual((code, data["changed"], data["affected_tests"]), (0, [" x.ts"], ["u.test.ts"]))

    def test_malformed_quoted_path_is_reported_not_crashed(self):
        code, data = self.affected('"foo\\3zz.ts"\n"a\\中.ts"\n')
        self.assertEqual(code, 4)
        self.assertEqual(len(data["unanalyzed"]), 2)

    def test_rename_listed_without_rename_detection(self):
        subprocess.run(GIT + ["mv", "old.ts", "new.ts"], cwd=self.repo, check=True)
        names = subprocess.run(GIT + ["diff", "--name-only", "--no-renames", "HEAD"], cwd=self.repo, check=True,
                               capture_output=True, text=True).stdout
        self.assertEqual(sorted(names.split()), ["new.ts", "old.ts"])
        code, data = self.affected(names)
        self.assertEqual((code, data["affected_tests"]), (0, ["w.test.ts"]))


if __name__ == "__main__":
    unittest.main()
