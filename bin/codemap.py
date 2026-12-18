#!/usr/bin/env python3
"""codemap：純 Python 標準庫的程式碼知識圖譜 CLI。

用法：python3 ~/Agent_skill/bin/codemap.py <command> [options]
查詢指令執行前會自動增量同步（--no-sync 關閉），結果不會落後於磁碟上的檔案。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Dict, List

sys.path.insert(0, str(Path(__file__).resolve().parent))

from codemap_lib import INDEX_DIR_NAME, queries, store  # noqa: E402
from codemap_lib.render import (  # noqa: E402
    emit_json, print_definitions_missing, print_impact, print_node, print_relations, print_rows, print_status,
)

EXIT_NOT_INDEXED = 2
EXIT_NOT_FOUND = 3


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="codemap", description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)

    def command(name: str, help_text: str) -> argparse.ArgumentParser:
        child = sub.add_parser(name, help=help_text)
        child.add_argument("-p", "--path", default=".", help="專案路徑（預設：目前目錄往上找 .codemap/）")
        child.add_argument("-j", "--json", action="store_true", help="輸出 JSON")
        child.add_argument("--no-sync", action="store_true", help="查詢前不自動同步")
        return child

    command("index", "建立或重建索引（會在專案根目錄建立 .codemap/）")
    command("sync", "增量同步變動的檔案")
    command("status", "索引統計與待同步檔案")
    query = command("query", "依名稱搜尋符號（子字串，不分大小寫）")
    query.add_argument("text")
    query.add_argument("-k", "--kind", help="function / method / class / interface / route / ...")
    query.add_argument("-l", "--limit", type=int, default=30)
    for name, help_text in (("node", "符號原始碼（帶行號）+ 呼叫者摘要"), ("callers", "誰呼叫 / 引用它"),
                            ("callees", "它呼叫 / 引用了誰"), ("impact", "改它會影響哪些符號（反向遞移）")):
        child = command(name, help_text)
        child.add_argument("symbol")
        child.add_argument("-f", "--file", help="同名定義多處時，以路徑片段縮小範圍")
        child.add_argument("-l", "--limit", type=int, default=50)
        if name == "impact":
            child.add_argument("-d", "--depth", type=int, default=3)
    affected = command("affected", "改了這些檔案，哪些測試檔受影響")
    affected.add_argument("files", nargs="*")
    affected.add_argument("--stdin", action="store_true", help="從 stdin 讀檔案清單（例如 git diff --name-only）")
    affected.add_argument("-d", "--depth", type=int, default=5)
    affected.add_argument("--filter", help="自訂測試檔 glob（比對完整路徑或檔名）")
    affected.add_argument("-q", "--quiet", action="store_true", help="只輸出路徑")
    command("cycles", "列出循環 import（有循環時 exit 1）")
    return parser


def open_project(args: argparse.Namespace):
    start = Path(args.path).resolve()
    if args.command == "index":
        return start, store.open_db(start, create=True)
    root = store.find_project_root(start)
    if root is None:
        raise store.NotIndexedError(str(start))
    connection = store.open_db(root)
    if args.command not in ("sync", "status") and not args.no_sync:
        store.sync(connection, root)
    return root, connection


def run(args: argparse.Namespace) -> int:
    root, db = open_project(args)
    if args.command == "index":
        report = store.rebuild(db, root)
        print(f"Indexed {len(report.added)} files → {root / INDEX_DIR_NAME}")
        return 0
    if args.command == "sync":
        report = store.sync(db, root)
        print(f"Synced: +{len(report.added)} ~{len(report.modified)} -{len(report.removed)}")
        return 0
    if args.command == "status":
        return print_status(db, root, args.json)
    if args.command == "query":
        return print_rows(queries.search(db, args.text, args.kind, args.limit), args.json)
    if args.command == "affected":
        return run_affected(db, root, args)
    if args.command == "cycles":
        cycles = queries.import_cycles(db)
        if args.json:
            emit_json(cycles)
        else:
            print("\n".join(" ↔ ".join(c) for c in cycles) or "No circular imports")
        return 1 if cycles else 0
    definitions = queries.find_definitions(db, args.symbol, args.file)
    if not definitions:
        return print_definitions_missing(args.symbol)
    ids = [row.id for row in definitions]
    if args.command == "node":
        return print_node(root, definitions, queries.callers(db, ids, 10), args.json)
    if args.command == "impact":
        return print_impact(db, definitions, queries.impact(db, ids, args.depth), args.json)
    relations = queries.callers(db, ids, args.limit) if args.command == "callers" else queries.callees(db, ids, args.limit)
    return print_relations(args.command, definitions, relations, args.json)


def run_affected(db, root: Path, args: argparse.Namespace) -> int:
    changed: List[str] = list(args.files)
    if args.stdin:
        changed += [line.strip() for line in sys.stdin if line.strip()]
    normalized = [_relative_to(root, Path(p)) for p in changed]
    tests = queries.affected_tests(db, normalized, args.depth, args.filter)
    if args.json:
        emit_json({"changed": normalized, "affected_tests": tests})
    elif args.quiet:
        if tests:
            print("\n".join(tests))
    else:
        print(f"Affected tests ({len(tests)}):")
        print("\n".join(f"  {t}" for t in tests) or "  (none)")
    return 0


def _relative_to(root: Path, path: Path) -> str:
    absolute = path if path.is_absolute() else (Path.cwd() / path)
    try:
        return absolute.resolve().relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except store.NotIndexedError as error:
        message: Dict[str, str] = {
            "error": "not_indexed",
            "message": f"No {INDEX_DIR_NAME}/ index found from {error}. Building one is the user's decision: "
                       "ask before running `codemap index`. Until then, use the usual tools (Grep / Read).",
        }
        print(json.dumps(message, ensure_ascii=False) if args.json else message["message"], file=sys.stderr)
        return EXIT_NOT_INDEXED


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
