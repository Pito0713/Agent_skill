#!/usr/bin/env python3
"""codemap 回歸測試：2026-12-18 對抗驗證報告的 P1 / P2 問題。

執行：python3 bin/test_codemap_regressions.py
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


class ProjectCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name).resolve()

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, files):
        for name, body in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(body), encoding="utf-8")

    def cli(self, *args, stdin=""):
        return subprocess.run([sys.executable, "-B", str(BIN / "codemap.py"), *args, "-p", str(self.root)],
                              cwd=self.root, input=stdin, text=True, capture_output=True, timeout=30)

    def index(self, files):
        self.write(files)
        result = self.cli("index")
        self.assertEqual(result.returncode, 0, result.stderr)

    def json_of(self, *args):
        result = self.cli(*args, "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)


class AffectedTest(ProjectCase):
    FILES = {
        "base.ts": "export function inc(x: number) { return x + 1; }\n",
        "mid.ts": "import { inc } from './base';\nexport function apply() { return inc(4); }\n",
        "mid.test.ts": "import { apply } from './mid';\ntest('a', () => apply());\n",
    }

    def test_deleted_file_still_finds_tests_on_repeated_queries(self):
        self.index(self.FILES)
        (self.root / "base.ts").unlink()
        for _ in range(2):  # 第一次查詢就會同步掉 base.ts；第二次不能因此漏測
            result = self.cli("affected", "--stdin", "--quiet", stdin="base.ts\n")
            self.assertEqual((result.returncode, result.stdout.split()), (0, ["mid.test.ts"]))
        self.assertEqual(self.json_of("affected", "base.ts")["deleted"], ["base.ts"])

    def test_unindexed_existing_path_exits_4(self):
        self.index({**self.FILES, "config.json": "{}"})
        result = self.cli("affected", "config.json")
        self.assertEqual(result.returncode, 4)
        self.assertIn("widen the test run", result.stderr)


class FileTargetTest(ProjectCase):
    def test_file_impact_and_callers_use_importers(self):
        self.index({
            "db.ts": "export function getDb() { return 1; }\nexport const NAME = 'x';\n",
            "a.ts": "import { getDb } from './db';\nexport function useA() { return getDb(); }\n",
            "b.ts": "import { NAME } from './db';\nexport function useB() { return NAME; }\n",
        })
        names = {row["name"] for row in self.json_of("impact", "db.ts")["affected"]}
        self.assertTrue({"useA", "useB", "a.ts", "b.ts"} <= names)
        self.assertFalse({"getDb", "NAME"} & names)  # 被查詢的檔案自己的符號不算影響
        callers = {row["path"] for row in self.json_of("callers", "db.ts")["callers"]}
        self.assertEqual(callers, {"a.ts", "b.ts"})


class SchemaTest(ProjectCase):
    def test_old_schema_is_rebuilt_before_answering(self):
        self.index({"m.py": "def current():\n    return 1\n"})
        db = sqlite3.connect(str(self.root / ".codemap/graph.db"))
        with db:
            db.execute("UPDATE meta SET value='0' WHERE key='schema_version'")
            db.execute("UPDATE symbols SET name='obsolete' WHERE name='current'")
        db.close()
        self.assertFalse(self.json_of("status")["schema_current"])
        names = [row["name"] for row in self.json_of("query", "", "-k", "function")]
        self.assertEqual(names, ["current"])
        self.assertTrue(self.json_of("status")["schema_current"])


class OutputTest(ProjectCase):
    def test_unmatched_file_filter_is_exit_3_not_widened(self):
        self.index({"one.py": "def work():\n    return 1\n", "two.py": "def work():\n    return 2\n"})
        result = self.cli("node", "work", "-f", "missing.py")
        self.assertEqual(result.returncode, 3)
        self.assertIn("one.py, two.py", result.stderr)

    def test_truncation_is_reported(self):
        callers = "".join(f"def c{i}():\n    return target()\n" for i in range(5))
        self.index({"m.py": "def target():\n    return 1\n" + callers})
        payload = self.json_of("callers", "target", "-l", "2")
        self.assertEqual((len(payload["callers"]), payload["total"], payload["truncated"]), (2, 5, True))
        self.assertEqual(payload["by_relation"], {"calls": 5})
        self.assertIn("showing 2 of 5", self.cli("callers", "target", "-l", "2").stdout)


class SyncTest(ProjectCase):
    def setUp(self):
        super().setUp()
        self.write({"main.py": "def first():\n    return 1\n"})
        self.db = store.open_db(self.root, create=True)
        store.rebuild(self.db, self.root)

    def tearDown(self):
        self.db.close()
        super().tearDown()

    def test_unchanged_sync_writes_nothing_and_ignores_writer_lock(self):
        before = self.db.total_changes
        for _ in range(5):
            store.sync(self.db, self.root)
        self.assertEqual(self.db.total_changes, before)
        other = store.open_db(self.root)
        other.execute("BEGIN IMMEDIATE")
        try:
            self.assertFalse(store.sync(self.db, self.root).has_changes)
        finally:
            other.execute("ROLLBACK")
            other.close()

    def test_overlapping_sync_rechecks_under_lock(self):
        second = store.open_db(self.root)
        self.write({"extra.py": "def added():\n    return 2\n"})
        original = store._detect_changes
        interleaved = []

        def interleave(connection, project, verify):
            pending = original(connection, project, verify)
            if connection is self.db and pending.added and not interleaved:
                interleaved.append(True)
                store.sync(second, project)  # 另一個程序在第一次比對之後、取得寫鎖之前搶先同步了同一個新檔
            return pending

        with patch.object(store, "_detect_changes", interleave):
            store.sync(self.db, self.root)
        second.close()
        self.assertEqual(interleaved, [True])  # 確認交錯真的發生，測試才有意義
        self.assertEqual(len(queries.find_definitions(self.db, "added")), 1)

    def test_content_change_with_preserved_size_and_mtime(self):
        path = self.root / "main.py"
        before = path.stat()
        path.write_text("def other():\n    return 2\n", encoding="utf-8")
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        store.sync(self.db, self.root)
        self.assertEqual([r.name for r in queries.search(self.db, "", "function", 10)], ["other"])
        self.assertTrue(store.schema_is_current(self.db))


class ExtractionTest(ProjectCase):
    def test_dual_mount_keeps_both_prefixes(self):
        self.index({
            "app.ts": "import express from 'express';\nimport users from './users';\n"
                      "const app = express();\napp.use('/v1', users);\napp.use('/v2', users);\n",
            "users.ts": "import { Router } from 'express';\nconst router = Router();\n"
                        "router.get('/users', (req, res) => res.json([]));\nexport default router;\n",
        })
        names = sorted(row["name"] for row in self.json_of("query", "users", "-k", "route"))
        self.assertEqual(names, ["GET /v1/users", "GET /v2/users"])
        self.assertEqual(len(self.json_of("node", "GET /v1/users")["definitions"]), 1)

    def test_empty_named_import_is_runtime_dependency(self):
        self.index({"a.mjs": "import {} from './b.mjs';\n", "b.mjs": "import './a.mjs';\n"})
        result = self.cli("cycles", "--json")
        self.assertEqual((result.returncode, json.loads(result.stdout)), (1, [["a.mjs", "b.mjs"]]))

    def test_parameters_shadow_module_names(self):
        self.index({
            "lib.ts": "export function dispatch() { return 1; }\n",
            "main.ts": "import { dispatch } from './lib';\nexport function real() { return dispatch(); }\n"
                       "export function other(dispatch: () => number) { return dispatch(); }\n",
            "m.py": "def run():\n    return 1\n\ndef real():\n    return run()\n\ndef other(run):\n    return run()\n",
        })
        ts_callers = [r["name"] for r in self.json_of("callers", "dispatch", "-f", "lib.ts")["callers"]
                      if "calls" in r["relations"]]
        self.assertEqual(ts_callers, ["real"])
        self.assertEqual([r["name"] for r in self.json_of("impact", "run", "--depth", "1")["affected"]], ["real"])

    def test_parameter_type_annotations_are_not_bindings(self):
        facts = extract_js(textwrap.dedent("""
            import { Row, Opt, Field } from './t';
            export function f(items: Row[], m: Map<string, Array<Opt>>, { a, b: c }: Field = {}, cb: () => Row) {
              return items.map(i => a + c);
            }
            export function g(Row: number) { return Row; }
            export const h = (o: Opt): Field => p.catch(() => ({ [o.k]: Row }));
        """), "x.ts")
        refs = {(r.name, r.line) for r in facts.refs}
        self.assertTrue({("Row", 3), ("Opt", 3), ("Field", 3)} <= refs)
        self.assertNotIn(("Row", 6), refs)
        self.assertTrue({("Field", 7), ("Row", 7)} <= refs)  # 回傳型別、`.catch(`、前一個函式的參數都不遮蔽
        self.assertFalse({"items", "a", "c", "i", "o"} & {name for name, _ in refs})

    def test_jsx_attributes_and_nested_jsx(self):
        facts = extract_js(textwrap.dedent("""
            export function Page() {
              return <Header action={<Button onClick={save} />} onClose={done}
                onCancel={() => reset()} />;
            }
            const SQL = `
              SELECT ${cols}
              FROM t`;
            export function after() { return 1; }
        """), "p.tsx")
        refs = {(r.kind, r.name) for r in facts.refs if r.kind != "ref"}
        self.assertIn(("render", "Button"), refs)
        self.assertIn(("call", "reset"), refs)
        self.assertNotIn(("call", "done"), refs)  # `onClose={done}` 後面的 `{() => ...}` 不是呼叫
        self.assertIn("after", [s.name for s in facts.symbols])


if __name__ == "__main__":
    unittest.main(verbosity=1)
