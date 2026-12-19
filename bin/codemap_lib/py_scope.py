"""Python 作用域分析：函式的區域名稱、walrus 綁定的位置、方法的接收者。"""

from __future__ import annotations

import ast
from typing import Optional, Tuple

NESTED_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef,
                 ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


def parameter_names(args: ast.arguments) -> set:
    names = {a.arg for a in args.posonlyargs + args.args + args.kwonlyargs}
    return names | {a.arg for a in (args.vararg, args.kwarg) if a is not None}


def function_locals(node) -> Tuple[set, set]:
    """參數 + 函式內被賦值的名稱（Python 規則：函式內任何位置賦值就是整個函式的區域變數）。

    不往巢狀 def / lambda / class / comprehension 裡收：它們是自己的作用域，裡面的賦值不影響外層。
    巢狀 def 的名稱本身也不算：它是符號，呼叫要連到它。global / nonlocal 宣告的也不算。
    `except E as err` 不算：它只在 handler 裡有效，由 visitor 在 handler 本體另推一層作用域。
    """
    names = parameter_names(node.args)
    global_names: set = set()
    nonlocal_names: set = set()
    pending = list(node.body)
    while pending:
        child = pending.pop()
        if isinstance(child, ast.Global):
            global_names.update(child.names)
        elif isinstance(child, ast.Nonlocal):
            nonlocal_names.update(child.names)
        elif isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store):
            names.add(child.id)
        elif isinstance(child, ast.NamedExpr):  # walrus 綁定在外層函式，即使寫在 comprehension 裡
            names.add(child.target.id)
        if isinstance(child, NESTED_SCOPES):
            if isinstance(child, COMPREHENSIONS):
                pending.extend(walrus_targets(child))
            elif isinstance(child, ast.Lambda):  # lambda 預設值在外層求值，裡面的 walrus 綁到這個函式
                pending.extend(child.args.defaults + [d for d in child.args.kw_defaults if d is not None])
            continue
        pending.extend(ast.iter_child_nodes(child))
    # 函式內的 import（延遲 import）不算遮蔽：它們已記成檔案層 import，呼叫要連到被 import 的符號
    return names - global_names - nonlocal_names, global_names


COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)


def walrus_targets(node: ast.AST) -> list:
    """node 所在作用域的 walrus：穿過 comprehension（綁到外層），不進 lambda / def / class（它們自己的）。"""
    found, pending = [], [node]
    while pending:
        child = pending.pop()
        if isinstance(child, ast.NamedExpr):
            found.append(child)
        if child is not node and isinstance(child, ast.Lambda):
            pending.extend(child.args.defaults + [d for d in child.args.kw_defaults if d is not None])
            continue  # 預設值在外層求值，本體是 lambda 自己的作用域
        if child is not node and isinstance(child, NESTED_SCOPES) and not isinstance(child, COMPREHENSIONS):
            continue
        pending.extend(ast.iter_child_nodes(child))
    return found


def receiver_name(node) -> Optional[str]:
    """方法的第一個參數就是接收者（self / cls）；staticmethod 沒有接收者。"""
    if any(dotted_tail(d) == "staticmethod" for d in node.decorator_list):
        return None
    params = node.args.posonlyargs + node.args.args
    return params[0].arg if params and params[0].arg in ("self", "cls") else None


def dotted_tail(node: ast.AST) -> Optional[str]:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None
