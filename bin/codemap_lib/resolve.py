"""引用解析：import → 檔案、名稱 → 符號，產生 edges。

只靠語法與 import 綁定，不做型別推論。`obj.method()` 的接收者型別不明時，
只有在全 repo 僅一個同名 method 且名稱不是常見內建方法時才連線。
"""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from typing import Dict, List, Optional, Set, Tuple

from .modules import ModuleResolver

EDGE_KIND = {"call": "calls", "new": "instantiates", "render": "renders", "ref": "references",
             "extends": "extends", "implements": "implements", "mount": "mounts"}
COMMON_METHODS = {
    "get", "set", "has", "add", "delete", "clear", "map", "filter", "reduce", "forEach", "find",
    "some", "every", "push", "pop", "shift", "join", "split", "slice", "splice", "includes",
    "indexOf", "then", "catch", "finally", "toString", "valueOf", "keys", "values", "entries",
    "run", "all", "prepare", "exec", "send", "json", "status", "use", "on", "emit", "close",
    "open", "write", "read", "update", "append", "extend", "items", "format", "replace", "strip",
    "sort", "reverse", "concat", "trim", "test", "match", "call", "apply", "bind", "next", "init",
    "start", "stop", "load", "save", "parse", "render", "log", "error", "warn", "info", "debug",
}


class _Graph:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.db = connection
        self.file_symbol: Dict[int, int] = {}
        self.top_level: Dict[int, Dict[str, int]] = defaultdict(dict)
        self.default_export: Dict[int, int] = {}
        self.class_methods: Dict[int, Dict[str, int]] = defaultdict(dict)
        self.class_by_file_name: Dict[Tuple[int, str], int] = {}
        self.methods_by_name: Dict[str, List[int]] = defaultdict(list)
        self.parent: Dict[int, Optional[int]] = {}
        self.kind: Dict[int, str] = {}
        self.bindings: Dict[int, Dict[str, Tuple[int, str]]] = defaultdict(dict)
        self.reexports: Dict[int, List[Tuple[int, Optional[str], Optional[str]]]] = defaultdict(list)
        self.load_symbols()

    def load_symbols(self) -> None:
        rows = self.db.execute("SELECT id, file_id, name, kind, parent_id, is_default FROM symbols ORDER BY id")
        for symbol_id, file_id, name, kind, parent_id, is_default in rows:
            self.parent[symbol_id], self.kind[symbol_id] = parent_id, kind
            if kind == "file":
                self.file_symbol[file_id] = symbol_id
            elif kind == "method":
                if parent_id is not None:
                    self.class_methods[parent_id].setdefault(name, symbol_id)
                self.methods_by_name[name].append(symbol_id)
            elif kind != "route" and parent_id is None:
                self.top_level[file_id].setdefault(name, symbol_id)
                if kind == "class":
                    self.class_by_file_name[(file_id, name)] = symbol_id
            if is_default and kind != "file":
                self.default_export.setdefault(file_id, symbol_id)

    # ---- 匯出查找 ----
    def export_of(self, file_id: int, name: str, depth: int = 0) -> Optional[int]:
        if name == "default":
            return self.default_export.get(file_id)
        if name == "*":
            return self.file_symbol.get(file_id)
        if name in self.top_level[file_id]:
            return self.top_level[file_id][name]
        if depth > 5:
            return None
        for target, imported, local in self.reexports[file_id]:
            if imported == "*" and local is None:
                found = self.export_of(target, name, depth + 1)
            elif local == name:
                found = self.export_of(target, imported or "*", depth + 1)
            else:
                continue
            if found is not None:
                return found
        return None

    def binding_target(self, file_id: int, local: str) -> Optional[int]:
        binding = self.bindings[file_id].get(local)
        if binding is None:
            return None
        target_file, imported = binding
        found = self.export_of(target_file, imported)
        return found if found is not None else self.file_symbol.get(target_file)

    # ---- 單一引用 ----
    def resolve_ref(self, file_id: int, owner: int, name: str, qualifier: Optional[str]) -> Optional[int]:
        if qualifier is None:
            local = self.top_level[file_id].get(name)
            return local if local is not None else self.binding_target(file_id, name)
        if qualifier in ("this", "self", "cls"):
            cls = self.enclosing_class(owner)
            return self.class_methods[cls].get(name) if cls is not None else None
        binding = self.bindings[file_id].get(qualifier)
        if binding is not None:
            target_file, imported = binding
            if imported == "*":  # namespace import：`ns.fn()`
                return self.export_of(target_file, name)
            cls = self.export_of(target_file, imported)
            if cls is not None and self.kind.get(cls) == "class":
                return self.class_methods[cls].get(name)
            return None
        cls = self.class_by_file_name.get((file_id, qualifier))
        if cls is not None:  # 靜態方法 `Foo.bar()`
            return self.class_methods[cls].get(name)
        candidates = self.methods_by_name.get(name, [])
        if len(candidates) == 1 and name not in COMMON_METHODS:
            return candidates[0]
        return None

    def enclosing_class(self, symbol_id: int) -> Optional[int]:
        current: Optional[int] = symbol_id
        while current is not None:
            if self.kind.get(current) == "class":
                return current
            current = self.parent.get(current)
        return None


