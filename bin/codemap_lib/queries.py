"""圖譜查詢：定義、callers / callees、impact、affected tests、循環 import。"""

from __future__ import annotations

import fnmatch
import posixpath
import sqlite3
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set

SYMBOL_COLUMNS = "s.id, s.name, COALESCE(s.label, s.name), s.kind, f.path, s.line, s.end_line"
TEST_FILE_PATTERNS = ("*.test.*", "*.spec.*", "test_*.py", "*_test.py", "*_test.go")
TEST_DIRECTORIES = {"tests", "test", "__tests__"}


@dataclass
class SymbolRow:
    id: int
    name: str
    display: str
    kind: str
    path: str
    line: int
    end_line: int

    def to_dict(self) -> Dict:
        return {"name": self.display, "kind": self.kind, "path": self.path, "line": self.line, "end_line": self.end_line}


@dataclass
class Relation:
    symbol: SymbolRow
    kinds: Set[str] = field(default_factory=set)
    lines: List[int] = field(default_factory=list)  # 引用發生的行（在 relation 那一側的檔案）

    def to_dict(self) -> Dict:
        return {**self.symbol.to_dict(), "relations": sorted(self.kinds), "at_lines": sorted(set(self.lines))}


def _rows(db: sqlite3.Connection, where: str, params: Iterable) -> List[SymbolRow]:
    sql = f"SELECT {SYMBOL_COLUMNS} FROM symbols s JOIN files f ON f.id = s.file_id WHERE {where}"  # noqa: S608
    return [SymbolRow(*row) for row in db.execute(sql, tuple(params))]


def find_definitions(db: sqlite3.Connection, name: str, file_filter: Optional[str] = None) -> List[SymbolRow]:
    """名稱或 route 完整路徑完全相符；含 `/` 或副檔名時也比對檔案路徑結尾。"""
    rows = _rows(db, "(s.name = ? OR s.label = ?) AND s.kind != 'file'", (name, name))
    if not rows and ("/" in name or "." in name):
        rows = _rows(db, "s.kind = 'file' AND (f.path = ? OR f.path LIKE ?)", (name, "%/" + name))
    if file_filter:
        narrowed = [row for row in rows if file_filter in row.path]
        rows = narrowed or rows
    return sorted(rows, key=lambda row: (row.path, row.line))


def search(db: sqlite3.Connection, text: str, kind: Optional[str], limit: int) -> List[SymbolRow]:
    pattern = f"%{text}%"
    where = "(s.name LIKE ? OR s.label LIKE ?)" + (" AND s.kind = ?" if kind else "")
    params = [pattern, pattern] + ([kind] if kind else [])
    rows = _rows(db, where, params)
    lowered = text.lower()
    rows.sort(key=lambda r: (r.name.lower() != lowered, not r.name.lower().startswith(lowered), len(r.name), r.path))
    return rows[:limit]


def _relations(db: sqlite3.Connection, ids: List[int], direction: str, limit: int) -> List[Relation]:
    if not ids:
        return []
    near, far = ("dst_id", "src_id") if direction == "callers" else ("src_id", "dst_id")
    marks = ",".join("?" * len(ids))
    sql = f"SELECT {far}, kind, line FROM edges WHERE {near} IN ({marks})"  # noqa: S608
    grouped: Dict[int, Relation] = {}
    rows = db.execute(sql, ids).fetchall()
    symbols = symbols_by_id(db, {row[0] for row in rows})
    for other, kind, line in rows:
        if other not in symbols:
            continue
        relation = grouped.setdefault(other, Relation(symbols[other]))
        relation.kinds.add(kind)
        relation.lines.append(line)
    ordered = sorted(grouped.values(), key=lambda r: (r.symbol.path, r.symbol.line))
    return ordered[:limit]


def callers(db: sqlite3.Connection, ids: List[int], limit: int = 50) -> List[Relation]:
    return _relations(db, ids, "callers", limit)


def callees(db: sqlite3.Connection, ids: List[int], limit: int = 50) -> List[Relation]:
    return _relations(db, ids, "callees", limit)


