"""抽取器輸出的資料結構：每個檔案一份 FileFacts，交給 store 寫入。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List, Optional


@dataclass
class Symbol:
    name: str
    kind: str  # function / method / class / interface / type_alias / constant / variable / route
    line: int
    end_line: int
    parent: Optional[int] = None  # 同檔 symbols 串列中的索引（method → class）
    is_exported: bool = False
    is_default_export: bool = False


@dataclass
class Ref:
    """尚未解析的引用；owner 為同檔 symbols 索引，None 代表檔案層級。"""

    name: str
    kind: str  # call / new / render / ref / extends / implements / mount
    line: int
    owner: Optional[int] = None
    qualifier: Optional[str] = None
    extra: Optional[str] = None  # mount 的路徑前綴


@dataclass
class Import:
    local_name: Optional[str]  # None：side-effect import 或 export * from
    imported_name: Optional[str]  # 'default' / '*' / 具名
    module: str
    line: int
    is_type_only: bool = False
    is_reexport: bool = False


@dataclass
class FileFacts:
    language: str
    symbols: List[Symbol] = field(default_factory=list)
    refs: List[Ref] = field(default_factory=list)
    imports: List[Import] = field(default_factory=list)
