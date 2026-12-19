#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-18 第三輪冷啟動審查找到的問題（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round3.py
"""

from __future__ import annotations

import json
import sqlite3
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


def dispatch_lines(body: str) -> list:
    source = "import { dispatch } from './store'\n" + textwrap.dedent(body)
    return sorted({r.line for r in extract_js(source, "a.ts").refs if r.name == "dispatch"})


class JsScopeTest(unittest.TestCase):
    def test_as_const_is_not_a_declaration(self):
        self.assertEqual(dispatch_lines("export const MODES = ['a'] as const\ndispatch('boot')\n"), [3])
        self.assertEqual(dispatch_lines("function f() {\n  const o = { a: 1 } as const\n  dispatch(o)\n}\n"), [4])

    def test_loop_header_bindings_end_with_the_loop(self):
        self.assertEqual(dispatch_lines("function g(list) {\n  for (const dispatch of list) { dispatch() }\n"
                                        "  for (let dispatch = 0; dispatch < 3; dispatch++) {}\n  dispatch()\n}\n"), [5])

    def test_multiline_ternary_is_not_a_function_head(self):
        self.assertEqual(dispatch_lines("function h(flag, other) {\n  const v = flag ?\n    compute(dispatch) : other\n"
                                        "  if (v) { dispatch() }\n}\n"), [4, 5])

    def test_bodiless_declarations_keep_parameters_local(self):
        self.assertEqual(dispatch_lines("declare function h(dispatch: D): void\nexport function k() { dispatch() }\n"), [3])
        self.assertEqual(dispatch_lines("export function o(dispatch: D): void\nexport function o(x: any) { return x }\n"
                                        "export function k() { dispatch() }\n"), [4])
        self.assertEqual(dispatch_lines("abstract class A {\n  abstract handle(dispatch: D): void\n"
                                        "  run() { dispatch() }\n}\n"), [4])


class PyScopeTest(unittest.TestCase):
    def test_signature_types_belong_to_the_function(self):
        facts = extract_python("from models import Order\ndef total(order: Order = None) -> Order:\n    return 1\n", "a.py")
        owners = {facts.symbols[r.owner].name for r in facts.refs if r.name == "Order" and r.owner is not None}
        self.assertEqual(owners, {"total"})

    def test_except_alias_and_inner_global(self):
        refs = extract_python("from x import err\ndef g():\n    try:\n        pass\n    except Exception as err:\n"
                              "        err.log()\n        err()\n", "a.py").refs
        self.assertEqual([(r.name, r.qualifier) for r in refs if r.name in ("err", "log")], [("log", "?")])
        refs = extract_python("from x import helper\ndef outer():\n    helper = make()\n    def inner():\n"
                              "        global helper\n        helper()\n    helper()\n", "a.py").refs
        self.assertEqual([r.line for r in refs if r.name == "helper"], [6])


class CliTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, files):
        for name, body in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")

    def git(self, *args):
        subprocess.run(GIT + list(args), cwd=self.repo, check=True, capture_output=True)

    def cli(self, project, *args, stdin=""):
        return subprocess.run([sys.executable, "-B", str(BIN / "codemap.py"), *args, "-p", str(project)],
                              cwd=self.repo, input=stdin, text=True, capture_output=True, timeout=30)

    def test_monorepo_stdin_ignores_other_packages(self):
        self.write({"pkg/api/x.ts": "export const x = 1\n", "pkg/web/src/u.ts": "export const u = 1\n",
                    "pkg/web/src/u.test.ts": "import { u } from './u'\n"})
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        web = self.repo / "pkg/web"
        self.cli(web, "index")
        result = self.cli(web, "affected", "--stdin", "--json", stdin="pkg/api/x.ts\npkg/web/src/u.ts\n")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual((payload["affected_tests"], payload["outside_project"]), (["src/u.test.ts"], ["pkg/api/x.ts"]))

    def test_committed_deletion_and_outside_path(self):
        self.write({"src/util.ts": "export const v = 1\n", "src/a.test.ts": "import { v } from './util'\n"})
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "base")
        self.cli(self.repo, "index")
        self.git("rm", "-q", "src/util.ts")
        self.git("commit", "-qm", "drop")
        result = self.cli(self.repo, "affected", "src/util.ts", "../../outside.ts", "--json")
        payload = json.loads(result.stdout)
        self.assertEqual((result.returncode, payload["deleted"], payload["affected_tests"]),
                         (0, ["src/util.ts"], ["src/a.test.ts"]))

    def test_no_sync_on_old_index_is_a_clear_error_and_dotfiles_resolve(self):
        self.write({".eslintrc.js": "module.exports = {}\n", "b.ts": "export function b() {}\n"})
        self.cli(self.repo, "index")
        self.assertEqual(self.cli(self.repo, "impact", ".eslintrc.js").returncode, 0)
        db = sqlite3.connect(str(self.repo / ".codemap/graph.db"))
        with db:
            db.execute("UPDATE meta SET value='1'")
        db.close()
        result = self.cli(self.repo, "callers", "b", "--no-sync")
        self.assertEqual(result.returncode, 2)
        self.assertIn("another codemap version", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=1)