def impact(db: sqlite3.Connection, ids: List[int], depth: int) -> Dict[int, int]:
    """反向 BFS：回傳受影響 symbol id → 距離。檔案節點列入但不再往外展開。"""
    distance: Dict[int, int] = {symbol_id: 0 for symbol_id in ids}
    queue = deque(ids)
    kinds = dict(db.execute("SELECT id, kind FROM symbols"))
    while queue:
        current = queue.popleft()
        if distance[current] >= depth or (kinds.get(current) == "file" and distance[current] > 0):
            continue
        for (source,) in db.execute("SELECT DISTINCT src_id FROM edges WHERE dst_id = ?", (current,)):
            if source not in distance:
                distance[source] = distance[current] + 1
                queue.append(source)
    return distance


def symbols_by_id(db: sqlite3.Connection, ids: Iterable[int]) -> Dict[int, SymbolRow]:
    ids = list(ids)
    if not ids:
        return {}
    return {row.id: row for row in _rows(db, f"s.id IN ({','.join('?' * len(ids))})", ids)}


def _file_dependents(db: sqlite3.Connection, include_type_only: bool = True) -> Dict[int, Set[int]]:
    """被 import 的檔案 → import 它的檔案。"""
    sql = "SELECT resolved_file_id, file_id FROM imports WHERE resolved_file_id IS NOT NULL"
    if not include_type_only:
        sql += " AND is_type_only = 0"
    dependents: Dict[int, Set[int]] = defaultdict(set)
    for target, source in db.execute(sql):
        if target != source:
            dependents[target].add(source)
    return dependents


def is_test_file(path: str, filter_glob: Optional[str]) -> bool:
    if filter_glob:
        return fnmatch.fnmatch(path, filter_glob) or fnmatch.fnmatch(posixpath.basename(path), filter_glob)
    name = posixpath.basename(path)
    if any(fnmatch.fnmatch(name, pattern) for pattern in TEST_FILE_PATTERNS):
        return True
    return bool(TEST_DIRECTORIES.intersection(path.split("/")[:-1]))


def affected_tests(db: sqlite3.Connection, changed: List[str], depth: int, filter_glob: Optional[str]) -> List[str]:
    paths = dict(db.execute("SELECT id, path FROM files"))
    ids_by_path = {path: file_id for file_id, path in paths.items()}
    start = [ids_by_path[p] for p in changed if p in ids_by_path]
    dependents = _file_dependents(db)
    seen = {file_id: 0 for file_id in start}
    queue = deque(start)
    while queue:
        current = queue.popleft()
        if seen[current] >= depth:
            continue
        for source in dependents.get(current, ()):
            if source not in seen:
                seen[source] = seen[current] + 1
                queue.append(source)
    return sorted(paths[f] for f in seen if is_test_file(paths[f], filter_glob))


def import_cycles(db: sqlite3.Connection) -> List[List[str]]:
    """Tarjan SCC（迭代版）；`import type` 不算，執行期不會形成循環。"""
    paths = dict(db.execute("SELECT id, path FROM files"))
    graph: Dict[int, Set[int]] = defaultdict(set)
    for target, sources in _file_dependents(db, include_type_only=False).items():
        for source in sources:
            graph[source].add(target)
    index_of: Dict[int, int] = {}
    low: Dict[int, int] = {}
    on_stack: Set[int] = set()
    stack: List[int] = []
    cycles: List[List[str]] = []
    counter = 0
    for root in sorted(graph):
        if root in index_of:
            continue
        work = [(root, iter(sorted(graph[root])))]
        index_of[root] = low[root] = counter
        counter += 1
        stack.append(root)
        on_stack.add(root)
        while work:
            node, children = work[-1]
            child = next(children, None)
            if child is not None:
                if child not in index_of:
                    index_of[child] = low[child] = counter
                    counter += 1
                    stack.append(child)
                    on_stack.add(child)
                    work.append((child, iter(sorted(graph.get(child, ())))))
                elif child in on_stack:
                    low[node] = min(low[node], index_of[child])
                continue
            work.pop()
            if work:
                low[work[-1][0]] = min(low[work[-1][0]], low[node])
            if low[node] == index_of[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.discard(member)
                    component.append(paths[member])
                    if member == node:
                        break
                if len(component) > 1:
                    cycles.append(sorted(component))
    return sorted(cycles)
