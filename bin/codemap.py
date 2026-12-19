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
from typing import Dict, List, Optional

sys.path.insert(0, str(Path(__file__).resolve().parent))

from codemap_lib import INDEX_DIR_NAME, affected, queries, store, vcs  # noqa: E402
from codemap_lib.render import (  # noqa: E402
    emit_json, print_definitions_missing, print_impact, print_node, print_relations, print_rows, print_status,
)

EXIT_NOT_INDEXED = 2
EXIT_NOT_FOUND = 3
EXIT_UNANALYZED = 4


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
    sync = command("sync", "增量同步變動的檔案")
    sync.add_argument("--verify", action="store_true", help="也比對 size 與 mtime 沒變的檔案內容（保留 mtime 的工具改過檔時用）")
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
    affected.add_argument("--stdin", action="store_true", help="從 stdin 讀檔案清單（例如 git diff --name-only --no-renames）")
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
    if args.command in ("sync", "status"):
        return root, connection
    if not args.no_sync:
        store.sync(connection, root)
    elif not store.schema_is_current(connection):
        raise store.IndexOutdatedError(str(root))
    return root, connection


def run(args: argparse.Namespace) -> int:
    root, db = open_project(args)
    if args.command == "index":
        report = store.rebuild(db, root)
        print(f"Indexed {len(report.added)} files → {root / INDEX_DIR_NAME}")
        return 0
    if args.command == "sync":
        report = store.sync(db, root, verify_content=args.verify)
        print(f"Synced: +{len(report.added)} ~{len(report.modified)} -{len(report.removed)}")
        return 0
    if args.command == "status":
        return print_status(db, root, args.json)
    if args.command == "query":
        return print_rows(queries.search(db, args.text, args.kind, args.limit), args.json)
    if args.command == "affected":
        return run_affected(db, root, args)
    if args.command == "cycles":
        cycles = affected.import_cycles(db)
        if args.json:
            emit_json(cycles)
        else:
            print("\n".join(" ↔ ".join(c) for c in cycles) or "No circular imports")
        return 1 if cycles else 0
    definitions = queries.find_definitions(db, args.symbol, args.file)
    if not definitions:
        unfiltered = queries.find_definitions(db, args.symbol) if args.file else []
        return print_definitions_missing(args.symbol, args.file, unfiltered)
    targets = queries.expand_targets(db, definitions)
    if args.command == "node":
        return print_node(root, definitions, queries.callers(db, targets, 10), args.json)
    if args.command == "impact":
        return print_impact(db, definitions, queries.impact(db, targets, args.depth), args.json)
    lookup = queries.callers if args.command == "callers" else queries.callees
    return print_relations(args.command, definitions, lookup(db, targets, args.limit), args.json)


def run_affected(db, root: Path, args: argparse.Namespace) -> int:
    indexed = {path for (path,) in db.execute("SELECT path FROM files")}
    # 命令列參數是手打的，相對目前目錄；目前目錄跟專案無關（不在專案內、也不是它的上層）時才相對
    # 專案根目錄。stdin 多半是 git diff --name-only，只以 git 根目錄解讀。每種輸入只用一個基準：
    # 退回另一個的話，monorepo 子專案會把其他 package 的路徑誤讀成專案內不存在的檔案
    cwd = Path.cwd().resolve()
    related = cwd == root or root in cwd.parents or cwd in root.parents
    raw = [(p, cwd if related else root) for p in args.files]
    if args.stdin:
        git_root = vcs.git_toplevel(root) or root
        # 只去掉行尾換行：檔名可以用空白開頭，git 不一定替它加引號
        raw += [(_unquote_git_path(line.rstrip("\r\n")), git_root) for line in sys.stdin if line.strip()]
    resolved = [(text, _relative_to(root, text, base)) for text, base in raw]
    normalized = [p for _, p in resolved if p is not None]
    outside = [text for text, p in resolved if p is None]
    missing = [p for p in normalized if p not in indexed and not (root / p).exists()]
    changes = affected.ChangeSet(normalized, lambda p: (root / p).exists(),
                                 vcs.git_known_paths(root, missing) if missing else set())
    result = affected.affected_tests(db, changes, args.depth, args.filter)
    if args.json:
        emit_json({"changed": normalized, "affected_tests": result.tests, "deleted": result.deleted,
                   "unanalyzed": result.unanalyzed, "outside_project": outside})
    else:
        if args.quiet:
            if result.tests:
                print("\n".join(result.tests))
        else:
            print(f"Affected tests ({len(result.tests)}):")
            print("\n".join(f"  {t}" for t in result.tests) or "  (none)")
        if result.unanalyzed:
            print("⚠ Impact unknown (not indexed, deleted non-source, or unknown path) — widen the test run: "
                  + ", ".join(result.unanalyzed), file=sys.stderr)
        if outside:
            print(f"Ignored {len(outside)} path(s) outside {root}", file=sys.stderr)
    # exit 4：有改動無法分析，自動化流程不應只跑上面的清單。專案外的路徑不屬於這個索引，不算
    return EXIT_UNANALYZED if result.unanalyzed else 0


def _relative_to(root: Path, raw: str, base: Path) -> Optional[str]:
    """以 base 解讀相對路徑，回傳相對專案根目錄的路徑；在專案外回傳 None。"""
    path = Path(raw)
    try:
        return (path if path.is_absolute() else base / path).resolve().relative_to(root).as_posix()
    except ValueError:
        return None


GIT_ESCAPES = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}


def _unquote_git_path(text: str) -> str:
    """git 預設（core.quotePath）把中文等檔名寫成 `"src/\\344\\270\\255.ts"`；還原成真正的路徑。"""
    if len(text) < 2 or not (text.startswith('"') and text.endswith('"')):
        return text
    try:
        return _decode_c_quoted(text[1:-1])
    except ValueError:
        return text  # 不是合法的 git 引號格式：照原樣當路徑，之後會列入 unanalyzed


def _decode_c_quoted(body: str) -> str:
    out, i = bytearray(), 0
    while i < len(body):
        if body[i] == "\\" and i + 1 < len(body):
            if body[i + 1] in "01234567":
                digits = body[i + 1:i + 4]
                if len(digits) != 3 or any(c not in "01234567" for c in digits):
                    raise ValueError("git always writes three octal digits")
                out.append(int(digits, 8))  # 超過 255 會丟 ValueError：不是 git 產生的格式
                i += 4
                continue
            if body[i + 1] not in GIT_ESCAPES:
                raise ValueError(f"unknown escape \\{body[i + 1]}")
            out.append(GIT_ESCAPES[body[i + 1]])
            i += 2
            continue
        out += body[i].encode("utf-8")
        i += 1
    if 0 in out:
        raise ValueError("NUL in path")
    return out.decode("utf-8", "surrogateescape")


def main(argv: List[str]) -> int:
    args = build_parser().parse_args(argv)
    try:
        return run(args)
    except store.IndexOutdatedError as error:
        message = {"error": "index_outdated",
                   "message": f"The index at {error} was built by another codemap version. "
                              "Drop --no-sync so the query rebuilds it."}
        print(json.dumps(message, ensure_ascii=False) if args.json else message["message"], file=sys.stderr)
        return EXIT_NOT_INDEXED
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
