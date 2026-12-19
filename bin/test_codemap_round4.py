#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-19 Codex 第三輪對抗驗證找到的問題（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round4.py
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

from codemap_lib import SCHEMA_VERSION, store, vcs  # noqa: E402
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
    return {(facts.symbols[r.owner].name if r.owner is not None else None, r.name, r.qualifier) for r in facts.refs}


class JsDeclarationTest(unittest.TestCase):
    def test_declaration_without_initializer_shadows(self):
        self.assertEqual(dispatch_lines("function f(fn) {\n  let dispatch\n  dispatch = fn\n  dispatch()\n}\n"), [])
        self.assertEqual(dispatch_lines("function f(fn) {\n  let dispatch!: () => void\n  dispatch()\n}\n"), [])

    def test_class_overload_without_semicolon(self):
        self.assertEqual(dispatch_lines("class C {\n  m(dispatch: string): void\n  m(x: string) { dispatch() }\n}\n"), [4])
        self.assertEqual(dispatch_lines("abstract class C {\n  abstract m<\n    T>(dispatch: T): void\n"
                                        "  run() { dispatch() }\n}\n"), [5])

    def test_bodiless_abstract_method_is_not_a_symbol_spanning_the_next(self):
        facts = extract_js("abstract class B {\n  abstract handle(d: D): void\n  run() { go() }\n}\n", "a.ts")
        spans = {s.name: (s.line, s.end_line) for s in facts.symbols}
        self.assertNotIn("handle", spans)
        self.assertEqual(spans["run"], (3, 3))

    def test_method_named_like_a_modifier_keeps_its_parameters(self):
        self.assertEqual(dispatch_lines("class C {\n  declare(dispatch: () => void): void {\n    dispatch()\n  }\n}\n"), [])

    def test_member_after_generic_field(self):
        self.assertEqual(dispatch_lines("class C {\n  field!: Array<number>\n  run(dispatch: () => void) { dispatch() }\n}\n"),
                         [])

    def test_await_continues_a_ternary(self):
        self.assertEqual(dispatch_lines("async function f(flag) {\n  const a = flag ? await\n    compute(dispatch) : other\n"
                                        "  if (a) { dispatch() }\n}\n"), [4, 5])


class JsLoopScopeTest(unittest.TestCase):
    def test_braceless_loop_body_covers_the_whole_statement(self):
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs) if (dispatch) { dispatch() } "
                                        "dispatch()\n}\n"), [3])
        self.assertEqual(dispatch_lines("function f(xs) {\n  for (const dispatch of xs)\n    if (ok)\n      dispatch()\n"
                                        "  dispatch()\n}\n"), [6])

    def test_top_level_loop_variable_is_not_a_module_symbol(self):
        facts = extract_js("for (let dispatch = 0; dispatch < 1; dispatch++) {}\ndispatch()\n", "a.ts")
        self.assertNotIn("dispatch", {s.name for s in facts.symbols})

    def test_var_in_loop_header_outlives_the_loop(self):
        self.assertEqual(dispatch_lines("function f(fn) {\n  for (var dispatch of [fn]) {}\n  dispatch()\n}\n"), [])


class PyScopeTest(unittest.TestCase):
    def test_walrus_inside_lambda_stays_in_the_lambda(self):
        self.assertIn(("f", "helper", None), py_refs("""\
            from models import helper
            def f(xs):
                [(lambda: (helper := 1)) for x in xs]
                helper()
            """))
        self.assertNotIn(("f", "helper", None), py_refs("""\
            from models import helper
            def f():
                g = lambda: ((helper := print), helper())
            """))

    def test_except_alias_at_module_and_class_level(self):
        self.assertFalse({r for r in py_refs("from m import err\ntry:\n    pass\nexcept Exception as err:\n    err()\n")
                          if r[1] == "err"})
        self.assertFalse({r for r in py_refs("from m import err\nclass K:\n    try:\n        pass\n"
                                             "    except Exception as err:\n        err()\n") if r[1] == "err"})

    def test_qualified_and_string_annotations(self):
        self.assertIn(("total", "Order", "models"), py_refs("import models\ndef total(o: models.Order) -> models.Order:\n"
                                                             "    pass\n"))
        self.assertIn(("total", "Order", None), py_refs('from models import Order\ndef total(o: "Order") -> "Order":\n'
                                                         "    pass\n"))

    def test_self_rebound_by_inner_lambda(self):
        refs = py_refs("class A:\n    def run(self):\n        pass\n    def f(self):\n"
                       "        self.run()\n        return (lambda self: self.run())(other)\n")
        self.assertEqual(sorted(r[2] for r in refs if r[1] == "run"), ["?", "self"])


