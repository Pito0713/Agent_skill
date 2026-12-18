#!/usr/bin/env python3
"""Phase 4 唯讀驗證。exit 0 相同，1 差異，2 無法驗證。"""
import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import NoReturn

FIELDS = ("width", "height", "steps", "guidanceScale", "loras")


def compare_binaries(build: Path, installed: Path) -> bool:
    for path in (build, installed):
        if not path.stat().st_size or not os.access(path, os.X_OK):
            raise ValueError(f"空檔或沒有執行權限：{path}")
    with build.open("rb") as source, installed.open("rb") as target:
        while True:
            chunk = source.read(1024 * 1024)
            if chunk != target.read(1024 * 1024):
                sys.stderr.write("安裝位置的執行檔與建置產物不同，請確認安裝步驟。\n")
                return False
            if not chunk:
                return True


def unique_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("JSON 有重複欄位")
    return values


def invalid_constant(value: str) -> NoReturn:
    raise ValueError(f"無效的 JSON 數值：{value}")


def finite_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        invalid_constant(value)
    return number


def read_profile(path: Path) -> dict[str, object]:
    data = json.loads(
        path.read_text(encoding="utf-8"),
        object_pairs_hook=unique_keys,
        parse_constant=invalid_constant,
        parse_float=finite_number,
    )
    if not isinstance(data, dict):
        raise ValueError(f"{path} 須為單一 JSON 物件")
    if "guidance_scale" in data:
        if "guidanceScale" in data:
            raise ValueError(f"{path} 含兩種 guidanceScale 欄位")
        data["guidanceScale"] = data.pop("guidance_scale")
    missing = [key for key in FIELDS if key not in data]
    if missing:
        raise ValueError(f"{path} 缺少 {', '.join(missing)}")
    for key in ("width", "height", "steps"):
        if type(data[key]) is not int or data[key] <= 0:
            raise ValueError(f"{path} 的 {key} 須為正整數")
    scale = data["guidanceScale"]
    if type(scale) not in (int, float):
        raise ValueError(f"{path} 的 guidanceScale 須為有限數值")
    if not isinstance(data["loras"], list) or not all(isinstance(x, dict) for x in data["loras"]):
        raise ValueError(f"{path} 的 loras 須為物件陣列")
    return data


def same_value(left: object, right: object) -> bool:
    """保留 JSON 的布林型別，避免 LoRA 的 true 和 1 被 Python 當成相等。"""
    if isinstance(left, bool) or isinstance(right, bool):
        return left is right
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(same_value(left[k], right[k]) for k in left)
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(same_value(a, b) for a, b in zip(left, right))
    return left == right


def compare_profiles(expected: Path, exported: Path) -> bool:
    target, actual = read_profile(expected), read_profile(exported)
    changed = [key for key in FIELDS if not same_value(target[key], actual[key])]
    if changed:
        sys.stderr.write(f"重新匯出的值不同，請停止後續操作：{', '.join(changed)}\n")
        return False
    return True


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("binary", "draw-things"))
    parser.add_argument("expected", type=Path, help="本次建置的執行檔或目標 JSON")
    parser.add_argument("actual", type=Path, help="已安裝的執行檔或重載後獨立匯出的 JSON")
    args = parser.parse_args()
    try:
        for path in (args.expected, args.actual):
            if not path.is_file():
                raise ValueError(f"找不到一般檔案：{path}")
        if args.expected.samefile(args.actual):
            raise ValueError("請提供兩份獨立檔案")
        binary = args.mode == "binary"
        compare = compare_binaries if binary else compare_profiles
        if not compare(args.expected, args.actual):
            return 1
    except (OSError, ValueError, OverflowError, RecursionError) as error:
        sys.stderr.write(f"無法驗證：{error}\n")
        return 2
    summary = "執行檔內容一致，未檢查執行中版本" if binary else f"設定一致：{', '.join(FIELDS)}"
    sys.stdout.write(summary + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
