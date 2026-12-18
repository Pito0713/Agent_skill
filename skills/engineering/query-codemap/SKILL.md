---
name: query-codemap
description: |
  用自建 codemap（純 Python 標準庫）查詢 repo 程式碼圖譜：呼叫者、被呼叫者、影響範圍、受影響測試、循環 import。 觸發：codemap、程式碼地圖、誰呼叫了這個函式、這個函式呼叫了什麼、改這個會影響哪裡、影響範圍、blast radius、哪些測試受影響、循環 import
metadata:
  trigger: 已建 .codemap 索引的 repo 中問結構性問題（呼叫鏈 / 影響範圍 / 受影響測試）時觸發
  version: "1.0"
  last_updated: "2026-12-18"
---

# Query Codemap（程式碼地圖查詢）

`bin/codemap.py` 把 repo 解析成 SQLite 圖譜（`<repo>/.codemap/graph.db`）：
節點是 file / function / method / class / interface / route，邊是
calls / instantiates / renders / references / extends / implements / imports / mounts。
全部用 Python 3.9 標準庫實作，不依賴 npm、pip 或任何外部服務。

```bash
CM="python3 ~/Agent_skill/bin/codemap.py"
```

## 觸發條件

- 問題是**結構性**的：誰呼叫誰、改 X 會影響哪裡、這次 diff 該跑哪些測試、有沒有循環 import、某 API route 的 handler 呼叫了什麼
- **不適用**：設定檔、文件、shell script（不在索引內），照常 Read / Grep

**與其他 skill 的分界**：
- `onboarding`：接手整個專案的流程；有索引時，「了解架構」步驟可用本 skill 查呼叫關係
- `cli-delegate`「掃一下整個專案」：有索引時先用本 skill；沒索引或要異模型交叉驗證才委派 codex
- `debug-flow`：除錯流程照走，需要追呼叫鏈或影響範圍時插入本 skill

## 支援範圍與已知限制

| 語言 | 解析方式 | 準確度 |
|------|---------|-------|
| Python | 標準庫 `ast` | 宣告與呼叫位置精確 |
| TS / TSX / JS / JSX | 自寫 tokenizer + 樣式比對 | 一般寫法可靠，見下方限制 |

- **沒有型別推論**：`obj.method()` 在接收者型別不明時，只有全 repo 僅一個同名 method、且名稱不是常見內建方法（get / map / run…）時才會連線；其餘會漏掉
- **不支援**：tsconfig `paths` alias（`@/x`）、動態派發（callback 註冊、事件）、前端 router 設定、前端呼叫 API 對應到後端 route
- route 只認 Express 風格（`router.post('/x', ...)`），而且檔案要 import express / fastify / koa / hono；`app.use('/prefix', router)` 會把 route 標成完整路徑

## 執行步驟

### Step 0：前置確認

```bash
$CM status
```

```
[ ] exit 2（沒有 .codemap/）→ 建索引是使用者的決定：說明會在 repo 根目錄建立 .codemap/
    （內含 .gitignore 忽略自己，不會出現在 git status），問是否執行 `$CM index`
[ ] status 顯示索引是舊版 codemap 建的 → `$CM index` 重建
```

查詢指令會先自動增量同步（沒有變更時約 0.01 秒），不必手動 sync。

### Step 1：依問題選指令

| 問題型態 | 指令 |
|---------|------|
| 依名稱找符號（子字串、不分大小寫）| `$CM query <text> [--kind function]` |
| 讀符號原始碼（帶行號）+ 呼叫者 | `$CM node <symbol>` |
| 誰呼叫 / 引用它 | `$CM callers <symbol>` |
| 它呼叫 / 引用了誰 | `$CM callees <symbol>` |
| 改它會影響哪裡 | `$CM impact <symbol> --depth 3` |
| 這次改動該跑哪些測試 | `git diff --name-only HEAD \| $CM affected --stdin --quiet` |
| 循環 import（`import type` 不算）| `$CM cycles`（有循環時 exit 1，屬正常結果）|

- 同名定義多處時加 `-f <路徑片段>` 縮小範圍；route 可用完整路徑查，例如 `$CM callees "POST /api/products/pricing-batch/apply"`
- 要程式處理時加 `--json`；查別的 repo 用 `-p <repo>`
- 名稱要用程式碼裡的英文符號名；不知道名稱時先 `query` 找，或改用 Grep

### Step 2：使用規則

```
[ ] 直接在主對話查，不派 Explore subagent 做結構探索（輸出精簡，重讀檔案是重工）
[ ] 先 callers / callees / impact，需要看實作時才 node；要 Edit 前仍以 Read 確認目標行
[ ] 結果是靜態近似：回答「沒有呼叫者」之前，用 Grep 搜一次名稱確認
    （動態派發、型別不明的 method 呼叫可能漏掉）
[ ] exit 3 = 找不到這個名稱的定義：改用 query 找相近名稱
```

## 輸出格式

回答使用者時：

1. **結論**：1–3 句回答問題
2. **路徑 / 影響**：呼叫鏈寫成 `a() → b() → c()`；影響範圍列 `file_path:line`
3. **依據**：註明「來源：codemap <指令>」；用 Grep 補查過的也說明
4. 沒有索引時明說，並給 Step 0 的下一步，不假裝查過

## 範例

```
使用者：改 recalc 會影響哪裡？
→ $CM impact recalc -f backend --depth 3
→ 結論：直接呼叫者 4 個（含 2 個 API route），3 層內共 16 個符號
   路徑：PATCH /api/products/:id → recalc()
   受影響：backend/src/routes/products.ts:152、backend/src/helpers/pricingBatch.ts:110 …
   建議跑：git diff --name-only | $CM affected --stdin
```

## 維護

- 程式：`bin/codemap.py`（CLI）、`bin/codemap_lib/`（lexer / 抽取 / 儲存 / 解析 / 查詢）
- 測試：`python3 bin/test_codemap.py`
- 抽取邏輯改版時，遞增 `codemap_lib/__init__.py` 的 `SCHEMA_VERSION`，讓舊索引提示重建
