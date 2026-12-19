#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第五輪對抗驗證找到的問題（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round6.py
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

CODEMAP = [sys.executable, "-B", str(BIN / "codemap.py")]


def dispatch_lines(body: str) -> list:
    """沒被遮蔽、會連到 import 的 dispatch 引用行號（第 1 行是 import）。"""
    source = "import { dispatch } from './store'\n" + textwrap.dedent(body)
    return sorted({r.line for r in extract_js(source, "a.ts").refs if r.name == "dispatch"})


def py_refs(source: str) -> set:
    facts = extract_python(textwrap.dedent(source), "x.py")
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.kind, r.qualifier)
            for r in facts.refs}


class JsBlockerTest(unittest.TestCase):
    def test_multiline_field_initializer_calls(self):
        self.assertEqual(dispatch_lines("class C {\n  private readonly value =\n    dispatch()\n}\n"), [4])
        self.assertEqual(dispatch_lines("class C {\n  result = flag ?\n    dispatch() : null\n}\n"), [4])


class JsLimitationTest(unittest.TestCase):
    def test_object_type_predicate_is_not_the_body(self):
        facts = extract_js("function isReady(x: unknown): x is { ok: true } {\n  return !!go()\n}\n", "a.ts")
        self.assertEqual([(s.name, s.line, s.end_line) for s in facts.symbols], [("isReady", 1, 3)])

    def test_keyword_methods_called_through_this(self):
        facts = extract_js("class C {\n  delete() {}\n  async() {}\n  get() {}\n  f() {\n"
                           "    this.delete()\n    this.async()\n    this?.get()\n  }\n}\n", "a.ts")
        calls = {r.name for r in facts.refs if r.kind == "call" and r.qualifier == "this"}
        self.assertEqual(calls, {"delete", "async", "get"})

    def test_comparison_across_statements_is_not_a_generic(self):
        self.assertEqual(dispatch_lines("function f(a, b, c, flag, compute, other) {\n  if (a < b) return 1;\n"
                                        "  return flag ? c >\n    compute(dispatch) : other\n}\n"), [5])

    def test_unary_void_continues_the_expression(self):
        self.assertEqual(dispatch_lines("function f(flag, compute, other) {\n  const a = flag ? void\n"
                                        "    compute(dispatch) : other\n  { dispatch() }\n}\n"), [4, 5])

    def test_initializer_on_the_next_line(self):
        self.assertEqual(dispatch_lines("function f(fn) {\n  let x\n    = fn, dispatch = fn\n  dispatch()\n}\n"), [])

    def test_braceless_loop_with_comma_or_await(self):
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs) do dispatch(), dispatch();\n"
                                        "  while (dispatch());\n  dispatch()\n}\n"), [5])

    @unittest.expectedFailure
    def test_known_limitation_keyword_at_line_end(self):
        # 已知限制：行尾 `await` 換行接運算元。把行尾關鍵字一律當延續會讓 `type Fn = () => void`、
        # `api.delete` 吞掉下一個宣告（第六輪 B1、B11），代價更大，所以不處理
        self.assertEqual(dispatch_lines("async function f(xs) {\n  for (const dispatch of xs) await\n    dispatch()\n"
                                        "  dispatch()\n}\n"), [5])

    def test_top_level_var_in_for_of_and_for_in(self):
        for header in ("for (var helper of [1]) {}", "for (var helper in {}) {}"):
            names = {s.name for s in extract_js(header + "\nexport { helper }\n", "a.ts").symbols}
            self.assertIn("helper", names, header)

    def test_negative_literals_and_variadic_tuples_in_generics(self):
        for field in ("Array<1 | -1>", "Array<[string, ...number[]]>"):
            self.assertEqual(dispatch_lines(f"class C {{\n  field!: {field}\n"
                                            "  run(dispatch: () => void) { dispatch() }\n}\n"), [], field)


class PyTest(unittest.TestCase):
    def test_annotated_metadata_is_a_real_expression(self):
        refs = py_refs("from typing import Annotated\nfrom models import Order, Depends, helper\n"
                       "def f(x: Annotated[Order, Depends(helper)]):\n    pass\n")
        self.assertTrue({("f", "Order", "ref", None), ("f", "Depends", "call", None), ("f", "helper", "ref", None)} <= refs)
        self.assertIn(("f", "helper", "call", None),
                      py_refs("from typing import Annotated\nfrom models import helper\n"
                              "def f(x: Annotated[int, helper()]):\n    pass\n"))

    def test_walrus_in_a_plain_lambda_default(self):
        refs = py_refs("from models import helper\ndef f():\n    g = lambda x=(helper := print): x\n    helper()\n")
        self.assertNotIn(("f", "helper", "call", None), refs)

    def test_nested_handler_in_a_class_sees_the_outer_alias(self):
        refs = py_refs("from models import err\nclass K:\n    try:\n        1 / 0\n    except Exception as err:\n"
                       "        try:\n            1 / 0\n        except Exception:\n            print(err)\n")
        self.assertFalse({r for r in refs if r[1] == "err"})

    def test_typing_aliases(self):
        refs = py_refs('from typing import Annotated as A, Literal as L\nfrom models import Order, helper\n'
                       'def f(x: A[int, "helper()"], y: L["Order"]):\n    pass\n')
        self.assertFalse({r for r in refs if r[1] in ("helper", "Order")})

    def test_empty_annotated_string_does_not_crash(self):
        facts = extract_python('def f(x: "Annotated[()]"):\n    run()\n', "x.py")
        self.assertIn("run", {r.name for r in facts.refs})

    def test_module_level_cls_is_not_the_current_class(self):
        refs = py_refs("cls = object()\nclass A:\n    def run(self):\n        pass\n    @staticmethod\n"
                       "    def f():\n        cls.run()\n")
        self.assertEqual({r[3] for r in refs if r[1] == "run"}, {"?"})


class CliTest(unittest.TestCase):
    def test_query_wildcards_are_literal(self):
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "a.py").write_text("def foo():\n    pass\n")
            subprocess.run(CODEMAP + ["index", "-p", tmp], check=True, capture_output=True)
            for text in ("f_o", "%"):
                result = subprocess.run(CODEMAP + ["query", text, "-p", tmp, "--json"], capture_output=True, text=True)
                self.assertEqual(json.loads(result.stdout), [], text)

    def test_malformed_escapes_are_unanalyzed(self):
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("qx.ts", "x.ts"):
                Path(tmp, name).write_text("export const a = 1\n")
            subprocess.run(CODEMAP + ["index", "-p", tmp], check=True, capture_output=True)
            result = subprocess.run(CODEMAP + ["affected", "--stdin", "-p", tmp, "--json"], capture_output=True,
                                    text=True, input='"\\qx.ts"\n"\\570.ts"\n"x.ts\\000"\n')
            data = json.loads(result.stdout)
            self.assertEqual((result.returncode, len(data["unanalyzed"])), (4, 3))
            self.assertEqual(data["changed"], ['"\\qx.ts"', '"\\570.ts"', '"x.ts\\000"'])  # 原字串保留，沒被改成 qx.ts / x.ts


if __name__ == "__main__":
    unittest.main()
