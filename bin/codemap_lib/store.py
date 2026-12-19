"""SQLite 儲存、檔案探索與增量同步。"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

from . import DB_FILE_NAME, INDEX_DIR_NAME, SCHEMA_VERSION
from .js_extract import extract_js
from .model import FileFacts
from .py_extract import extract_python

JS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
SOURCE_EXTENSIONS = JS_EXTENSIONS + (".py",)
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__", INDEX_DIR_NAME, ".next", "coverage"}
MAX_FILE_BYTES = 1_000_000
BUSY_TIMEOUT_SECONDS = 5.0
TABLES = ("meta", "files", "symbols", "refs", "imports", "edges", "route_aliases")

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, path TEXT UNIQUE, language TEXT, size INTEGER, mtime_ns INTEGER, ctime_ns INTEGER, sha1 TEXT);
CREATE TABLE IF NOT EXISTS symbols (
  id INTEGER PRIMARY KEY, file_id INTEGER, name TEXT, kind TEXT, line INTEGER, end_line INTEGER,
  parent_id INTEGER, is_exported INTEGER, is_default INTEGER, label TEXT);
CREATE TABLE IF NOT EXISTS refs (
  id INTEGER PRIMARY KEY, file_id INTEGER, owner_id INTEGER, name TEXT, kind TEXT,
  qualifier TEXT, extra TEXT, line INTEGER);
CREATE TABLE IF NOT EXISTS imports (
  id INTEGER PRIMARY KEY, file_id INTEGER, local_name TEXT, imported_name TEXT, module TEXT,
  line INTEGER, is_type_only INTEGER, is_reexport INTEGER, resolved_file_id INTEGER);
CREATE TABLE IF NOT EXISTS edges (src_id INTEGER, dst_id INTEGER, kind TEXT, file_id INTEGER, line INTEGER);
CREATE TABLE IF NOT EXISTS route_aliases (symbol_id INTEGER, label TEXT);
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_refs_file ON refs(file_id);
CREATE INDEX IF NOT EXISTS idx_imports_file ON imports(file_id);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src_id);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_id);
"""


class NotIndexedError(Exception):
    """專案沒有 .codemap/ 索引；建不建索引由使用者決定。"""


class IndexOutdatedError(Exception):
    """索引是別版 codemap 建的，而這次查詢不允許重建（--no-sync）。"""


@dataclass
class SyncReport:
    added: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)
    touched: List[str] = field(default_factory=list)  # 只有 mtime 變、內容相同
    # touched 檔案比對內容「之前」取的時間戳：比對後檔案又被改，寫入的舊時間戳會讓下次同步再看到它
    touched_stamps: Dict[str, Tuple[int, int, int]] = field(default_factory=dict)

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.modified or self.removed or self.touched)


def find_project_root(start: Path) -> Optional[Path]:
    for candidate in [start, *start.parents]:
        if (candidate / INDEX_DIR_NAME / DB_FILE_NAME).exists():
            return candidate
    return None


def db_path(root: Path) -> Path:
    return root / INDEX_DIR_NAME / DB_FILE_NAME


def open_db(root: Path, create: bool = False) -> sqlite3.Connection:
    path = db_path(root)
    if not path.exists() and not create:
        raise NotIndexedError(str(root))
    if create:
        path.parent.mkdir(exist_ok=True)
        # 索引是本機快取，自己忽略自己，不會出現在 git status
        (path.parent / ".gitignore").write_text("*\n", encoding="utf-8")
    # autocommit：交易由 _write_transaction 明確控制；查詢不必拿寫鎖
    connection = sqlite3.connect(str(path), timeout=BUSY_TIMEOUT_SECONDS, isolation_level=None)
    if create:
        connection.executescript(SCHEMA)
    # 既有索引不在這裡改表：舊版的表結構留給 rebuild 在同一個交易裡整個換掉
    return connection


