#!/usr/bin/env python3
"""skill 描述的格式：觸發詞放最前面，清單超量被截時才留得住（ADR-045）。"""

from __future__ import annotations  # 本機為 macOS 系統 Python 3.9

import sys
import unicodedata
import unittest
from pathlib import Path

REPOSITORY = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY / "bin"))
from token_budget_spec import SpecError, compose_description, read_index  # noqa: E402

# 2026-12-14 到 12-24 的真實清單裡，被截描述的最小上限（顯示寬度，中文字算 2）。
# 重新量測的方式：plans/skill-triggers-first.md §7。
TIGHTEST_RECORDED_LIMIT = 182
# 觸發詞本身就超過上限。它常用，Claude Code 從最少用的開始截，所以沒被截過。
TOO_LONG_BUT_OFTEN_USED = {"tw-stock-tracker"}


def display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(char) in "WF" else 1 for char in text)


class DescriptionFormatTest(unittest.TestCase):
    def test_triggers_come_first(self) -> None:
        entry = {"name": "demo", "description": "做一件事。", "triggers": "甲、乙"}
        self.assertEqual(compose_description(entry), "觸發：甲、乙。 做一件事")

    def test_label_inside_a_field_is_rejected(self) -> None:
        for field in ("description", "triggers"):
            entry = {"name": "demo", "description": "做一件事。", "triggers": "甲", field: "某句 觸發：乙"}
            with self.subTest(field=field), self.assertRaisesRegex(SpecError, f"demo.*{field}"):
                compose_description(entry)

    def test_triggers_fit_the_tightest_recorded_limit(self) -> None:
        for entry in read_index(str(REPOSITORY)):
            if entry["name"] in TOO_LONG_BUT_OFTEN_USED:
                continue
            # 連後面的空白一起算：空白沒進到上限內，就會切在觸發詞自己的空白（如 code review）
            triggers = compose_description({**entry, "description": ""})
            with self.subTest(skill=entry["name"]):  # 小於：截斷時還要留一格給「…」
                self.assertLess(display_width(triggers), TIGHTEST_RECORDED_LIMIT, "清單超量時會被截掉，請縮短觸發詞")


if __name__ == "__main__":
    unittest.main()
