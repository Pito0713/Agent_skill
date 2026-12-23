---
name: code-review
description: |
  Code Review 協調器，自動偵測專案類型，依序執行邏輯→安全→測試→PR 格式審查。 觸發：code review、PR review、審查這段 code、有沒有問題、幫我看一下這段 code、merge 前
metadata:
  trigger: PR review / 程式碼品質審查 / merge 前確認
  version: "1.0"
  last_updated: "2026-07-04"
---

# Code Review — Orchestrator

## 觸發後第一步：確認審查範圍

詢問使用者（若未說明）：
> 「請問要審查的範圍是？」
> 1. 當前 git diff（`git diff HEAD`）
> 2. 特定檔案（請提供路徑）
> 3. 貼上的程式碼片段

確認後進入 Phase 0。

---

## Phase 0：偵測專案類型

照 `coding-workflow-core.md` Phase 0 的偵測表執行（單一事實來源，不在本檔重複維護）。

**輸出**：「偵測到：[技術堆疊]，載入對應規則」

---

## Phase 1：邏輯與可讀性審查

依據 `rules/coding-standards.md`：

- [ ] 函式單一職責；超過 50 行的函式有寫明不拆的理由
- [ ] 命名是否揭示意圖
- [ ] 有無巢狀地獄（應改用提前 return）
- [ ] 錯誤處理是否完整（無空 catch）
- [ ] 有無 hardcoded values / console.log

---

## Phase 1.5：Over-Engineering 掃描（可選）

> ⏭ **跳過本 Phase**：滿足以下任一條件即跳過，直接進入 Phase 2
> - 使用者未提到「精簡」、「過度設計」、「可以刪什麼」、「太複雜了」、「lazyengineer」
> - 審查範圍為 hotfix / 微小變更（< 20 行）

只問一件事：**這段程式碼裡有什麼是不需要存在的？**（原 `lazyengineer-review` skill，2026-08-25 內聯）

```
[ ] 逐段套五個 tag，每筆輸出格式：L行號: [tag] 描述。替換方案。
[ ] 最終輸出：net: -N lines possible
```

| tag | 意義 | 輸出方向 |
|-----|------|---------|
| `delete:` | 死程式碼 / 從未被呼叫的功能 | 直接刪 |
| `stdlib:` | 自己手寫了標準庫已提供的東西 | 換用 stdlib |
| `native:` | 依賴或自訂碼重複了平台原生功能 | 換用平台能力 |
| `yagni:` | 只有一個實作的抽象、只有一個呼叫者的 wrapper | 拍平或刪除 |
| `shrink:` | 相同邏輯可以更少行達成 | 重寫更短 |

**範例**：`L34: yagni: UserRepository 只有一個實作。直接用 class，刪 interface。`

**不標記**：smoke test 與基本 assertion、使用者明確要求的功能、安全相關驗證、已有 `TODO` 或
`lazyengineer: skip` 註明取捨的地方。這四類標了只會製造雜訊。

**建議實作時同步套決策梯**（原 `lazyengineer` skill 六關，寫 code 前依序自問）：
① 這需要存在嗎（YAGNI）→ ② stdlib 有嗎 → ③ 平台原生有嗎 → ④ 現有依賴能做嗎 →
⑤ 一行能搞定嗎 → ⑥ 才輪到寫最小程式碼。

此 phase 輸出**不影響**後續 Phase 2-5 的安全 / 測試審查——過度設計是品質問題，不是正確性問題。

---

## Phase 2：安全審查

