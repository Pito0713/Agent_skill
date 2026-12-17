# CLAUDE.md — AI Agent Skill Project

> 制度倉庫：管理 AI coding agent 的 rules / skills / agents / memory。
> 本檔只放常駐規則與路由指標。詳細內容在被指向的檔案裡，**用到才讀，讀完就動手**。
> 三 harness 薄索引：CLAUDE.md（本檔）/ AGENTS.md（Codex）/ GEMINI.md（agy），共用本 repo 為唯一正本。

---

## 常駐載入

@rules/coding-standards.md
@rules/security.md
@skills/engineering/coding-workflow-core/SKILL.md

---

## 核心鐵律（每個 session 都適用）

1. **委派要划算才派**：工作大到會塞滿主對話 context、且能拆成獨立部分（掃整個 repo、多路平行研究、網路搜尋、大量批次改檔）時，委派 subagent 或 codex，主對話只進結論；讀幾個檔、改一兩檔這類小工作直接做，因為 subagent 要重讀 context，啟動成本會超過收益。做法見 `governance/model-orchestration.md`。
2. **驗證要有客觀證據**：程式碼用實跑測試（貼輸出）；高風險變更（金流、安全、上線）加第二意見；subagent 的產出由主對話讀 diff 驗收。寫檔工具已回報成功就不必再 read-back，結果不明時才讀回。
3. **不猜意圖**：訊息命中多個 skill 觸發詞，或請求有多種理解且不同理解會導致明顯不同的工作（例如只說「優化」「完善」卻沒指明對象與目標）→ 列出選項問使用者；例行的判斷自己做，回覆時說明採用的理解。判斷樹在 `skills/llms.txt` 末段「歧義處理提示」。
4. **卡住就停**：同一件事重試兩輪仍失敗 → 停下，帶完整失敗軌跡升級模型或問使用者。判準見 `governance/judgment-rubrics.md`。
5. **動 repo 前先 `git status`**：發現非預期變更（可能是其他 session 在動）→ 停下來問使用者，不默默覆蓋。
6. **隨做隨記**：重要架構決策寫入 `memory/project-context.md`（ADR 格式）；踩坑教訓 append 到 `governance/lessons.md`；跨 harness 交接檔 `~/.agent-sessions/<專案>/latest.md` 開工先讀，**只有使用者說出「handoff / 收工 / 交接」才寫**——近似說法（「今天到這」「明天繼續」「總結一下進度」）一律反問確認，完成一段工作 / session 結束 / 剛 commit 完都不觸發；可提醒一次「要 handoff 嗎？」，寫不寫由使用者決定。
7. **專案規則優先，安全底線除外**：目標專案自身的規範與本制度衝突時照專案的做；唯 `rules/security.md` 的安全底線不得被專案放寬——要放寬先問使用者。

---

## 路由表（需要時才讀對應檔案，不要預先全讀）

| 情境 | 讀這份 |
|------|--------|
| 查 skill coverage / package 路徑 | `skills/index.json` |
| 不知道用哪個 skill / 查觸發詞 | `skills/llms.txt` |
| 該載入哪些語言 / 框架 rules | `skills/engineering/coding-workflow-core/SKILL.md` Phase 0（常駐已含，照表偵測）|
| 要委派 subagent / 選 model | `governance/model-orchestration.md` |
| 判斷完成了沒 / 該不該升級 / 方向對不對 / 該不該問人 | `governance/judgment-rubrics.md` |
| 要寫派工 prompt | `governance/delegation-templates.md` |
| 網路搜尋 / 掃大檔 / 交叉驗證（codex）| `skills/engineering/cli-delegate/SKILL.md` |
| 卡關 / 跨檔案 / 高風險 / 易 scope creep 的實作 | `skills/engineering/tech-lead-mode/SKILL.md` |
| 要修改 CLAUDE.md 或 governance/ 制度檔 | `governance/maintenance-protocol.md` |
| 想了解制度設計的原因 | `governance/harness-diagnosis.md` |

---

## 溝通規範

- 繁體中文溝通，技術詞彙保留英文
- **回應深度分級（預設偏簡）**：查事實 / yes-no / 狀態確認 / 小澄清 → 直接答 1–5 句，不用表格與分段標題；實作 / 除錯 / 設計 / review / 跨檔 / 委派 → 完整結構。不確定先簡答 +「要展開嗎？」。使用者說「簡答 / 短」強制簡答、「詳細 / 完整」強制完整
- 指出邏輯漏洞，不為友善而同意
- 涉及數字與風險時先看基率
