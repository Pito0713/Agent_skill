---
name: query-codemap
description: |
  觸發：codemap、程式碼地圖、誰呼叫了這個函式、這個函式呼叫了什麼、改這個會影響哪裡、影響範圍、blast radius、哪些測試受影響、循環 import。 用自建 codemap（純 Python 標準庫）查詢 repo 程式碼圖譜：呼叫者、被呼叫者、影響範圍、受影響測試、循環 import
metadata:
  trigger: 已建 .codemap 索引的 repo 中問結構性問題（呼叫鏈 / 影響範圍 / 受影響測試）時觸發
  version: "2.3"
  last_updated: "2026-12-18"
---

# Query Codemap（程式碼地圖查詢）

`bin/codemap.py` 把 repo 解析成 SQLite 圖譜（`<repo>/.codemap/graph.db`）：
節點是 file / function / method / class / interface / route，邊是
calls / instantiates / renders / references / extends / implements / imports / mounts。
全部用 Python 3.9 標準庫實作，不依賴 npm、pip 或任何外部服務。

```sh
# zsh 與 bash 都可用。不要寫成變數再展開（CM="python3 ~/..." 然後 $CM）：zsh 不拆字、bash 不展開引號內的 ~
codemap() { python3 -B "$HOME/Agent_skill/bin/codemap.py" "$@"; }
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
- route 只認 Express 風格（`router.post('/x', ...)`），而且檔案要 import express / fastify / koa / hono；`app.use('/prefix', router)` 會把那個 router 的 route 標成完整路徑（同檔多個 router 各自掛載）；同一個 router 掛多個前綴時每個前綴都查得到
- 參數、callback 參數、區域變數跟 import 同名時視為遮蔽，不連線：參數到函式結束（沒有本體的 overload / declare / abstract 只在括號內）、arrow 參數到 arrow 結束、`for (let i ...)` 到整個迴圈敘述結束（沒有大括號也一樣）、其他 const / let / var（含 `for (var ...)`）到所在 `{}` 區塊結束（var 不提升到函式層）；Python 依函式、lambda、comprehension 各自的作用域，`except E as err` 只在該 handler 內（類別層的名稱對方法不可見）、內層 `global` 也照規則處理；參數與回傳的型別標註（含 `models.Order`、字串標註 `"Order"`，`Literal` 的內容與 `Annotated` 的字串是值不解析，`Annotated[T, Depends(f)]` 的 metadata 照一般程式碼分析）算在函式身上。`lib.run()` 的 lib 是參數時，接收者視為型別不明；Python 方法只有第一個參數（self / cls，staticmethod 除外）視為該類別，其他地方的 self / cls 視為型別不明。例外：函式範圍判斷錯時遮蔽也跟著失效，見下方「TS/TSX 泛型的已知漏圖」3、4
- 從物件解構出來的函式（`const { save } = useForm()`）是區域變數，不會連到原本定義的函式
- 已知的範圍誤判（對抗驗證找到、刻意不處理的長尾，處理它們會讓常見寫法出錯）：以行尾關鍵字或 `!` 換行接運算元的運算式
  （`await` / `void` / `typeof` 換行，有沒有分號都一樣）、跨行的 `a < b` … `c >` 比較被當成泛型、泛型 optional call
  `this.m?.<T>()`、巢狀 class 閉包裡的外層 self、解構的頂層 `for (var {x} of …)`；Python 的 `Depends(models.helper)`
  只連到 models 檔案、巢狀 def 預設值裡 lambda 的 walrus、同一個類別重複使用同名 except alias、函式內 `import typing as X`
  的別名會影響外層 annotation；同行裝飾器後 method 的參數遮蔽、`@a.b()` 裝飾器、`#x?` / `'x'?` 可選欄位、
  值是裸識別字 `of` / `get` / `set` 的欄位會讓下一個 method 消失或誤連；函式內獨立一行以 `cond ?` 換行的三元運算式；
  未知接收者（`o.this.x()`、`a[0].x()`）在全 repo 只有一個同名 method 時仍會連過去；同一個 `const` 敘述的第二個以後宣告不建符號。
  型別範圍的長尾：`readonly` / `new` 換行接型別、無空白的 `type A<T>=B` 後接比較、函式型別當泛型 constraint、`a << b` 位移比較
  跨行被當成泛型；泛型 arrow 當參數預設值時的參數範圍；type alias 後面緊接的獨立 JSX 不算 render；名為 `as` 的函式不算呼叫；
  Python 字串 annotation 混用三引號換行與 `\n` 跳脫、或由相鄰字串串接時，行號可能偏移。