class SyncRaceTest(unittest.TestCase):
    def test_touched_file_edited_during_sync_is_seen_next_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "a.py"
            target.write_text("def old(): pass\n")
            db = store.open_db(root, create=True)
            store.rebuild(db, root)
            os.utime(target, ns=(1, 1))  # 只改時間戳：進 touched
            real_detect = store._detect_changes
            calls = []

            def detect_then_edit(*args):
                report = real_detect(*args)
                calls.append(report)
                if len(calls) == 2:  # 交易內的第二次比對之後、寫入索引之前被改（同長度）
                    target.write_text("def new(): pass\n")
                return report

            with mock.patch.object(store, "_detect_changes", side_effect=detect_then_edit):
                store.sync(db, root)
            store.sync(db, root)
            names = {n for (n,) in db.execute("SELECT name FROM symbols WHERE kind='function'")}
            self.assertEqual(names, {"new"})


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name)
        web = self.repo / "pkg/web/src"
        web.mkdir(parents=True)
        (self.repo / "pkg/api").mkdir(parents=True)
        (self.repo / "pkg/api/x.ts").write_text("export const x = 1\n")
        (web / "中.ts").write_text("export function u() {}\n")
        (web / "u.test.ts").write_text("import { u } from './中'\ntest('t', () => u())\n")
        subprocess.run(GIT + ["init", "-q"], cwd=self.repo, check=True)
        subprocess.run(GIT + ["add", "-A"], cwd=self.repo, check=True)
        subprocess.run(GIT + ["commit", "-qm", "init"], cwd=self.repo, check=True)
        subprocess.run(CODEMAP + ["index", "-p", "pkg/web"], cwd=self.repo, check=True, capture_output=True)

    def tearDown(self):
        self.tmp.cleanup()

    def affected(self, *args, stdin=""):
        result = subprocess.run(CODEMAP + ["affected", "-p", "pkg/web", "--json", *args], cwd=self.repo,
                                input=stdin, capture_output=True, text=True)
        return result.returncode, json.loads(result.stdout)

    def test_git_quoted_non_ascii_path(self):
        code, data = self.affected("--stdin", stdin='"pkg/web/src/\\344\\270\\255.ts"\n')
        self.assertEqual((code, data["affected_tests"], data["outside_project"]), (0, ["src/u.test.ts"], []))

    def test_arguments_from_an_ancestor_directory(self):
        code, data = self.affected("pkg/api/x.ts", "pkg/web/src/中.ts")
        self.assertEqual((code, data["changed"], data["outside_project"]), (0, ["src/中.ts"], ["pkg/api/x.ts"]))
        self.assertEqual(data["affected_tests"], ["src/u.test.ts"])

    def test_pathspec_magic_in_a_file_name_does_not_hide_known_paths(self):
        known = vcs.git_known_paths(self.repo, ["pkg/api/x.ts", ":(bad)z.ts"])
        self.assertEqual(known, {"pkg/api/x.ts"})

    def test_outdated_index_with_no_sync(self):
        db = sqlite3.connect(str(self.repo / "pkg/web/.codemap/graph.db"))
        db.execute("UPDATE meta SET value=? WHERE key='schema_version'", (str(SCHEMA_VERSION - 1),))
        db.commit()
        db.close()
        result = subprocess.run(CODEMAP + ["callers", "u", "-p", "pkg/web", "--no-sync", "--json"], cwd=self.repo,
                                capture_output=True, text=True)
        self.assertEqual((result.returncode, json.loads(result.stderr)["error"]), (2, "index_outdated"))


if __name__ == "__main__":
    unittest.main()
