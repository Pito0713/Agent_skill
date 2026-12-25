"""bin/skill_snippet_checks.py 的測試。錯誤案例取自 2026-12-24 修正前（ddb2cf7、3ecf674）的真實寫法。"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import skill_snippet_checks as checks

KNOWLEDGE_SEARCH = """```bash
# vault：必須有，缺設定時 stderr 列出設定步驟
if [ "$SOURCE" = vault ]; then
  OBSIDIAN_VAULT_PATH=$(~/Agent_skill/bin/vault-env.sh) || exit 1
fi
```

```bash
KEYWORDS=("關鍵字1" "關鍵字2" "關鍵字3")
HITS=$(OBSIDIAN_VAULT_PATH="$OBSIDIAN_VAULT_PATH" ~/Agent_skill/bin/knowledge-grep.sh \\
  --source "$SOURCE" --top 5 "${KEYWORDS[@]}")
UNIQUE_FILES=()
while IFS= read -r f; do [ -n "$f" ] && UNIQUE_FILES+=("$f"); done <<< "$HITS"
```

```bash
for f in "${UNIQUE_FILES[@]}"; do
  echo "=== $f ==="
  grep -i -A 5 -B 2 "${KEYWORDS[0]}" "$f" 2>/dev/null | head -20
done
```
"""
# 變數照樣有值，或 shell 根本不會展開
ALLOWED = {
    "同一段設定": '```bash\nA=$(date) || exit 1\necho "$A"\n```',
    "for 與 read": '```bash\nfor f in *.md; do echo "$f"; done\nwhile IFS= read -r a b; do echo "$a$b"; done <x\n```',
    "awk 的單引號": "```bash\nawk -F: '{print $NF, $total}' x\n```",
    "跳脫字元": '```bash\necho "\\$A" \\$B\n```',
    "註解": '```bash\nls  # 需要 $A\n# "$B\n```',
    "加引號的 heredoc": "```bash\npython3 - <<'PY'\nprint(\"$A\")\nPY\n```",
    "heredoc 內文的撇號": "```bash\ncat <<END\ndon't\nEND\nA=1\necho \"it's $A\"\n```",
    "註明沒有值時怎麼辦": '```bash\necho "${A:-無}" "${B:?請先設定 B}"\n```',
    "shell 內建變數": '```bash\nls "$HOME" "${TMPDIR}"\n```',
    "行內只是提到變數": "vault 根目錄是 `$OBSIDIAN_VAULT_PATH`。",
    "不是 shell 的區塊": '```ts\nconst a = `${b}`\n```\n\n```\ncd skills/life/demo && echo "$A"\n```',
    "先切到 repo": "```bash\ncd ~/Agent_skill\nmv skills/a.md skills/<分類>/b.md\n```",
    "先切到 scripts": "```bash\ncd ~/Agent_skill/skills/life/demo/scripts\npython3 scale.py temp 350 F\n```",
    "完整路徑": "```bash\npython3 ~/Agent_skill/skills/life/demo/scripts/scale.py\n```",
    "使用者專案自己的檔案": "```bash\npython3 manage.py test\nls bin/ skills/other/\n```",
    "檔名用 NUL 分隔": "```bash\nfind . -name '*.py' -print0 | xargs -0 cat\nfind . -print0 | xargs -n 1 -0 cat\n```",
    "find 的結果沒有被拆開": '```bash\nN=$(find . -name x)\nls "$(find . -name x)"\necho "共 $(find . -type f | wc -l) 個"\nfind . -type d | sort\n```',
}


class SnippetCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repository = Path(folder.name).resolve()
        self.package = self.repository / "skills/life/demo"
        (self.package / "scripts").mkdir(parents=True)
        (self.package / "scripts/scale.py").touch()

    def found(self, markdown: str, name: str = "SKILL.md") -> list[str]:
        """每一項是「行號: 說明」。"""
        (self.package / "SKILL.md").touch()
        document = self.package / name
        document.parent.mkdir(exist_ok=True)
        document.write_text(markdown, encoding="utf-8")
        prefix = document.relative_to(self.repository).as_posix() + ":"
        errors = checks.snippet_errors(self.repository)
        self.assertTrue(all(error.startswith(prefix) for error in errors), errors)
        return [error[len(prefix):] for error in errors]

    def assert_found(self, markdown: str, *expected: str) -> None:
        errors = self.found(markdown)
        self.assertEqual(len(errors), len(expected), errors)
        for error, start in zip(errors, expected):
            self.assertTrue(error.startswith(start), f"{error!r} 應以 {start!r} 開頭")

    def test_mentor_inline_command(self) -> None:
        line = '- **Phase 0**：每次回覆前 `ls "$OBSIDIAN_VAULT_PATH/knowledge/tech"/*.md`。有筆記 → 開頭加'
        self.assert_found(f"# mentor\n\n{line}\n", "3: $OBSIDIAN_VAULT_PATH ")
        self.assertIn("vault-env.sh", self.found(line)[0])

    def test_knowledge_search_blocks(self) -> None:
        self.assert_found(
            KNOWLEDGE_SEARCH, "3: $SOURCE ", "10: $OBSIDIAN_VAULT_PATH ", "11: $SOURCE ",
            "17: $UNIQUE_FILES ", "19: $KEYWORDS ",
        )

    def test_obsidian_save_reports_a_line_once(self) -> None:
        move = 'mv "$VAULT_PATH/inbox/<filename>.md" "$VAULT_PATH/knowledge/tech/<filename>.md"'
        self.assert_found(f"```bash\n{move}\n```", "2: $VAULT_PATH ")

    def test_used_before_it_is_set(self) -> None:
        self.assert_found('```bash\necho "$A"\nA=1\n```', "2: $A ")

    def test_unquoted_heredoc_expands(self) -> None:
        self.assert_found("```bash\ncat <<END\n$A\nEND\n```", "3: $A ")

    def test_folder_that_only_exists_in_this_repository(self) -> None:
        self.assert_found(
            "```bash\ncd skills/life/demo/scripts\npython3 scale.py temp 350 F\n```",
            "2: 「skills/life/demo/scripts」",
        )

    def test_own_script_without_changing_folder(self) -> None:
        errors = self.found("```bash\npython3 scale.py convert 2 cup g --ingredient 麵粉\n```")
        self.assertEqual(len(errors), 1, errors)
        self.assertIn("cd ~/Agent_skill/skills/life/demo/scripts", errors[0])

    def test_relative_cd_does_not_count(self) -> None:
        # tw-stock-tracker 舊版 158 行：前面只有相對路徑的 cd，盤點時漏算過
        block = "```bash\ncd ../../other/scripts && python3 rotation.py sync && cd -\npython3 scale.py --top 20\n```"
        self.assert_found(block, "3: 執行 scale.py ")
        self.assert_found("```bash\ncd scripts && python3 scale.py\n```", "2: 執行 scale.py ")
        self.assert_found("```bash\npython3 scripts/scale.py\n```", "2: 執行 scripts/scale.py ")

    def test_file_lists_split_on_spaces(self) -> None:
        # onboarding 舊版 34、51 行；後者的 xargs 在下一行
        self.assert_found('```bash\nwc -l $(find . -name "*.ts" 2>/dev/null) | tail -1\n```', "2: find ")
        block = '```bash\n# 掃描\nfind ./src -name "*.ts" -o -name "*.go" | \\\n  xargs cat | codex-ro.sh --stdin "分析"\n```'
        self.assert_found(block, "3: find ")
        self.assert_found('```bash\necho "檔案" $(find . -name x)\n```', "2: find ")

    def test_skill_named_as_a_file(self) -> None:
        # debug-flow 舊版 190 行、tech-lead-mode 舊版 213 行（在程式碼區塊裡）
        self.assert_found("| `demo.md` | Phase 1 系統性縮小範圍 |", "1: 沒有 demo.md ")
        self.assert_found("```\ndemo.md    Phase 2 完成後 → demo.md\n```", "2: 沒有 demo.md ")

    def test_files_that_may_share_a_skill_name(self) -> None:
        for name, markdown in {
            "帶路徑的是別的檔案": "寫進 `docs/demo.md`，或 `~/notes/demo.md`",
            "不是 skill 的檔名": "更新 `README.md` 與 my-demo.md",
            "正確的引用": "依 `demo` 前置確認，見 `skills/life/demo/SKILL.md`",
        }.items():
            with self.subTest(name):
                self.assertEqual(self.found(markdown), [])
        (self.package / "references").mkdir()
        (self.package / "references/demo.md").touch()
        self.assertEqual(self.found("見同資料夾的 demo.md", "references/usage.md"), [])

    def test_guides_outside_skills(self) -> None:
        (self.package / "SKILL.md").touch()
        (self.repository / "governance").mkdir()
        # model-orchestration.md 舊版 16 行、README.md 舊版 316 行
        (self.repository / "governance/guide.md").write_text("| 網路搜尋 | codex 模式 A（`demo.md`） |", encoding="utf-8")
        (self.repository / "README.md").write_text(
            "| `demo.md` | 「bug」 |\n| v3.2 | 2026-06-25 | demo.md 升常駐 |\n```bash\necho \"$A\"\n```", encoding="utf-8")
        # 教訓只增不改，會引用當時的寫法；版本紀錄描述的是當時的檔案；指令檢查只管 skill
        (self.repository / "governance/lessons.md").write_text("把 skill 寫成 demo.md", encoding="utf-8")
        errors = [error.split(" 沒有 ")[0] for error in checks.snippet_errors(self.repository)]
        self.assertEqual(errors, ["README.md:1:", "governance/guide.md:1:"])

    def test_model_versions_in_rules(self) -> None:
        # 都是真實寫過、後來停用的型號：2026-06-08 的 agent 定義檔、
        # GEMINI.md 舊版 57 行、model-orchestration.md 2026-07-07 版 73 行
        (self.package / "SKILL.md").write_text("model: claude-sonnet-4", encoding="utf-8")
        (self.repository / "GEMINI.md").write_text(
            "- `Gemini 3.5 Flash`（L/M/H）、`Claude Opus 4.6 (Thinking)`", encoding="utf-8")
        (self.repository / "governance").mkdir()
        (self.repository / "governance/guide.md").write_text(
            "| 機械工 | `haiku` | `gpt-5.4-mini` |\n"
            "| 工作馬 | `sonnet` | Sol | `gemini-helium-high` |\nClaude Code 2.1.292 起可用", encoding="utf-8")
        # 歷史紀錄照寫當時的版本
        for name in ("README.md", "governance/lessons.md", "governance/letter-to-future-sessions.md"):
            (self.repository / name).write_text("當時用 gpt-5.5", encoding="utf-8")
        errors = [error.split("」")[0] for error in checks.snippet_errors(self.repository)]
        self.assertEqual(errors, [
            "skills/life/demo/SKILL.md:1: 「sonnet-4", "GEMINI.md:1: 「Gemini 3.5", "GEMINI.md:1: 「Opus 4.6",
            "governance/guide.md:1: 「gpt-5.4-mini",
        ])

    def test_references_and_unclosed_block(self) -> None:
        errors = self.found('說明\n\n```sh\npython3 scale.py "$A"', "references/usage.md")
        self.assertEqual([error.split(" ")[0] for error in errors], ["4:", "4:"])

    def test_allowed(self) -> None:
        for name, markdown in ALLOWED.items():
            with self.subTest(name):
                self.assertEqual(self.found(markdown), [])

    def test_inbox_is_not_a_skill_yet(self) -> None:
        inbox = self.repository / "skills/_inbox"
        inbox.mkdir()
        (inbox / "raw.md").write_text('```bash\necho "$A"\n```', encoding="utf-8")
        self.assertEqual(checks.snippet_errors(self.repository), [])


if __name__ == "__main__":
    unittest.main()
