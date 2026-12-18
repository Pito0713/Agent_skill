#!/usr/bin/env python3
"""codemap 測試：lexer / 抽取 / 端到端（建索引、查詢、增量同步）。

執行：python3 bin/test_codemap.py
"""

from __future__ import annotations

import io
import json
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

BIN = Path(__file__).resolve().parent
sys.path.insert(0, str(BIN))

import codemap  # noqa: E402
from codemap_lib.js_extract import extract_js  # noqa: E402
from codemap_lib.js_lexer import tokenize  # noqa: E402
from codemap_lib.py_extract import extract_python  # noqa: E402


class LexerTest(unittest.TestCase):
    def test_jsx_text_apostrophe_does_not_open_string(self):
        tokens = tokenize("const A = () => <p>Don't {go()}</p>;\nrun();", allow_jsx=True)
        names = [t.value for t in tokens if t.type == "id"]
        self.assertIn("go", names)
        self.assertIn("run", names)

    def test_regex_and_division(self):
        tokens = tokenize("const r = /a'b/g; const d = x / y; f();", allow_jsx=False)
        self.assertEqual([t.type for t in tokens].count("regex"), 1)
        self.assertIn("f", [t.value for t in tokens])

    def test_template_expression_tokens(self):
        tokens = tokenize("const s = `a ${load(1)} b`; const t = `/plain`;", allow_jsx=False)
        self.assertIn("load", [t.value for t in tokens])
        self.assertIn(("str", "/plain"), [(t.type, t.value) for t in tokens])


class JsExtractTest(unittest.TestCase):
    SOURCE = textwrap.dedent("""
        import def, { a as b, type T } from './x';
        export const LIMIT = 10;
        export function top(n: number): Map<string, T> { return helper(b(n)); }
        function helper(v) { return useState<Set<number>>(new Set()); }
        export default class Svc extends Base implements I {
          run(): void { this.step(); }
          step = async () => { top(1); };
        }
        const Comp = memo(() => <Row value={top(2)} />);
        const values = items.map(x => x * 2);
    """)

    def setUp(self):
        self.facts = extract_js(self.SOURCE, "a.tsx")
        self.by_name = {s.name: s for s in self.facts.symbols}

    def test_declarations_and_kinds(self):
        kinds = {name: s.kind for name, s in self.by_name.items()}
        self.assertEqual(kinds["LIMIT"], "constant")
        self.assertEqual(kinds["top"], "function")
        self.assertEqual(kinds["Svc"], "class")
        self.assertEqual(kinds["run"], "method")
        self.assertEqual(kinds["step"], "method")
        self.assertEqual(kinds["Comp"], "function")
        self.assertEqual(kinds["values"], "variable")  # `.map(x => ...)` 不是函式定義

    def test_exports(self):
        self.assertTrue(self.by_name["top"].is_exported)
        self.assertTrue(self.by_name["Svc"].is_default_export)
        self.assertFalse(self.by_name["helper"].is_exported)

    def test_refs_have_owner_and_qualifier(self):
        refs = [(r.kind, r.qualifier, r.name, self.facts.symbols[r.owner].name if r.owner is not None else None)
                for r in self.facts.refs if r.kind != "ref"]
        self.assertIn(("call", None, "helper", "top"), refs)
        self.assertIn(("call", "this", "step", "run"), refs)
        self.assertIn(("call", None, "top", "step"), refs)
        self.assertIn(("render", None, "Row", "Comp"), refs)
        self.assertIn(("extends", None, "Base", "Svc"), refs)
        self.assertIn(("implements", None, "I", "Svc"), refs)
        self.assertNotIn(("call", None, "Set", "helper"), refs)  # 泛型型別參數不是呼叫

    def test_imports(self):
        imports = {(i.local_name, i.imported_name, i.is_type_only) for i in self.facts.imports}
        self.assertEqual(imports, {("def", "default", False), ("b", "a", False), ("T", "T", True)})


class PyExtractTest(unittest.TestCase):
    def test_methods_calls_and_imports(self):
        facts = extract_python(textwrap.dedent("""
            from .util import helper as h
            import pkg.mod
            class A(Base):
                def run(self):
                    self.step()
                    h(pkg.mod.go())
                def step(self): pass
        """), "a.py")
        kinds = {s.name: s.kind for s in facts.symbols}
        self.assertEqual(kinds, {"A": "class", "run": "method", "step": "method"})
        refs = {(r.kind, r.qualifier, r.name) for r in facts.refs if r.kind != "ref"}
        self.assertTrue({("call", "self", "step"), ("call", None, "h"), ("extends", None, "Base")} <= refs)
        self.assertIn(("h", "helper", ".util"), {(i.local_name, i.imported_name, i.module) for i in facts.imports})

    def test_syntax_error_yields_empty_facts(self):
        self.assertEqual(extract_python("def broken(:\n", "b.py").symbols, [])