def discover_files(root: Path) -> List[str]:
    """git repo 用 git ls-files（尊重 .gitignore）；否則走目錄並略過常見產出目錄。"""
    try:
        output = subprocess.run(
            ["git", "ls-files", "-co", "--exclude-standard", "-z"],
            cwd=root, capture_output=True, check=True,
        ).stdout.decode("utf-8", "replace")
        candidates = [p for p in output.split("\0") if p]
    except (subprocess.CalledProcessError, FileNotFoundError):
        candidates = []
        for directory, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
            for name in filenames:
                candidates.append(os.path.relpath(os.path.join(directory, name), root))
    return sorted(
        p for p in candidates
        if p.endswith(SOURCE_EXTENSIONS) and not p.endswith(".min.js")
        and not any(part in SKIP_DIRS for part in Path(p).parts[:-1])
        and (root / p).is_file() and (root / p).stat().st_size <= MAX_FILE_BYTES
    )


def extract_source(relative: str, source: str) -> FileFacts:
    if relative.endswith(".py"):
        return extract_python(source, relative)
    return extract_js(source, relative)


def stored_files(connection: sqlite3.Connection) -> Dict[str, Tuple[int, Tuple[int, int, int], str]]:
    """path → (file id, (size, mtime, ctime), sha1)。"""
    rows = connection.execute("SELECT path, id, size, mtime_ns, ctime_ns, sha1 FROM files")
    return {path: (file_id, (size, mtime, ctime), sha) for path, file_id, size, mtime, ctime, sha in rows}


def _stamp(path: Path) -> Tuple[int, int, int]:
    """ctime 也要比：保留 mtime 的工具（os.utime、rsync -t）改不了 ctime。"""
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def pending_changes(connection: sqlite3.Connection, root: Path) -> SyncReport:
    """只比對 (size, mtime, ctime)；status 用來列出待同步檔案，不讀內容。舊版索引回傳空報告。"""
    if not schema_is_current(connection):
        return SyncReport()
    return _pending(stored_files(connection), root)


def _pending(stored: Dict[str, Tuple[int, Tuple[int, int, int], str]], root: Path) -> SyncReport:
    report = SyncReport()
    current = set()
    for relative in discover_files(root):
        try:
            stamp = _stamp(root / relative)
        except FileNotFoundError:
            continue  # 探索後才被刪掉：當成已刪除
        current.add(relative)
        if relative not in stored:
            report.added.append(relative)
        elif stamp != stored[relative][1]:
            report.modified.append(relative)
    report.removed = sorted(set(stored) - current)
    return report


def sync(connection: sqlite3.Connection, root: Path, verify_content: bool = False) -> SyncReport:
    """增量同步。沒有變更時完全不寫入；索引版本不符時整個重建，成功後才寫入新版本號。

    verify_content：連 size 與 mtime 都沒變的檔案也比對內容雜湊（給會保留 mtime 的工具用）。
    """
    if not schema_is_current(connection):
        return rebuild(connection, root)
    if not _detect_changes(connection, root, verify_content).has_changes:
        return SyncReport()
    with _write_transaction(connection):
        # 取得寫鎖後重新比對：等鎖期間別的程序可能已經同步過同一批檔案
        report = _detect_changes(connection, root, verify_content)
        _apply_changes(connection, root, report)
    return report


def rebuild(connection: sqlite3.Connection, root: Path) -> SyncReport:
    with _write_transaction(connection):
        # 整個重建資料表：舊版索引的欄位可能不同，只清資料列不夠
        for table in TABLES:
            connection.execute(f"DROP TABLE IF EXISTS {table}")  # noqa: S608 — 表名是固定常數
        for statement in SCHEMA.split(";"):
            if statement.strip():
                connection.execute(statement)
        report = SyncReport(added=discover_files(root))
        _apply_changes(connection, root, report)
        connection.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    return report


@contextmanager
def _write_transaction(connection: sqlite3.Connection) -> Iterator[None]:
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
        connection.execute("COMMIT")
    except BaseException:
        if connection.in_transaction:  # COMMIT 本身失敗也要還原，連線才能再開新交易
            connection.execute("ROLLBACK")
        raise


def _detect_changes(connection: sqlite3.Connection, root: Path, verify_content: bool) -> SyncReport:
    """(size, mtime) 有變的檔案再比雜湊；內容沒變只更新 metadata，不列入變更。"""
    stored = stored_files(connection)  # 只讀一次：兩次讀之間別的程序可能已同步，比對基準會不一致
    candidates = _pending(stored, root)
    report = SyncReport(added=candidates.added, removed=candidates.removed)
    suspects = set(candidates.modified)
    if verify_content:
        suspects |= set(stored) - set(candidates.removed) - set(candidates.modified)
    for relative in sorted(suspects):
        stamp = _stamp(root / relative)
        if _sha1((root / relative).read_bytes()) != stored[relative][2]:
            report.modified.append(relative)
        elif relative in candidates.modified:
            report.touched.append(relative)
            report.touched_stamps[relative] = stamp
    return report