- TS/TSX 泛型的已知漏圖（2026-12-19 對抗驗證第十輪後凍結：手寫 tokenizer 再擴充只會把誤判推到別的寫法）：
  1. 泛型 JSX 元件 `<Select<string> />`（.tsx）：之後的宣告可能歸錯 owner 或消失。
  2. 多行巢狀 JSX 裡的 callback（.tsx）：呼叫可能歸給上一層元件或檔案。
  3. 帶明確型別引數的呼叫 `send<A, B>(…)` 出現在**表達式形式**的 arrow 本體（`=> send<A, B>(…)`，不是 `=> { … }`；.ts / .tsx）：
     arrow 的範圍可能在型別引數的逗號提前結束，逗號之後的呼叫改歸給外層函式或檔案；arrow 參數的遮蔽也跟著失效，與 import 同名的參數（`fs.map(dispatch => …)`）
     會被連到 import，外層函式變成假的呼叫者。
  4. 複合 constraint 加預設值的泛型欄位 `Map<K, <T extends R<K, V> = {}>(x: T) => T>`（.ts / .tsx）：之後的 method
     可能消失，呼叫改歸給 class，method 參數的遮蔽失效而產生假依賴。
  TSX 的 `<T>` 只有在 `<T,`、`<T =`、`<const T` / `<in T` / `<out T`，或 `<...>(...)` 後面接 `=>` / `:` 時才當型別參數，其餘當 JSX。
  補查條件（.ts / .tsx）：`callers` / `callees` 結果偏少；owner 是檔案或 class 而不是函式；或呼叫處那一行（或所在 arrow）
  有 `名稱<…>(` 形式的明確型別引數、或呼叫者有與被查名稱同名的參數——這些情況打開該行確認，或以 Grep 補查。
  type alias 與 interface 的內容不追蹤引用（靠 import 邊）。遇到「沒有呼叫者」的結論仍以 Grep 確認
- 2026-12-18 在 Shopee（195 檔）以 TypeScript 6.0.3 AST + TypeChecker 獨立比對：直接呼叫 1487/1487、JSX render 534/534、函式 654/654、route 71/71、相對 import 607/607、affected 60 組配對 0 差異

## 執行步驟

### Step 0：前置確認

```sh
codemap status
```

```
[ ] exit 2（沒有 .codemap/）→ 建索引是使用者的決定：說明會在 repo 根目錄建立 .codemap/
    （內含 .gitignore 忽略自己，不會出現在 git status），問是否執行 `codemap index`
[ ] status 顯示索引版本不同 → 下一個查詢會先完整重建（Shopee 約 0.6 秒），不必手動處理；
    加了 --no-sync 的查詢不會重建，改回 exit 2（JSON 的 error 是 index_outdated）
```

查詢指令會先自動增量同步：沒有變更時不寫入資料庫，整個查詢約 50 ms（含 Python 啟動）。
比對依據是 size + mtime + ctime；懷疑有工具改了內容卻保留時間戳時，跑 `codemap sync --verify` 逐檔比雜湊。

### Step 1：依問題選指令

| 問題型態 | 指令 |
|---------|------|
| 依名稱找符號（子字串、不分大小寫，`_` `%` 照字面比對）| `codemap query <text> [--kind function]` |
| 讀符號原始碼（帶行號）+ 呼叫者 | `codemap node <symbol>` |
| 誰呼叫 / 引用它 | `codemap callers <symbol>` |
| 它呼叫 / 引用了誰 | `codemap callees <symbol>` |
| 改它會影響哪裡 | `codemap impact <symbol> --depth 3` |
| 改這個檔案會影響哪裡 | `codemap impact <檔案路徑>`（檔內全部符號，加上 import 這個檔案的檔案與用到那些名稱的符號；barrel 檔也適用）|
| 這次改動該跑哪些測試 | `git diff --name-only --no-renames HEAD \| codemap affected --stdin --quiet` |
| 循環 import（`import type` 不算）| `codemap cycles`（有循環時 exit 1，屬正常結果）|

