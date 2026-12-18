"""模組路徑解析：import 字串 → repo 內的相對路徑；外部套件回傳 None。"""

from __future__ import annotations

import posixpath
from typing import Iterable, List, Optional

JS_RESOLVE_EXTENSIONS = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".d.ts")
JS_RUNTIME_TO_SOURCE = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}


class ModuleResolver:
    def __init__(self, paths: Iterable[str]) -> None:
        self.paths = set(paths)

    def resolve(self, importer: str, module: str, imported: Optional[str]) -> Optional[str]:
        if importer.endswith(".py"):
            return self._resolve_python(importer, module, imported)
        return self._resolve_js(importer, module)

    # ---- JS / TS ----
    def _resolve_js(self, importer: str, module: str) -> Optional[str]:
        if not module.startswith("."):
            return None  # 套件或未支援的 alias（tsconfig paths 尚未支援）
        base = posixpath.normpath(posixpath.join(posixpath.dirname(importer), module))
        for candidate in self._js_candidates(base):
            if candidate in self.paths:
                return candidate
        return None

    @staticmethod
    def _js_candidates(base: str) -> List[str]:
        candidates = [base]
        stem, extension = posixpath.splitext(base)
        for source_extension in JS_RUNTIME_TO_SOURCE.get(extension, ()):
            candidates.append(stem + source_extension)  # ESM 的 TS 習慣寫 './x.js' 指向 x.ts
        candidates += [base + ext for ext in JS_RESOLVE_EXTENSIONS]
        candidates += [posixpath.join(base, "index" + ext) for ext in JS_RESOLVE_EXTENSIONS]
        return candidates

    # ---- Python ----
    def _resolve_python(self, importer: str, module: str, imported: Optional[str]) -> Optional[str]:
        base = self._python_module(importer, module)
        if imported and imported != "*":
            joiner = "" if module.endswith(".") else "."
            submodule = self._python_module(importer, module + joiner + imported)
            if submodule and (base is None or base.endswith("__init__.py")):
                return submodule  # `from pkg import mod`：mod 是子模組
        return base

    def _python_module(self, importer: str, module: str) -> Optional[str]:
        level = len(module) - len(module.lstrip("."))
        dotted = module[level:]
        relative = dotted.replace(".", "/") if dotted else ""
        if level:
            directory = posixpath.dirname(importer)
            for _ in range(level - 1):
                directory = posixpath.dirname(directory)
            return self._python_file(posixpath.join(directory, relative) if relative else directory)
        # 絕對 import：從 importer 所在目錄往上，模擬 sys.path 含腳本目錄與專案根目錄
        directory = posixpath.dirname(importer)
        while True:
            found = self._python_file(posixpath.join(directory, relative) if directory else relative)
            if found:
                return found
            if not directory:
                return None
            directory = posixpath.dirname(directory)

    def _python_file(self, base: str) -> Optional[str]:
        base = base.lstrip("/")
        for candidate in (base + ".py", posixpath.join(base, "__init__.py")):
            if candidate in self.paths:
                return candidate
        return None
