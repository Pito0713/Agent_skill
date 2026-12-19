"""圖譜查詢：定義、callers / callees、impact、affected tests、循環 import。"""

from __future__ import annotations

import sqlite3
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Set, Tuple


SYMBOL_COLUMNS = "s.id, s.name, COALESCE(s.label, s.name), s.kind, f.path, s.line, s.end_line"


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
    """名稱、route 完整路徑（含多重 mount 別名）完全相符；含 `/` 或副檔名時也比對檔案路徑。

    有 file_filter 卻沒有任何定義符合時回傳空串列，不放寬成全部定義。
    """
    rows = _rows(
        db, "(s.name = ? OR s.label = ? OR s.id IN (SELECT symbol_id FROM route_aliases WHERE label = ?)) "
            "AND s.kind != 'file'", (name, name, name),
    )
    rows = [row if name in (row.name, row.display) else _with_display(row, name) for row in rows]
    if not rows and ("/" in name or "." in name):
        # 完整路徑優先；沒有才用結尾比對（`_`、`%` 跳脫，不當成 LIKE 萬用字元）
        rows = _rows(db, "s.kind = 'file' AND f.path = ?", (name[2:] if name.startswith("./") else name,)) or _rows(
            db, "s.kind = 'file' AND f.path LIKE ? ESCAPE '\\'", ("%/" + _escape_like(name),))
    if file_filter:
        rows = [row for row in rows if file_filter in row.path]
    return sorted(rows, key=lambda row: (row.path, row.line))


def _with_display(row: SymbolRow, display: str) -> SymbolRow:
    """透過 route 別名查到時，顯示查詢用的那個完整路徑。"""
    return SymbolRow(row.id, row.name, display, row.kind, row.path, row.line, row.end_line)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(db: sqlite3.Connection, text: str, kind: Optional[str], limit: int) -> List[SymbolRow]:
    pattern = f"%{_escape_like(text)}%"  # 子字串比對：`_`、`%` 是字面字元，不是萬用字元
    where = "(s.name LIKE ? ESCAPE '\\' OR s.label LIKE ? ESCAPE '\\')" + (" AND s.kind = ?" if kind else "")
    params = [pattern, pattern] + ([kind] if kind else [])
    rows = {(row.id, row.display): row for row in _rows(db, where, params)}
    aliases = db.execute("SELECT symbol_id, label FROM route_aliases WHERE label LIKE ? ESCAPE '\\'", (pattern,)).fetchall()
    base = symbols_by_id(db, {symbol_id for symbol_id, _ in aliases})
    for symbol_id, label in aliases:
        row = base.get(symbol_id)
        if row is not None and (not kind or row.kind == kind):
            rows.setdefault((symbol_id, label), SymbolRow(row.id, row.name, label, row.kind, row.path, row.line, row.end_line))
    lowered = text.lower()
    ordered = sorted(rows.values(), key=lambda r: (r.name.lower() != lowered, not r.name.lower().startswith(lowered),
                                                   len(r.name), r.path, r.display))
    return ordered[:limit]


@dataclass
class Targets:
    """查詢起點。檔案會展開成「檔案節點 + 檔內所有符號」，結果排除同檔的內部關係。"""

    ids: List[int]
    excluded_files: Set[str]


def expand_targets(db: sqlite3.Connection, definitions: List[SymbolRow]) -> Targets:
    ids = [row.id for row in definitions]
    files = {row.path for row in definitions if row.kind == "file"}
    for path in files:
        ids += [symbol_id for (symbol_id,) in db.execute(
            "SELECT s.id FROM symbols s JOIN files f ON f.id = s.file_id WHERE f.path = ? AND s.kind != 'file'", (path,))]
    return Targets(ids, files)


@dataclass
class RelationResult:
    relations: List[Relation]
    total: int
    by_kind: Dict[str, int]

    @property
    def truncated(self) -> bool:
        return len(self.relations) < self.total


