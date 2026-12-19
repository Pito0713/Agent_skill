"""檔案層級依賴：受影響測試（含已刪除檔案）與循環 import。"""

from __future__ import annotations

import fnmatch
import posixpath
import sqlite3
from collections import defaultdict, deque
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Set

from .modules import ModuleResolver
from .store import SOURCE_EXTENSIONS

TEST_FILE_PATTERNS = ("*.test.*", "*.spec.*", "test_*.py", "*_test.py", "*_test.go")
TEST_DIRECTORIES = {"tests", "test", "__tests__"}


def file_dependents(db: sqlite3.Connection, include_type_only: bool = True) -> Dict[int, Set[int]]:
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


@dataclass
class AffectedResult:
    tests: List[str]
    deleted: List[str]  # 已不在磁碟上的原始碼，以「原本解析到它的 import」找依賴
    unanalyzed: List[str]  # 無法判斷影響：不在索引的檔案、刪掉的非原始碼、git 沒有記錄的路徑


@dataclass
class ChangeSet:
    """affected 的輸入：路徑都相對於專案根目錄。"""

    paths: List[str]
    exists: Callable[[str], bool]
    known_to_git: Optional[Set[str]]  # None：不是 git repo，無法確認已刪路徑是否真的存在過


def affected_tests(db: sqlite3.Connection, changes: ChangeSet, depth: int, filter_glob: Optional[str]) -> AffectedResult:
    paths = dict(db.execute("SELECT id, path FROM files"))
    ids_by_path = {path: file_id for file_id, path in paths.items()}
    deleted: Set[str] = set()
    unanalyzed: Set[str] = set()
    for path in changes.paths:
        if path in ids_by_path:
            continue
        if changes.exists(path) or not path.endswith(SOURCE_EXTENSIONS):
            unanalyzed.add(path)  # 存在但沒索引、或刪掉的是設定檔之類：沒有 import 可追
        elif changes.known_to_git is not None and path not in changes.known_to_git:
            unanalyzed.add(path)  # git 從沒記錄過：多半是打錯路徑，不能當成「刪了且沒人用」
        else:
            deleted.add(path)
    seen = {ids_by_path[p]: 0 for p in changes.paths if p in ids_by_path}
    if depth >= 1:
        for importer in _importers_of_deleted(db, paths, deleted):
            seen.setdefault(importer, 1)
    dependents = file_dependents(db)
    queue = deque(seen)
    while queue:
        current = queue.popleft()
        if seen[current] >= depth:
            continue
        for source in dependents.get(current, ()):
            if source not in seen:
                seen[source] = seen[current] + 1
                queue.append(source)
    tests = sorted(paths[f] for f in seen if is_test_file(paths[f], filter_glob))
    return AffectedResult(tests, sorted(deleted), sorted(unanalyzed))


def _importers_of_deleted(db: sqlite3.Connection, paths: Dict[int, str], deleted: Set[str]) -> Set[int]:
    """把已刪檔案放回路徑集合重新解析所有 import：解析到已刪檔案的，就是刪除前依賴它的檔案。

    只看「現在解析不到」的 import 不夠：刪掉 pkg/sub.py 後，`from pkg import sub` 會改解析到
    pkg/__init__.py，`import './x'` 也可能改解析到 x/index.ts。importer 也一起改掉那行 import 時，
    代表已不依賴它，不列入是正確的。
    """
    if not deleted:
        return set()
    resolver = ModuleResolver(set(paths.values()) | deleted)
    importers: Set[int] = set()
    for file_id, module, imported in db.execute("SELECT file_id, module, imported_name FROM imports"):
        if resolver.resolve(paths[file_id], module, imported) in deleted:
            importers.add(file_id)
    return importers


def import_cycles(db: sqlite3.Connection) -> List[List[str]]:
    """Tarjan SCC（迭代版）；`import type` 不算，執行期不會形成循環。"""
    paths = dict(db.execute("SELECT id, path FROM files"))
    graph: Dict[int, Set[int]] = defaultdict(set)
    for target, sources in file_dependents(db, include_type_only=False).items():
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
