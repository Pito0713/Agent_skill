"""CLI 輸出：文字版精簡、可直接貼進回答；--json 給程式使用。"""

from __future__ import annotations

import json
import sqlite3
import sys
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional

from . import store
from .queries import RelationResult, SymbolRow, symbols_by_id

MAX_NODE_LINES = 200


def emit_json(payload: object) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2))


def _location(row: SymbolRow) -> str:
    return f"{row.path}:{row.line}"


def print_rows(rows: List[SymbolRow], as_json: bool) -> int:
    if as_json:
        emit_json([row.to_dict() for row in rows])
        return 0
    if not rows:
        print("No matches")
    for row in rows:
        print(f"{row.kind:<11} {row.display:<40} {_location(row)}")
    return 0


def print_definitions_missing(name: str, file_filter: Optional[str], unfiltered: List[SymbolRow]) -> int:
    if unfiltered:
        paths = ", ".join(sorted({row.path for row in unfiltered}))
        print(f'"{name}" is defined in {paths}, but none of them matches -f "{file_filter}".', file=sys.stderr)
    else:
        print(f'No definition named "{name}". Try `codemap query {name}` for partial matches.', file=sys.stderr)
    return 3


def _count_line(result: RelationResult) -> str:
    kinds = ", ".join(f"{kind} {count}" for kind, count in result.by_kind.items())
    shown = f"showing {len(result.relations)} of {result.total}" if result.truncated else f"{result.total}"
    return f"{shown}{'; ' + kinds if kinds else ''}"


def print_relations(direction: str, definitions: List[SymbolRow], result: RelationResult, as_json: bool) -> int:
    if as_json:
        emit_json({
            "definitions": [d.to_dict() for d in definitions], direction: [r.to_dict() for r in result.relations],
            "total": result.total, "truncated": result.truncated, "by_relation": result.by_kind,
        })
        return 0
    label = "Callers of" if direction == "callers" else "Callees of"
    print(f'{label} "{definitions[0].display}" ({_count_line(result)}):')
    for definition in definitions:
        print(f"  defined: {definition.kind} {_location(definition)}")
    for relation in result.relations:
        symbol = relation.symbol
        lines = ", ".join(str(n) for n in sorted(set(relation.lines))[:8])
        print(f"  {symbol.kind:<11} {symbol.display:<36} {_location(symbol)}  [{'/'.join(sorted(relation.kinds))} @ {lines}]")
    if result.truncated:
        print(f"  … {result.total - len(result.relations)} more (raise --limit to see all)")
    return 0


def print_node(root: Path, definitions: List[SymbolRow], result: RelationResult, as_json: bool) -> int:
    relations = result.relations
    blocks = []
    for definition in definitions:
        lines = (root / definition.path).read_text(encoding="utf-8", errors="replace").splitlines()
        end = min(definition.end_line, definition.line + MAX_NODE_LINES - 1, len(lines))
        blocks.append((definition, [(n, lines[n - 1]) for n in range(definition.line, end + 1)]))
    if as_json:
        emit_json({
            "definitions": [{**d.to_dict(), "source": [{"line": n, "text": t} for n, t in body]} for d, body in blocks],
            "callers": [r.to_dict() for r in relations], "callers_total": result.total,
        })
        return 0
    for definition, body in blocks:
        print(f"## {definition.kind} {definition.display}  ({_location(definition)}–{definition.end_line})")
        print("\n".join(f"{n}\t{text}" for n, text in body))
        if body and definition.end_line > body[-1][0]:
            print(f"… truncated at {MAX_NODE_LINES} lines")
    if relations:
        print(f"\nCallers ({_count_line(result)}):")
        for relation in relations:
            print(f"  {relation.symbol.kind:<11} {relation.symbol.display:<36} {_location(relation.symbol)}")
    return 0


def print_impact(db: sqlite3.Connection, definitions: List[SymbolRow], distance: Dict[int, int], as_json: bool) -> int:
    affected = symbols_by_id(db, [i for i, d in distance.items() if d > 0])
    by_file: Dict[str, List[SymbolRow]] = defaultdict(list)
    for row in sorted(affected.values(), key=lambda r: (distance[r.id], r.path, r.line)):
        by_file[row.path].append(row)
    if as_json:
        emit_json({
            "definitions": [d.to_dict() for d in definitions],
            "affected": [{**r.to_dict(), "distance": distance[r.id]} for r in affected.values()],
        })
        return 0
    print(f'Impact of changing "{definitions[0].display}" — {len(affected)} affected symbols in {len(by_file)} files:')
    for path, rows in by_file.items():
        print(f"\n{path}")
        for row in rows:
            print(f"  [{distance[row.id]}] {row.kind:<11} {row.display}:{row.line}")
    return 0


def print_status(db: sqlite3.Connection, root: Path, as_json: bool) -> int:
    pending = store.pending_changes(db, root)
    payload = {
        "root": str(root),
        "files": db.execute("SELECT COUNT(*) FROM files").fetchone()[0],
        "symbols_by_kind": dict(db.execute("SELECT kind, COUNT(*) FROM symbols GROUP BY kind ORDER BY 2 DESC")),
        "edges_by_kind": dict(db.execute("SELECT kind, COUNT(*) FROM edges GROUP BY kind ORDER BY 2 DESC")),
        "files_by_language": dict(db.execute("SELECT language, COUNT(*) FROM files GROUP BY language ORDER BY 2 DESC")),
        "schema_current": store.schema_is_current(db),
        "pending": {"added": pending.added, "modified": pending.modified, "removed": pending.removed},
    }
    if as_json:
        emit_json(payload)
        return 0
    print(f"Project: {root}\nFiles: {payload['files']}")
    for title in ("files_by_language", "symbols_by_kind", "edges_by_kind"):
        print(f"{title.replace('_', ' ').capitalize()}: " + ", ".join(f"{k} {v}" for k, v in payload[title].items()))
    if not payload["schema_current"]:
        print("⚠ Index was built by another codemap version: the next query rebuilds it (or run `codemap index`).")
    if pending.has_changes:
        print(f"Pending sync: +{len(pending.added)} ~{len(pending.modified)} -{len(pending.removed)} "
              "(any query syncs automatically)")
    return 0
