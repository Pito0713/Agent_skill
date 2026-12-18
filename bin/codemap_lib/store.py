"""SQLite 儲存、檔案探索與增量同步。"""

from __future__ import annotations

import hashlib
import os
import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import DB_FILE_NAME, INDEX_DIR_NAME, SCHEMA_VERSION
from .js_extract import extract_js
from .model import FileFacts
from .py_extract import extract_python

JS_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs")
SOURCE_EXTENSIONS = JS_EXTENSIONS + (".py",)
SKIP_DIRS = {".git", "node_modules", "dist", "build", ".venv", "venv", "__pycache__", INDEX_DIR_NAME, ".next", "coverage"}
MAX_FILE_BYTES = 1_000_000

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS files (
  id INTEGER PRIMARY KEY, path TEXT UNIQUE, language TEXT, size INTEGER, mtime_ns INTEGER, sha1 TEXT);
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
CREATE INDEX IF NOT EXISTS idx_symbols_name ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_refs_file ON refs(file_id);
CREATE INDEX IF NOT EXISTS idx_imports_file ON imports(file_id);
CREATE INDEX IF NOT EXISTS idx_edges_src ON edges(src_id);
CREATE INDEX IF NOT EXISTS idx_edges_dst ON edges(dst_id);
"""


class NotIndexedError(Exception):
    """專案沒有 .codemap/ 索引；建不建索引由使用者決定。"""


@dataclass
class SyncReport:
    added: List[str] = field(default_factory=list)
    modified: List[str] = field(default_factory=list)
    removed: List[str] = field(default_factory=list)

    @property
    def has_changes(self) -> bool:
        return bool(self.added or self.modified or self.removed)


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
    connection = sqlite3.connect(str(path))
    connection.executescript(SCHEMA)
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


def extract_file(root: Path, relative: str) -> FileFacts:
    source = (root / relative).read_text(encoding="utf-8", errors="replace")
    if relative.endswith(".py"):
        return extract_python(source, relative)
    return extract_js(source, relative)


def stored_files(connection: sqlite3.Connection) -> Dict[str, Tuple[int, int, int, str]]:
    rows = connection.execute("SELECT path, id, size, mtime_ns, sha1 FROM files")
    return {path: (file_id, size, mtime, sha) for path, file_id, size, mtime, sha in rows}


def pending_changes(connection: sqlite3.Connection, root: Path) -> SyncReport:
    """只比對 (size, mtime)；status 用來列出待同步檔案，不讀內容。"""
    stored = stored_files(connection)
    report = SyncReport()
    current = discover_files(root)
    for relative in current:
        stat = (root / relative).stat()
        if relative not in stored:
            report.added.append(relative)
        elif (stat.st_size, stat.st_mtime_ns) != stored[relative][1:3]:
            report.modified.append(relative)
    report.removed = sorted(set(stored) - set(current))
    return report


def sync(connection: sqlite3.Connection, root: Path) -> SyncReport:
    """增量同步：只重新抽取變動檔案，之後整體重算邊（解析成本低，且能處理跨檔變化）。"""
    from .resolve import resolve_all  # 避免循環 import

    stored = stored_files(connection)
    candidates = pending_changes(connection, root)
    report = SyncReport(added=candidates.added, removed=candidates.removed)
    for relative in candidates.modified:
        digest = _sha1(root / relative)
        stat = (root / relative).stat()
        if digest == stored[relative][3]:  # 只有 mtime 變（例如 git checkout），內容沒變
            connection.execute("UPDATE files SET size=?, mtime_ns=? WHERE path=?", (stat.st_size, stat.st_mtime_ns, relative))
        else:
            report.modified.append(relative)
    for relative in report.removed + report.modified:
        _delete_file(connection, stored[relative][0])
    for relative in report.added + report.modified:
        _insert_file(connection, root, relative)
    if report.has_changes or _meta(connection, "schema_version") is None:
        resolve_all(connection)
    connection.execute("INSERT OR REPLACE INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
    connection.commit()
    return report


def rebuild(connection: sqlite3.Connection, root: Path) -> SyncReport:
    for table in ("files", "symbols", "refs", "imports", "edges", "meta"):
        connection.execute(f"DELETE FROM {table}")  # noqa: S608 — 表名是固定常數
    return sync(connection, root)


def _meta(connection: sqlite3.Connection, key: str) -> Optional[str]:
    row = connection.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row[0] if row else None


def schema_is_current(connection: sqlite3.Connection) -> bool:
    return _meta(connection, "schema_version") == str(SCHEMA_VERSION)


def _sha1(path: Path) -> str:
    return hashlib.sha1(path.read_bytes()).hexdigest()  # noqa: S324 — 變更偵測，非安全用途


def _delete_file(connection: sqlite3.Connection, file_id: int) -> None:
    for table in ("symbols", "refs", "imports"):
        connection.execute(f"DELETE FROM {table} WHERE file_id=?", (file_id,))  # noqa: S608
    connection.execute("DELETE FROM files WHERE id=?", (file_id,))


def _insert_file(connection: sqlite3.Connection, root: Path, relative: str) -> None:
    facts = extract_file(root, relative)
    stat = (root / relative).stat()
    cursor = connection.execute(
        "INSERT INTO files (path, language, size, mtime_ns, sha1) VALUES (?, ?, ?, ?, ?)",
        (relative, facts.language, stat.st_size, stat.st_mtime_ns, _sha1(root / relative)),
    )
    file_id = cursor.lastrowid
    line_count = (root / relative).read_bytes().count(b"\n") + 1
    file_symbol = connection.execute(
        "INSERT INTO symbols (file_id, name, kind, line, end_line, parent_id, is_exported, is_default) "
        "VALUES (?, ?, 'file', 1, ?, NULL, 0, 0)",
        (file_id, Path(relative).name, line_count),
    ).lastrowid
    ids: List[int] = []
    for symbol in facts.symbols:
        parent = ids[symbol.parent] if symbol.parent is not None and symbol.parent < len(ids) else None
        ids.append(connection.execute(
            "INSERT INTO symbols (file_id, name, kind, line, end_line, parent_id, is_exported, is_default) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (file_id, symbol.name, symbol.kind, symbol.line, symbol.end_line, parent,
             int(symbol.is_exported), int(symbol.is_default_export)),
        ).lastrowid)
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