def resolve_all(connection: sqlite3.Connection) -> None:
    connection.execute("DELETE FROM edges")
    connection.execute("DELETE FROM route_aliases")
    connection.execute("UPDATE symbols SET label = NULL")
    graph = _Graph(connection)
    _resolve_imports(connection, graph)
    edges: Set[Tuple[int, int, str, int, int]] = set()
    _import_edges(connection, graph, edges)
    mounts: List[Tuple[int, str]] = []
    rows = connection.execute("SELECT file_id, owner_id, name, kind, qualifier, extra, line FROM refs")
    for file_id, owner, name, kind, qualifier, extra, line in rows:
        target = graph.resolve_ref(file_id, owner, name, qualifier)
        if target is None or target == owner:
            continue
        edges.add((owner, target, EDGE_KIND[kind], file_id, line))
        if kind == "mount" and extra:
            mounts.append((target, extra))
    connection.executemany("INSERT INTO edges VALUES (?, ?, ?, ?, ?)", sorted(edges))
    _label_mounted_routes(connection, mounts)


def _resolve_imports(connection: sqlite3.Connection, graph: _Graph) -> None:
    files = dict(connection.execute("SELECT id, path FROM files"))
    resolver = ModuleResolver(list(files.values()))
    path_to_id = {path: file_id for file_id, path in files.items()}
    rows = connection.execute("SELECT id, file_id, local_name, imported_name, module, is_reexport FROM imports").fetchall()
    for import_id, file_id, local, imported, module, is_reexport in rows:
        target_path = resolver.resolve(files[file_id], module, imported)
        target = path_to_id.get(target_path) if target_path else None
        connection.execute("UPDATE imports SET resolved_file_id=? WHERE id=?", (target, import_id))
        if target is None:
            continue
        if target_path != resolver.resolve(files[file_id], module, None):
            imported = "*"  # `from pkg import submodule`：綁定的是子模組本身
        if is_reexport:
            graph.reexports[file_id].append((target, imported, local))
        if local:
            graph.bindings[file_id][local] = (target, imported or "*")


def _import_edges(connection: sqlite3.Connection, graph: _Graph, edges: Set) -> None:
    rows = connection.execute("SELECT file_id, local_name, resolved_file_id, line FROM imports WHERE resolved_file_id IS NOT NULL")
    for file_id, local, target_file, line in rows:
        source = graph.file_symbol.get(file_id)
        target = graph.binding_target(file_id, local) if local else graph.file_symbol.get(target_file)
        if source is not None and target is not None and source != target:
            edges.add((source, target, "imports", file_id, line))


def _label_mounted_routes(connection: sqlite3.Connection, mounts: List[Tuple[int, str]]) -> None:
    """`app.use('/api/x', router)`：把這個 router 的 route 標成完整路徑（認不出 router 時用整個檔案）。"""
    for target, prefix in mounts:
        row = connection.execute("SELECT file_id FROM symbols WHERE id=?", (target,)).fetchone()
        if row is None:
            continue
        routes = connection.execute("SELECT id, name FROM symbols WHERE kind='route' AND parent_id=?", (target,)).fetchall()
        if not routes:  # 掛的是檔案或 default export 的包裝：沿用整個檔案的 route
            routes = connection.execute("SELECT id, name FROM symbols WHERE file_id=? AND kind='route'", (row[0],)).fetchall()
        for route_id, name in routes:
            method, _, path = name.partition(" ")
            full = prefix.rstrip("/") + ("" if path == "/" else path)
            label = f"{method} {full or '/'}"
            # 同一個 router 可掛在多個前綴：label 留第一個，全部前綴都記進 route_aliases 供查詢
            connection.execute("UPDATE symbols SET label=? WHERE id=? AND label IS NULL", (label, route_id))
            connection.execute("INSERT INTO route_aliases VALUES (?, ?)", (route_id, label))