def _relations(db: sqlite3.Connection, targets: Targets, direction: str, limit: int) -> RelationResult:
    if not targets.ids:
        return RelationResult([], 0, {})
    near, far = ("dst_id", "src_id") if direction == "callers" else ("src_id", "dst_id")
    marks = ",".join("?" * len(targets.ids))
    sql = f"SELECT {near}, {far}, kind, line FROM edges WHERE {near} IN ({marks})"  # noqa: S608
    grouped: Dict[int, Relation] = {}
    rows = [row[1:] for row in db.execute(sql, targets.ids) if row[0] != row[1]]  # 自我遞迴不算
    if direction == "callers":
        rows += file_importer_hits(db, targets.excluded_files)
    symbols = symbols_by_id(db, {row[0] for row in rows})
    for other, kind, line in rows:
        symbol = symbols.get(other)
        # 同名的其他定義（b.run 呼叫 a.run）要列出；只有查檔案時排除檔內的內部關係
        if symbol is None or symbol.path in targets.excluded_files:
            continue
        relation = grouped.setdefault(other, Relation(symbol))
        relation.kinds.add(kind)
        relation.lines.append(line)
    ordered = sorted(grouped.values(), key=lambda r: (r.symbol.path, r.symbol.line))
    by_kind: Dict[str, int] = defaultdict(int)
    for relation in ordered:
        for kind in relation.kinds:
            by_kind[kind] += 1
    return RelationResult(ordered[:limit], len(ordered), dict(sorted(by_kind.items())))


def callers(db: sqlite3.Connection, targets: Targets, limit: int = 50) -> RelationResult:
    return _relations(db, targets, "callers", limit)


def callees(db: sqlite3.Connection, targets: Targets, limit: int = 50) -> RelationResult:
    return _relations(db, targets, "callees", limit)


def impact(db: sqlite3.Connection, targets: Targets, depth: int) -> Dict[int, int]:
    """反向 BFS：回傳受影響 symbol id → 距離（不含起點與被查詢的檔案本身）。

    檔案節點列入結果但不再往外展開：「檔案 import 了 X」不代表 import 這個檔案的人受影響。
    """
    seeds = set(targets.ids)
    distance: Dict[int, int] = {symbol_id: 0 for symbol_id in seeds}
    if depth >= 1:  # 查檔案：import 它的檔案及用到那些名稱的符號在第 1 層（含只經過 barrel 轉匯出的）
        for source, _, _ in file_importer_hits(db, targets.excluded_files):
            distance.setdefault(source, 1)
    queue = deque(distance)
    kinds = dict(db.execute("SELECT id, kind FROM symbols"))
    while queue:
        current = queue.popleft()
        if distance[current] >= depth or (kinds.get(current) == "file" and current not in seeds):
            continue
        for (source,) in db.execute("SELECT DISTINCT src_id FROM edges WHERE dst_id = ?", (current,)):
            if source not in distance:
                distance[source] = distance[current] + 1
                queue.append(source)
    rows = symbols_by_id(db, distance)
    return {i: d for i, d in distance.items() if i not in seeds and rows[i].path not in targets.excluded_files}


def symbols_by_id(db: sqlite3.Connection, ids: Iterable[int]) -> Dict[int, SymbolRow]:
    ids = list(ids)
    if not ids:
        return {}
    return {row.id: row for row in _rows(db, f"s.id IN ({','.join('?' * len(ids))})", ids)}


REF_EDGE_KIND = {"call": "calls", "new": "instantiates", "render": "renders", "ref": "references"}


def file_importer_hits(db: sqlite3.Connection, paths: Set[str]) -> List[Tuple[int, str, int]]:
    """import 這些檔案的地方：(符號 id, 關係, 行)。

    edges 會把 import 直接連到最終定義（跳過 barrel 的 `export { x } from`），所以查「檔案」時
    要另外從 imports.resolved_file_id 找依賴者：importer 的檔案節點，加上它內部用到這些 import 名稱的符號。
    """
    if not paths:
        return []
    marks = ",".join("?" * len(paths))
    rows = db.execute(
        f"SELECT i.file_id, i.local_name, i.line, fs.id FROM imports i JOIN files t ON t.id = i.resolved_file_id "  # noqa: S608
        f"JOIN symbols fs ON fs.file_id = i.file_id AND fs.kind = 'file' "
        f"JOIN files src ON src.id = i.file_id WHERE t.path IN ({marks}) AND src.path NOT IN ({marks})",
        (*paths, *paths),
    ).fetchall()
    hits: List[Tuple[int, str, int]] = []
    for file_id, local, line, file_symbol in rows:
        hits.append((file_symbol, "imports", line))
        if not local:
            continue
        uses = db.execute(
            "SELECT owner_id, kind, line FROM refs WHERE file_id = ? AND "
            "((name = ? AND qualifier IS NULL) OR qualifier = ?)", (file_id, local, local))
        hits += [(owner, REF_EDGE_KIND.get(kind, "references"), use_line) for owner, kind, use_line in uses]
    return hits
