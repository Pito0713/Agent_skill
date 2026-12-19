"""Python 抽取：用標準庫 ast，宣告與呼叫都是精確的語法位置。"""

from __future__ import annotations

import ast
from typing import Dict, List, Optional, Tuple

from .model import FileFacts, Import, Ref, Symbol
from .py_scope import dotted_tail, function_locals, parameter_names, receiver_name, walrus_targets


TYPING_MODULES = ("typing", "typing_extensions")


class _Visitor(ast.NodeVisitor):
    def __init__(self) -> None:
        self.facts = FileFacts("python")
        self.owner_stack: List[int] = []
        self.class_stack: List[int] = []
        self.local_stack: List[Tuple[set, set]] = []  # 每層作用域的 (區域名稱, global 宣告)
        self.receivers: Dict[int, str] = {}  # 類別方法那層作用域 → 接收者參數名（self / cls），staticmethod 沒有
        self.class_frames: set = set()  # 類別本體裡的 except 作用域：類別層名稱對方法、comprehension 不可見
        self.except_frames: set = set()
        self.typing_names = {"Literal": "Literal", "Annotated": "Annotated"}  # 含 `Annotated as A` 這類別名
        self.typing_modules = set(TYPING_MODULES)  # 含 `import typing as ty`
        self.seen_refs = set()

    @property
    def owner(self) -> Optional[int]:
        return self.owner_stack[-1] if self.owner_stack else None

    def add_symbol(self, node: ast.AST, name: str, kind: str, parent: Optional[int] = None) -> int:
        end_line = getattr(node, "end_lineno", None) or node.lineno
        exported = not name.startswith("_") and not self.owner_stack
        self.facts.symbols.append(Symbol(name, kind, node.lineno, end_line, parent, exported))
        return len(self.facts.symbols) - 1

    def is_local(self, name: str) -> bool:
        return self.binding_frame(name) is not None

    def binding_frame(self, name: str) -> Optional[int]:
        """由內往外找綁定 name 的作用域；內層宣告 global 的名稱是模組層的，外層同名區域變數不遮蔽它。"""
        innermost = len(self.local_stack) - 1
        for depth in range(innermost, -1, -1):
            if depth in self.class_frames and any(d not in self.except_frames for d in range(depth + 1, innermost + 1)):
                continue  # 類別層的名稱：方法、lambda、comprehension 看不到；同在類別層的巢狀 except 看得到
            names, global_names = self.local_stack[depth]
            if name in global_names:
                return None
            if name in names:
                return depth
        return None

    def add_ref(self, name: str, kind: str, line: int, qualifier: Optional[str] = None) -> None:
        if qualifier is None and self.is_local(name):
            return  # 被參數或區域變數遮蔽
        frame = self.binding_frame(qualifier) if qualifier not in (None, "?") else None
        if qualifier in ("self", "cls") and frame is None:
            qualifier = "?"  # 不是方法參數的 self / cls（例如模組層變數）不代表目前類別
        elif frame is not None and self.receivers.get(frame) != qualifier:
            qualifier = "?"  # `def f(mod): mod.run()`：接收者是參數；`lambda self: self.run()` 的 self 也不是類別
        if kind == "ref":
            key = (self.owner, name, qualifier)  # `models.Order` 與 `alt.Order` 是不同的引用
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
        # 型別標註與預設值在外層作用域求值（不受自己的參數遮蔽），但引用歸這個函式：
        # 只出現在簽名的型別，改了它也影響這個函式
        self.visit(node.args)
        if node.returns is not None:
            self.visit_annotation(node.returns)
        self.local_stack.append(function_locals(node))
        depth = len(self.local_stack) - 1
        receiver = receiver_name(node) if in_class else None
        if receiver:
            self.receivers[depth] = receiver
        for child in node.body:
            self.visit(child)
        self.receivers.pop(depth, None)
        self.local_stack.pop()
        self.owner_stack.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_arg(self, node: ast.arg) -> None:
        if node.annotation is not None:
            self.visit_annotation(node.annotation)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.visit_annotation(node.annotation)
        for child in (node.target, node.value):
            if child is not None:
                self.visit(child)

    def visit_annotation(self, node: ast.AST) -> None:
        """型別標註：`models.Order` 要連到 Order（不只 models 檔案）；字串標註 `"Order"` 也要解析。"""
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            try:  # 不先 strip：開頭的換行也要算進行號
                parsed = ast.parse("(" + node.value + "\n)", mode="eval").body
            except (SyntaxError, ValueError):  # ValueError：字串裡有 NUL 之類，不是可解析的型別
                return
            # 原始碼裡只佔一行的字串（`"A[\\n B]"` 的換行是跳脫字元）一律在同一行；三引號跨行字串才依偏移算
            spans_lines = (getattr(node, "end_lineno", None) or node.lineno) > node.lineno
            for child in ast.walk(parsed):
                if hasattr(child, "lineno"):
                    child.lineno = node.lineno + child.lineno - 1 if spans_lines else node.lineno
            self.visit_annotation(parsed)
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            self.add_ref(node.attr, "ref", node.lineno, node.value.id)
        elif isinstance(node, ast.Subscript) and self.typing_form(node.value) in ("Literal", "Annotated"):
            # Literal["x"] 的字串是值；Annotated[T, meta] 的 T 是型別，meta 是一般運算式（Depends(helper) 會執行）
            self.visit_annotation(node.value)
            if self.typing_form(node.value) == "Annotated":
                elements = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
                for element in elements[:1]:
                    self.visit_annotation(element)
                for element in elements[1:]:
                    self.visit(element)
        elif isinstance(node, (ast.Subscript, ast.BinOp, ast.Tuple, ast.List)):
            for child in ast.iter_child_nodes(node):
                self.visit_annotation(child)
        else:
            self.visit(node)

    def typing_form(self, node: ast.AST) -> Optional[str]:
        """`Literal` / 別名 `L` 看 import；`typing.Literal` 只認 typing 模組，`models.L` 不算。"""
        if isinstance(node, ast.Name):
            return self.typing_names.get(node.id)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id in self.typing_modules:
            return node.attr
        return None

    def visit_ExceptHandler(self, node: ast.ExceptHandler) -> None:
        """`except E as err`：err 只在這個 handler 裡有效（Python 離開時會刪掉），各層都一樣。"""
        if node.type is not None:
            self.visit(node.type)
        self.local_stack.append(({node.name} if node.name else set(), set()))
        depth = len(self.local_stack) - 1
        self.except_frames.add(depth)
        if self.class_stack and self.owner == self.class_stack[-1]:
            self.class_frames.add(depth)
        for child in node.body:
            self.visit(child)
        self.class_frames.discard(depth)
        self.except_frames.discard(depth)
        self.local_stack.pop()

    def visit_Lambda(self, node: ast.Lambda) -> None:
        self.visit(node.args)
        self.local_stack.append((parameter_names(node.args) | {n.target.id for n in walrus_targets(node.body)}, set()))
        self.visit(node.body)
        self.local_stack.pop()

    def visit_comprehension_scope(self, node) -> None:
        """comprehension 有自己的作用域；第一個 iter 在外層求值。"""
        generators = node.generators
        self.visit(generators[0].iter)
        names = {n.id for g in generators for n in ast.walk(g.target) if isinstance(n, ast.Name)}
        self.local_stack.append((names, set()))
        for index, generator in enumerate(generators):
            if index:
                self.visit(generator.iter)
            for condition in generator.ifs:
                self.visit(condition)
        for child in ("elt", "key", "value"):
            if hasattr(node, child):
                self.visit(getattr(node, child))
        self.local_stack.pop()

    visit_ListComp = visit_SetComp = visit_GeneratorExp = visit_DictComp = visit_comprehension_scope

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        index = self.add_symbol(node, node.name, "class")
        for base in node.bases:
            name = dotted_tail(base)
            if name:
                self.facts.refs.append(Ref(name, "extends", node.lineno, index))
        self.owner_stack.append(index)
        self.class_stack.append(index)
        self.local_stack.append((set(), set()))  # 類別本體自成一層：外層類別的 except 名稱對它不可見
        for child in node.body:
            self.visit(child)
        self.local_stack.pop()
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
            if alias.name in TYPING_MODULES and alias.asname:
                self.typing_modules.add(alias.asname)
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
            if module in TYPING_MODULES and alias.name in ("Literal", "Annotated"):
                self.typing_names[alias.asname or alias.name] = alias.name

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


def extract_python(source: str, path: str) -> FileFacts:
    """語法錯誤時回傳空 facts（只留檔案節點），不中斷整個索引。"""
    try:
        tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        return FileFacts("python")
    visitor = _Visitor()
    visitor.visit(tree)
    return visitor.facts
