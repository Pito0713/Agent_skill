#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-18 第二輪 Codex 對抗驗證找到的問題（每個案例都是報告裡的反例）。

執行：python3 bin/test_codemap_round2.py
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
from unittest.mock import patch

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

from codemap_lib import queries, store  # noqa: E402
from codemap_lib.js_extract import extract_js  # noqa: E402
from codemap_lib.py_extract import extract_python  # noqa: E402

GIT = ["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", "-c", "commit.gpgsign=false"]


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def index(self, files, git=False):
        for name, body in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(body), encoding="utf-8")
        if git:
            subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
            subprocess.run(GIT + ["add", "-A"], cwd=self.root, check=True)
            subprocess.run(GIT + ["commit", "-qm", "base"], cwd=self.root, check=True)
        self.assertEqual(self.cli("index").returncode, 0)

    def cli(self, *args, stdin="", cwd=None):
        return subprocess.run([sys.executable, "-B", str(BIN / "codemap.py"), *args, "-p", str(self.root)],
                              cwd=cwd or self.root, input=stdin, text=True, capture_output=True, timeout=30)

    def affected_tests_for(self, *paths, depth="5"):
        result = self.cli("affected", *paths, "-d", depth, "--quiet")
        return result.returncode, result.stdout.split()

    def names(self, *args):
        result = self.cli(*args, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        rows = payload.get("affected") or payload.get("callers") or payload.get("callees") or []
        return {row["name"] for row in rows}


class DeletedFileTest(Project):
    def test_import_redirected_to_package_init_or_index(self):
        self.index({"pkg/__init__.py": "", "pkg/sub.py": "def f():\n    pass\n", "test_m.py": "from pkg import sub\n",
                    "x.ts": "export const a = 1\n", "x/index.ts": "export const a = 2\n",
                    "x.test.ts": "import { a } from './x'\n"})
        (self.root / "pkg/sub.py").unlink()
        (self.root / "x.ts").unlink()
        self.assertEqual(self.affected_tests_for("pkg/sub.py"), (0, ["test_m.py"]))
        self.assertEqual(self.affected_tests_for("x.ts"), (0, ["x.test.ts"]))

    def test_unknown_or_non_source_paths_exit_4(self):
        self.index({"a.ts": "export const a = 1\n", "a.test.ts": "import { a } from './a'\n",
                    "config.json": "{}"}, git=True)
        (self.root / "config.json").unlink()
        self.assertEqual(self.affected_tests_for("bogus.ts")[0], 4)  # git 沒記錄：打錯路徑
        self.assertEqual(self.affected_tests_for("config.json")[0], 4)  # 刪掉的非原始碼
        (self.root / "a.ts").unlink()
        self.assertEqual(self.affected_tests_for("a.ts"), (0, ["a.test.ts"]))  # git 有記錄的原始碼

    def test_depth_zero_does_not_include_importers(self):
        self.index({"x.ts": "export const a = 1\n", "a.test.ts": "import { a } from './x'\n"})
        (self.root / "x.ts").unlink()
        self.assertEqual(self.affected_tests_for("x.ts", depth="0"), (0, []))

    def test_stdin_paths_are_relative_to_git_root(self):
        self.index({"src/x.ts": "export const v = 1\n", "src/x.test.ts": "import { v } from './x'\n",
                    "pkg/src/x.ts": "export const w = 1\n", "pkg/src/x.test.ts": "import { w } from './x'\n"}, git=True)
        result = self.cli("affected", "--stdin", "--quiet", stdin="src/x.ts\n", cwd=self.root / "pkg")
        self.assertEqual(result.stdout.split(), ["src/x.test.ts"])


class FileTargetTest(Project):
    FILES = {
        "src/pricing.ts": "export function calc() { return 1 }\n",
        "src/index.ts": "export { calc } from './pricing'\n",
        "src/batch.ts": "import { calc } from './index'\nexport function batch() { return calc() }\n",
    }

    def test_barrel_file_impact_and_callers(self):
        self.index(self.FILES)
        self.assertEqual(self.names("impact", "src/index.ts"), {"batch.ts", "batch"})
        self.assertEqual(self.names("callers", "src/index.ts"), {"batch.ts", "batch"})

    def test_full_path_is_exact_and_like_wildcards_are_escaped(self):
        self.index({"src/x.ts": "export const v = 1\n", "pkg/src/x.ts": "import { v } from '../../src/x'\nexport const w = v\n",
                    "pkg/src/fooXbar.ts": "export const z = 1\n", "src/foo_bar.ts": "export const y = 1\n"})
        self.assertEqual(self.names("impact", "src/x.ts"), {"x.ts", "w"})
        result = json.loads(self.cli("node", "foo_bar.ts", "--json").stdout)
        self.assertEqual([d["path"] for d in result["definitions"]], ["src/foo_bar.ts"])

    def test_same_name_definitions_keep_their_calls(self):
        self.index({"a.ts": "export function run() {}\n",
                    "b.ts": "import { run as original } from './a'\nexport function run() { original() }\n"})
        self.assertIn("run", self.names("callees", "run", "-f", "b.ts"))
        payload = json.loads(self.cli("callees", "run", "--json").stdout)
        self.assertEqual(payload["by_relation"].get("calls"), 1)


class RouteTest(Project):
    def test_routers_in_one_file_mount_separately_and_alias_is_displayed(self):
        self.index({
            "app.ts": "import express from 'express'\nimport { a, b } from './r'\nconst app = express()\n"
                      "app.use('/v1', a)\napp.use('/v2', b)\napp.use('/v3', b)\n",
            "r.ts": "import { Router } from 'express'\nexport const a = Router()\nexport const b = Router()\n"
                    "a.get('/one', (q, s) => s.end())\nb.get('/two', (q, s) => s.end())\n",
        })
        routes = json.loads(self.cli("query", "/", "-k", "route", "--json").stdout)
        self.assertEqual(sorted(r["name"] for r in routes), ["GET /v1/one", "GET /v2/two", "GET /v3/two"])
        node = json.loads(self.cli("node", "GET /v3/two", "--json").stdout)
        self.assertEqual(node["definitions"][0]["name"], "GET /v3/two")


class ScopeTest(unittest.TestCase):
    HEADER = "import { run } from './lib'\nimport * as lib from './lib'\nimport { Button } from './b'\n"

    def js_refs(self, body):
        return {(r.name, r.line, r.qualifier, r.kind) for r in extract_js(self.HEADER + body, "a.tsx").refs}

    def test_js_bindings_are_scoped(self):
        refs = self.js_refs("function f() {\n  xs.map(run => run())\n  run()\n}\n"
                            "function g<T>(run: () => T) { run() }\n"
                            "function h() { const a = 1, run = injected; run() }\n"
                            "function i() { const { run: alias } = o; run() }\n"
                            "function j() { const k: (run: string) => void = cb; run() }\n"
                            "function m() { if (a) { const run = 1 } run() }\n")
        self.assertEqual(sorted(line for name, line, q, kind in refs if name == "run" and kind == "call"), [6, 10, 11, 12])

    def test_js_qualified_and_jsx_respect_parameters(self):
        refs = self.js_refs("function f(lib, Button) { lib.run(); return <Button /> }\n")
        self.assertIn(("run", 4, "?", "call"), refs)
        self.assertNotIn("Button", {name for name, line, q, kind in refs if line == 4})

    def test_python_nested_scopes_do_not_leak(self):
        source = ("def run():\n    pass\n\ndef outer(xs):\n    def inner():\n        run = 1\n"
                  "    [run for run in xs]\n    f = lambda run: run()\n    run()\n    return [run() for run in xs]\n")
        calls = [r.line for r in extract_python(source, "a.py").refs if r.name == "run" and r.kind == "call"]
        self.assertEqual(calls, [9])
        refs = extract_python("import mod\ndef f(mod):\n    mod.run()\n", "a.py").refs
        self.assertEqual([(r.name, r.qualifier) for r in refs if r.name == "run"], [("run", "?")])


class StoreTest(Project):
    def setUp(self):
        super().setUp()
        (self.root / "main.py").write_text("def first():\n    return 1\n", encoding="utf-8")
        self.db = store.open_db(self.root, create=True)
        store.rebuild(self.db, self.root)

    def tearDown(self):
        self.db.close()
        super().tearDown()

    def make_v1(self):
        self.db.executescript(
            "CREATE TABLE f2 AS SELECT id, path, language, size, mtime_ns, sha1 FROM files; DROP TABLE files;"
            "ALTER TABLE f2 RENAME TO files; DROP TABLE route_aliases; UPDATE meta SET value='1';")

    def test_v1_structure_status_does_not_crash_or_alter_tables(self):
        self.make_v1()
        before = self.db.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall()
        result = self.cli("status")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("next query rebuilds", result.stdout)
        self.assertEqual(self.db.execute("SELECT sql FROM sqlite_master ORDER BY name").fetchall(), before)
        self.assertEqual(self.cli("node", "first").returncode, 0)
        self.assertTrue(store.schema_is_current(self.db))

    def test_verify_compares_content_when_stamps_match(self):
        self.db.execute("UPDATE files SET sha1='stale'")
        self.assertFalse(store.sync(self.db, self.root).has_changes)
        self.assertEqual(store.sync(self.db, self.root, verify_content=True).modified, ["main.py"])

    def test_file_changed_during_extraction_is_reindexed(self):
        path = self.root / "main.py"
        path.write_text("def second():\n    return 2\n", encoding="utf-8")
        original = store.extract_source

        def extract_then_edit(relative, source):
            facts = original(relative, source)
            path.write_text("def third():\n    return 3\n", encoding="utf-8")
            os.utime(path, ns=(1, 1))  # 確保時間戳不同
            return facts

        with patch.object(store, "extract_source", extract_then_edit):
            store.sync(self.db, self.root)
        store.sync(self.db, self.root)
        self.assertEqual([r.name for r in queries.search(self.db, "", "function", 10)], ["third"])

    def test_store_read_once_before_lock(self):
        other = store.open_db(self.root)
        (self.root / "extra.py").write_text("def a():\n    pass\n", encoding="utf-8")
        original = store._pending
        calls = []

        def interleave(stored, root):
            calls.append(1)
            if len(calls) == 1:  # 第一次比對前：另一個程序搶先同步，接著檔案又被改
                store.sync(other, root)
                (self.root / "extra.py").write_text("def b():\n    pass\n", encoding="utf-8")
                os.utime(self.root / "extra.py", ns=(2, 2))
            return original(stored, root)

        with patch.object(store, "_pending", interleave):
            store.sync(self.db, self.root)
        other.close()
        self.assertEqual(sorted(r.name for r in queries.search(self.db, "", "function", 10)), ["b", "first"])

    def test_commit_failure_rolls_back(self):
        (self.root / "extra.py").write_text("def a():\n    pass\n", encoding="utf-8")
        self.db.set_authorizer(lambda action, arg, *rest: sqlite3.SQLITE_DENY
                               if action == sqlite3.SQLITE_TRANSACTION and arg == "COMMIT" else sqlite3.SQLITE_OK)
        with self.assertRaises(sqlite3.DatabaseError):
            store.sync(self.db, self.root)
        self.assertFalse(self.db.in_transaction)
        self.db.set_authorizer(lambda *args: sqlite3.SQLITE_OK)  # Python 3.9 不接受 None
        self.assertEqual(store.sync(self.db, self.root).added, ["extra.py"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