def _apply_changes(connection: sqlite3.Connection, root: Path, report: SyncReport) -> None:
    from .resolve import resolve_all  # 避免循環 import

    stored = stored_files(connection)
    for relative in report.touched:
        connection.execute("UPDATE files SET size=?, mtime_ns=?, ctime_ns=? WHERE path=?",
                           (*report.touched_stamps[relative], relative))
    for relative in report.removed + report.modified:
        _delete_file(connection, stored[relative][0])
    for relative in report.added + report.modified:
        _insert_file(connection, root, relative)
    if report.added or report.modified or report.removed:
        resolve_all(connection)


def _meta(connection: sqlite3.Connection, key: str) -> Optional[str]:
    try:
        row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    except sqlite3.OperationalError:
        return None  # 沒有 meta 表：不完整或非常舊的索引，當成版本不符
    return row[0] if row else None


def schema_is_current(connection: sqlite3.Connection) -> bool:
    """版本號相符且表都在；只看版本號的話，缺表的索引會在查詢時才出錯。"""
    if _meta(connection, "schema_version") != str(SCHEMA_VERSION):
        return False
    names = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return set(TABLES) <= names


def _sha1(content: bytes) -> str:
    return hashlib.sha1(content).hexdigest()  # noqa: S324 — 變更偵測，非安全用途


def _delete_file(connection: sqlite3.Connection, file_id: int) -> None:
    for table in ("symbols", "refs", "imports"):
        connection.execute(f"DELETE FROM {table} WHERE file_id=?", (file_id,))  # noqa: S608
    connection.execute("DELETE FROM files WHERE id=?", (file_id,))


def _insert_file(connection: sqlite3.Connection, root: Path, relative: str) -> None:
    # 先取時間戳再讀一次內容，抽取與雜湊都用這份內容：讀檔前後被改，下次同步會因時間戳不同而重查
    stamp = _stamp(root / relative)
    content = (root / relative).read_bytes()
    facts = extract_source(relative, content.decode("utf-8", errors="replace"))
    cursor = connection.execute(
        "INSERT INTO files (path, language, size, mtime_ns, ctime_ns, sha1) VALUES (?, ?, ?, ?, ?, ?)",
        (relative, facts.language, *stamp, _sha1(content)),
    )
    file_id = cursor.lastrowid
    line_count = content.count(b"\n") + 1
    file_symbol = connection.execute(
        "INSERT INTO symbols (file_id, name, kind, line, end_line, parent_id, is_exported, is_default) "
        "VALUES (?, ?, 'file', 1, ?, NULL, 0, 0)",
        (file_id, Path(relative).name, line_count),
    ).lastrowid
    ids: List[int] = [connection.execute(
        "INSERT INTO symbols (file_id, name, kind, line, end_line, is_exported, is_default) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (file_id, symbol.name, symbol.kind, symbol.line, symbol.end_line, int(symbol.is_exported),
         int(symbol.is_default_export)),
    ).lastrowid for symbol in facts.symbols]
    # parent 可能排在後面（route 先於 router 變數收集），全部插入後再補
    connection.executemany("UPDATE symbols SET parent_id=? WHERE id=?", [
        (ids[symbol.parent], ids[index]) for index, symbol in enumerate(facts.symbols)
        if symbol.parent is not None and symbol.parent < len(ids)])
    connection.executemany(
        "INSERT INTO refs (file_id, owner_id, name, kind, qualifier, extra, line) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(file_id, ids[r.owner] if r.owner is not None else file_symbol, r.name, r.kind, r.qualifier, r.extra, r.line)
         for r in facts.refs],
    )
    connection.executemany(
        "INSERT INTO imports (file_id, local_name, imported_name, module, line, is_type_only, is_reexport) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        [(file_id, i.local_name, i.imported_name, i.module, i.line, int(i.is_type_only), int(i.is_reexport))
         for i in facts.imports],
    )