- 同名定義多處時加 `-f <路徑片段>` 縮小範圍；沒有任何定義符合 `-f` 時 exit 3，並列出實際定義所在的檔案
- 檔案路徑先完全比對（相對專案根目錄）；沒有才比對路徑結尾，此時同名檔案可能多個，用 `-f` 縮小
- route 可用完整路徑查，例如 `codemap callees "POST /api/products/pricing-batch/apply"`
- callers / callees 預設最多列 50 筆，標題會寫「showing N of M」與各關係（calls / imports / references）筆數；要完整清單加 `-l 1000`
- 要程式處理時加 `--json`（含 `total`、`truncated`、`by_relation`）；查別的 repo 用 `-p <repo>`
- 名稱要用程式碼裡的英文符號名；不知道名稱時先 `query` 找，或改用 Grep

### Step 2：使用規則

```
[ ] 直接在主對話查，不派 Explore subagent 做結構探索（輸出精簡，重讀檔案是重工）
[ ] 先 callers / callees / impact，需要看實作時才 node；要 Edit 前仍以 Read 確認目標行
[ ] 結果是靜態近似：回答「沒有呼叫者」之前，用 Grep 搜一次名稱確認
    （動態派發、型別不明的 method 呼叫可能漏掉）
[ ] exit 3 = 找不到這個名稱的定義（或 -f 沒有符合的）：改用 query 找相近名稱
[ ] affected 判讀：
    - 已刪除的原始碼：把它放回路徑集合重新解析所有 import，找出刪除前依賴它的檔案；JSON 的 deleted 列出這些路徑
    - exit 4 = 有改動無法分析，JSON 的 unanalyzed 列出：不在索引的檔案（設定檔、CSS、shell 等）、
      刪掉的非原始碼、git（HEAD、index、歷史刪除紀錄）都沒有的路徑（多半打錯）。不能只跑列出的測試，要擴大測試範圍並告訴使用者
    - 不是 git repo 時無法確認路徑是否存在過：不存在的原始碼路徑一律當成已刪除
    - git 是淺 clone 時看不到較早的刪除紀錄：這類路徑會列入 unanalyzed（exit 4），照上一條處理
    - 路徑解讀：命令列參數相對目前目錄（目前目錄跟專案無關、不在專案內也不是它的上層時，才相對專案根目錄）；
      `--stdin` 只相對 git 根目錄（配合 git diff --name-only，git 對中文檔名加的引號跳脫會自動還原）。
      一定要加 `--no-renames`：預設的改名偵測只列新路徑，import 舊路徑的測試會漏掉且 exit 0
      專案根目錄外的路徑（monorepo 的其他 package）列在 JSON 的 outside_project，不影響 exit code
    - 預設只往上追 5 層 import（`--depth`）；依賴鏈很長的專案可加大，例如 `--depth 10`
    - 空結果只代表靜態 import 找不到依賴，不能當成「可以不跑測試」的依據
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
→ codemap callers recalc -f backend          # 直接呼叫者 4 個，另有 2 個檔案 import
→ codemap impact recalc -f backend --depth 4
→ 結論：直接呼叫者 4 個（含 2 個 API route）；3 層內 14 個符號，第 4 層才到批次調價 API
   路徑：POST /api/products/pricing-batch/apply → applyPricingBatch() → previewPricingBatch()
         → buildRow() → recalc()
   受影響：backend/src/routes/products.ts:152、backend/src/helpers/pricingBatch.ts:110 …
   建議跑：git diff --name-only --no-renames | codemap affected --stdin
```

## 維護

- 程式：`bin/codemap.py`（CLI）、`bin/codemap_lib/`（lexer / 抽取 / 區域綁定 / Python 作用域 / 儲存 / 解析 / 查詢 / affected / git）
- 測試：`python3 -B bin/test_codemap.py && python3 -B bin/test_codemap_regressions.py && python3 -B bin/test_codemap_round2.py && python3 -B bin/test_codemap_round3.py && python3 -B bin/test_codemap_round4.py && python3 -B bin/test_codemap_round5.py && python3 -B bin/test_codemap_round6.py && python3 -B bin/test_codemap_round7.py && python3 -B bin/test_codemap_round8.py && python3 -B bin/test_codemap_round9.py && python3 -B bin/test_codemap_round10.py && python3 -B bin/test_codemap_round11.py`
- 抽取邏輯或資料表改版時，遞增 `codemap_lib/__init__.py` 的 `SCHEMA_VERSION`：舊索引會在下次查詢時完整重建，成功後才寫入新版本號
- 新增 skill 或改名後，兩個 adapter 都要重新接線：`bash bin/setup-claude.sh`、`bash bin/setup-codex.sh`，再跑
  `python3 -B bin/validate-skill-index.py --claude-adapter ~/.claude/skills --codex-adapter ~/.codex/skills`