> ⏭ **跳過本 Phase**：滿足以下任一條件即跳過，直接進入 Phase 3
> - 審查範圍只有文件檔（.md / .txt / .json 靜態設定）
> - 審查範圍只有測試檔案（*.test.* / *.spec.*）
> - 使用者明確說「只看邏輯可讀性，跳過安全審查」
>
> 🚫 **CRITICAL GATE**：若發現 CRITICAL 安全問題
> → 詢問「發現 CRITICAL 安全問題，是否繼續？(y 繼續記錄 / n 停止並輸出問題清單）」

依專案類型選清單：

```
前端專案 → ~/Agent_skill/skills/engineering/security-review/references/frontend.md
後端專案 → ~/Agent_skill/skills/engineering/security-review/references/backend.md
全端專案 → 兩者都執行
```

---

## Phase 3：測試覆蓋審查

> ⏭ **跳過本 Phase**：滿足以下任一條件即跳過，直接進入 Phase 4
> - 審查範圍本身就是測試檔案
> - 純 refactor，無新增/修改公開 API 或業務邏輯
> - 使用者明確說「不需要測試覆蓋意見」

依據 `rules/testing.md`：

- [ ] 新增功能是否有對應測試
- [ ] 是否涵蓋 happy path + error case
- [ ] 有無測試邊界條件（null、空陣列、極大值）
- [ ] 若無測試 → 標記 MEDIUM，建議補測試範圍

---

## Phase 4：Git / PR 格式審查（有 PR 時）

> ⏭ **跳過本 Phase**：滿足以下任一條件即跳過，直接進入 Phase 5
> - 審查範圍為貼上的程式碼片段（非 git diff，無 PR 脈絡）
> - 使用者未提及 PR / commit / 分支合併
> - 使用者明確說「只看程式碼邏輯」

依據 `rules/git.md`：

- [ ] commit message 是否清楚描述 why
- [ ] PR 是否過大（建議單次 PR < 400 行）
- [ ] 有無不應進入 PR 的檔案（.env、log、dist）

---

## Phase 5：交叉驗證（冷啟動）

依 `cli-delegate.md` 模式 C 執行。**鐵律：reviewer 不得看到 Phase 1–4 的初步報告**（避免錨定偏誤），只收原始碼與審查維度；codex 不可用時強制走模式 C 的 Claude Subagent Fallback，不得跳過。

### Step 1：codex 冷啟動獨立審查

```bash
# codex 依 cli-delegate.md 前置確認偵測
# Bash tool timeout 建議 570000 ms

# 範圍為 git diff
git diff HEAD | ~/Agent_skill/bin/codex-ro.sh --stdin "審查這個 diff，僅回報問題，不提供修改方案。

審查維度：邏輯漏洞、邊界條件缺失、安全風險、測試缺口
每個問題格式：
[嚴重度] 位置：描述 → 潛在影響

嚴重度：CRITICAL / HIGH / MEDIUM / LOW
無問題時輸出：「未發現問題」
繁體中文。"

# 範圍為特定檔案：改用 cat [filepath] | codex ...（prompt 同上）
```

### Step 2：Claude 比對兩份獨立發現

收到結果後，與 Phase 1–4 的初步報告逐條比對：

- **雙方一致** → 信心提升，直接納入最終報告
- **codex 獨有** → 讀實際程式碼逐條查證（流程照 `tech-lead-mode.md` Phase 4），CONFIRMED 才納入，REJECTED 記一句原因
- **Claude 獨有** → 保留並在報告中標注「來源：Claude 單方發現」
- **結論相左** → 列入最終報告的 ⚖️ 爭議項目區塊，說明最終採用誰的判斷與原因

---

## 最終輸出：統一審查報告

```
## Code Review 報告
專案類型：[TypeScript / React / Python / ...]
審查範圍：[git diff / 檔案名稱]
交叉驗證：Claude 初審 + codex 冷啟動複審 ✅（codex 不可用時：Claude Subagent Fallback ⚠️）

### 🔴 CRITICAL
- [位置] 問題描述 → 潛在影響
  來源：[Claude / codex / 雙方確認]

### 🟠 HIGH
- [位置] 問題描述 → 潛在影響
  來源：[Claude / codex / 雙方確認]

### 🟡 MEDIUM
- [位置] 問題描述 → 建議
  來源：[Claude / codex / 雙方確認]

### 🟢 LOW / 建議
- [位置] 可選改善項目

### ✅ 通過項目
- 無發現問題的審查面向

### ⚖️ 爭議項目（Claude 與 codex 意見不同）
- [問題] Claude：[觀點] vs codex：[觀點]
  → 最終採用：[誰的判斷，原因]

---
結論：[可合併 / 建議修改後合併 / 需要大幅修改]
```

---

## 分工原則

| 角色 | 負責 |
|------|------|
| Orchestrator（本 skill）| 流程控制、phase 排序、最終裁決 |
| `security-review` 的 backend 清單 | 後端安全深度審查（Phase 2）|
| `security-review` 的 frontend 清單 | 前端安全深度審查（Phase 2）|
| `cli-delegate` 模式 C | 冷啟動獨立交叉驗證，只收原始碼不收初步報告（Phase 5）|
| 各 rules | 各 phase 審查標準基準 |

---

## ✅ 正確做法 / ❌ 常見錯誤

```
✅ 先確認審查維度（邏輯 / 安全 / 測試 / PR 格式）再開始，不一次全掃
✅ 每個問題標明嚴重度 CRITICAL / HIGH / MEDIUM / LOW 與具體位置
✅ 邏輯 bug 和 style 建議分開列，不放在同一嚴重度層級
✅ 看修改後對現有程式碼的影響（regression risk），不只看新增的部分

❌ 把命名格式、indent 等 style 問題列為 HIGH（應為 LOW 或 suggestion）
❌ 只說「這裡有問題」，沒有說明根因與潛在影響
❌ 沒有說明根因就直接建議修法（應先確認問題再討論修法）
❌ 只看當前 diff，沒有確認修改是否破壞現有行為
```
