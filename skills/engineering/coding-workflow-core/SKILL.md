---
name: coding-workflow-core
description: |
  實作任何功能的強制四階段流程（理解→計畫→實作→驗證）與 commit 前 checklist。 觸發：每次 session 自動生效（常駐）
metadata:
  trigger: 每次 session 涉及程式碼實作時自動生效（常駐）
  version: "1.0"
  last_updated: "2026-07-04"
---

# Coding Workflow — Core

實作任務的工作流程。小改動（單檔、意圖明確）可以合併階段直接做；下面的確認點只在條件成立時停下。

---

## Phase 0：自動偵測技術堆疊（每次 session 開始執行一次）

讀取專案根目錄的設定檔，自動載入對應規範：

| 偵測條件 | 自動載入 |
|---------|---------|
| `tsconfig.json` 或 `*.ts` 存在 | `@rules/typescript.md` |
| `package.json` 含 `"react"` | `@rules/react.md` |
| `next.config.*` 存在 | `@rules/nextjs.md` |
| `requirements.txt` / `pyproject.toml` / `*.py` 存在 | `@rules/python.md` |
| `*.test.*` / `*.spec.*` / `jest.config.*` / `pytest.ini` 存在 | `@rules/testing.md` |
| `.git/` 存在且任務涉及 commit / PR / branch | `@rules/git.md` |
| `package.json` 含 `"react"` / `"vue"` / `"next"` | `@rules/frontend-security.md` |

**偵測方式（原生工具優先，不開 shell）**：

1. **先用 harness 原生唯讀工具**（免逐次核准、速度快）：
   - 檔案存在性：用 Glob / list_dir 類工具檢查 `tsconfig.json`、`next.config.*`、`requirements.txt`、`pyproject.toml`、`*.test.*`、`jest.config.*`、`pytest.ini`
   - 內容偵測：用 Grep / grep_search 類工具在 `package.json` 找 `"react"` / `"vue"` / `"next"`
2. **原生工具不可用時才 fallback 到 shell**：

```bash
bash ~/Agent_skill/bin/detect-stack.sh <專案根目錄>   # 每行一個要載入的 rules 檔；git.md 依任務判斷
```

> 原因：部分 harness（如 Antigravity）對 shell 指令逐次要求使用者核准，Phase 0 用 shell 會讓每個 session 開局就卡一次人工點擊；原生唯讀工具無此問題。

---

## Phase 1：理解（Understand）

```
[ ] 讀取相關檔案，理解現有架構
[ ] 確認技術堆疊與框架版本（Phase 0 已自動偵測）
[ ] 找到相關的 types / interfaces
[ ] 確認 edge cases 與限制條件
```

**輸出**：用 1-3 句話摘要「我理解的需求是：...」。需求有多種理解、且會導致明顯不同的工作時才停下等確認；否則直接進 Phase 2。

---

## Phase 2：計畫（Plan）

```
[ ] 列出需要新增/修改的檔案清單
[ ] 說明實作順序（由內而外：types → logic → UI）
[ ] 指出潛在風險或需要特別注意的地方
```

**輸出**：條列式計畫。涉及破壞性、不可逆、對外（deploy、push、發送）或跨多檔的高風險變更時，等確認後才進入 Phase 3；其他情況列出計畫後直接實作。

---

**Phase 2.5：Tech Lead Mode 判斷（可選）**

若符合 `skills/engineering/tech-lead-mode/SKILL.md` 啟用條件（跨服務或跨模組 / 曾卡關 / 高風險 / 易 scope creep），詢問使用者是否切換為 tech-lead-mode 執行 Phase 3（工單化 + 委派 executor + close gate），取代直接實作。不符合條件則略過，直接進入 Phase 3。

---

## Phase 3：實作（Implement）

```
[ ] 從型別/介面定義開始
[ ] 實作核心邏輯
[ ] 實作 UI 或 API layer
[ ] 加入錯誤處理
[ ] 加入基本測試（至少 happy path + 1 error case）
```

**Checklist before commit**：

```
[ ] （TypeScript 專案）無型別錯誤（tsc --noEmit）
[ ] Linter 無錯誤（eslint / ruff）
[ ] 所有現有測試通過
[ ] 無 console.log / debug prints
[ ] 無 hardcoded values
[ ] 函式單一職責；超過 50 行的函式在回報或 PR 寫一句不拆的理由
```

---

## Phase 4：驗證（Verify）

```
[ ] 執行相關測試
[ ] 實際執行主要 flow（啟動 app / 跑 CLI / 打 API），貼輸出或截圖；跑不起來要明說原因，不得以「邏輯上正確」代替
[ ] 檢查 edge cases
[ ] Review 自己的 diff（git diff）
```

常駐 App 要驗證已安裝及執行中的版本，未生效須明說並附生效指令。macOS 原生控制項要核對內容與焦點，AX 寫入後要重載回讀。涉及上述情境時，依 `~/Agent_skill/skills/engineering/coding-workflow-core/references/app-verification.md` 執行對應檢查。

**輸出**：「實作完成，以下是摘要：...」+ 下一步建議。
