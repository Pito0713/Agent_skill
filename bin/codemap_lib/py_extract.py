"""Python 抽取：用標準庫 ast，宣告與呼叫都是精確的語法位置。"""

from __future__ import annotations

import ast
from typing import List, Optional

from .model import FileFacts, Import, Ref, Symbol


class _Visitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.facts = FileFacts("python")
        self.owner_stack: List[int] = []
        self.class_stack: List[int] = []
        self.seen_refs = set()

    @property
    def owner(self) -> Optional[int]:
        return self.owner_stack[-1] if self.owner_stack else None

    def add_symbol(self, node: ast.AST, name: str, kind: str, parent: Optional[int] = None) -> int:
        end_line = getattr(node, "end_lineno", None) or node.lineno
        exported = not name.startswith("_") and not self.owner_stack
        self.facts.symbols.append(Symbol(name, kind, node.lineno, end_line, parent, exported))
        return len(self.facts.symbols) - 1

    def add_ref(self, name: str, kind: str, line: int, qualifier: Optional[str] = None) -> None:
        if kind == "ref":
            key = (self.owner, name)
            if key in self.seen_refs:
                return
            self.seen_refs.add(key)
        self.facts.refs.append(Ref(name, kind, line, self.owner, qualifier))

    # ---- 宣告 ----
    def visit_FunctionDef(self, node) -> None:
        in_class = bool(self.class_stack) and self.owner == self.class_stack[-1]
        parent = self.class_stack[-1] if in_class else None
        index = self.add_symbol(node, node.name, "method" if in_class else "function", parent)
        for decorator in node.decorator_list:
            self.visit(decorator)
        self.owner_stack.append(index)
        for child in node.body:
            self.visit(child)
        self.visit(node.args)
        self.owner_stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        index = self.add_symbol(node, node.name, "class")
        for base in node.bases:
            name = _dotted_tail(base)
            if name:
                self.facts.refs.append(Ref(name, "extends", node.lineno, index))
        self.owner_stack.append(index)
        self.class_stack.append(index)
        for child in node.body:
            self.visit(child)
        self.class_stack.pop()
        self.owner_stack.pop()

    def visit_Assign(self, node: ast.Assign) -> None:
        if not self.owner_stack:
            for target in node.targets:
                if isinstance(target, ast.Name):
                    kind = "constant" if target.id.upper() == target.id else "variable"
                    index = self.add_symbol(node, target.id, kind)
                    self.owner_stack.append(index)
                    self.visit(node.value)
                    self.owner_stack.pop()
                    return
        self.generic_visit(node)

    # ---- import ----
    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            local = alias.asname or alias.name.split(".")[0]
            # `import a.b` 綁定的是 a；`import a.b as c` 綁定的是 a.b
            module = alias.name if alias.asname else alias.name.split(".")[0]
            self.facts.imports.append(Import(local, "*", module, node.lineno))

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        module = "." * node.level + (node.module or "")
        for alias in node.names:
            if alias.name == "*":
                self.facts.imports.append(Import(None, "*", module, node.lineno, is_reexport=True))
                continue
            self.facts.imports.append(Import(alias.asname or alias.name, alias.name, module, node.lineno))

    # ---- 引用 ----
    def visit_Call(self, node: ast.Call) -> None:
        func = node.func
        if isinstance(func, ast.Name):
            self.add_ref(func.id, "call", node.lineno)
        elif isinstance(func, ast.Attribute):
            receiver = func.value
            qualifier = receiver.id if isinstance(receiver, ast.Name) else "?"
            self.add_ref(func.attr, "call", node.lineno, qualifier)
            if not isinstance(receiver, ast.Name):
                self.visit(receiver)
        else:
            self.visit(func)
        for arg in node.args:
            self.visit(arg)
        for keyword in node.keywords:
            self.visit(keyword.value)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load):
            self.add_ref(node.id, "ref", node.lineno)


def _dotted_tail(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def extract_python(source: str, path: str) -> FileFacts:
    """語法錯誤時回傳空 facts（只留檔案節點），不中斷整個索引。"""
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        return FileFacts("python")
    visitor = _Visitor()
    visitor.visit(tree)
    return visitor.facts