def run_cli(*args: str) -> tuple:
    buffer = io.StringIO()
    with redirect_stdout(buffer):
        code = codemap.main(list(args))
    return code, buffer.getvalue()


class EndToEndTest(unittest.TestCase):
    FILES = {
        "src/pricing.ts": "export function recalc(x) { return base(x); }\nfunction base(x) { return x; }\n",
        "src/index.ts": "export * from './pricing';\nexport { helper as aliased } from './util';\n",
        "src/util.ts": "export const helper = () => 1;\n",
        "src/batch.ts": "import { recalc, aliased } from './index';\nimport type { Foo } from './types';\n"
                        "export function apply() { return recalc(aliased()); }\n",
        "src/types.ts": "import { apply } from './batch';\nexport interface Foo { a: number }\n",
        "src/batch.test.ts": "import { apply } from './batch';\ntest('x', () => apply());\n",
        "server/app.ts": "import express from 'express';\nimport items from './items';\n"
                         "const app = express();\napp.use('/api/items', items);\n",
        "server/items.ts": "import { Router } from 'express';\nimport { recalc } from '../src/pricing';\n"
                           "const router = Router();\nrouter.post('/recalc', (req, res) => res.json(recalc(1)));\n"
                           "export default router;\n",
        "py/pkg/__init__.py": "",
        "py/pkg/core.py": "class Engine:\n    def run(self):\n        return self.step()\n    def step(self):\n        return 1\n",
        "py/main.py": "from pkg.core import Engine\n\ndef main():\n    return Engine().run()\n",
    }

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        for relative, content in self.FILES.items():
            (self.root / relative).parent.mkdir(parents=True, exist_ok=True)
            (self.root / relative).write_text(content, encoding="utf-8")
        self.assertEqual(run_cli("index", "-p", str(self.root))[0], 0)

    def tearDown(self):
        self.tmp.cleanup()

    def query_json(self, *args: str):
        code, output = run_cli(*args, "-p", str(self.root), "--json")
        self.assertEqual(code, 0, output)
        return json.loads(output)

    def caller_names(self, symbol: str):
        return {c["name"] for c in self.query_json("callers", symbol)["callers"]}

    def test_callers_follow_reexports_and_aliases(self):
        self.assertTrue({"apply", "POST /api/items/recalc"} <= self.caller_names("recalc"))
        self.assertIn("apply", self.caller_names("helper"))

    def test_python_method_and_class_resolution(self):
        self.assertIn("run", self.caller_names("step"))
        self.assertIn("main", self.caller_names("Engine"))

    def test_impact_reaches_transitive_callers(self):
        names = {a["name"] for a in self.query_json("impact", "base")["affected"]}
        self.assertTrue({"recalc", "apply"} <= names)

    def test_affected_tests_and_type_only_cycle_is_ignored(self):
        payload = self.query_json("affected", str(self.root / "src/pricing.ts"))
        self.assertEqual(payload["affected_tests"], ["src/batch.test.ts"])
        code, _ = run_cli("cycles", "-p", str(self.root))
        self.assertEqual(code, 0)  # batch ↔ types 只有 `import type`，不算循環

    def test_query_syncs_edits_and_deletions(self):
        time.sleep(0.01)
        (self.root / "src/batch.ts").write_text("export function apply() { return 1; }\n", encoding="utf-8")
        self.assertNotIn("apply", self.caller_names("recalc"))
        (self.root / "src/util.ts").unlink()
        self.assertEqual(self.query_json("query", "helper"), [])

    def test_not_indexed_exit_code(self):
        with tempfile.TemporaryDirectory() as empty:
            result = subprocess.run([sys.executable, str(BIN / "codemap.py"), "status", "-p", empty],
                                    capture_output=True, text=True)
        self.assertEqual(result.returncode, codemap.EXIT_NOT_INDEXED)
        self.assertIn("user's decision", result.stderr)

    def test_index_dir_ignores_itself(self):
        self.assertEqual((self.root / ".codemap/.gitignore").read_text(), "*\n")


if __name__ == "__main__":
    unittest.main(verbosity=1)
