# 模型調度守則（C）

> 主對話負責判斷與整合；大到會塞滿 context、可拆開的工作才委派，小工作直接做。
> 依據見 `governance/harness-diagnosis.md`。派工 prompt 直接套 `governance/delegation-templates.md`。

---

## 1. 依規模委派

以下工作規模大到會塞滿主對話 context 且能獨立拆分時委派，主對話接收結論與證據，寫入後由主對話驗收 diff。規模小的（讀幾個檔、改一兩檔）直接做：subagent 要重讀 context，小工作的啟動成本會超過收益。

| 工作 | 派給 | 原因 |
|------|------|------|
| 掃整個 repo / 找檔案 / 找符號定義 | 唯讀搜尋型 subagent（§2 查對應參數） | 讀取量大，塞爆主對話 context |
| 大範圍研究 / 理解（跨多個模組、大量檔案） | 全工具 subagent | 同上 |
| 網路搜尋 | codex 模式 A（`cli-delegate.md`）或本 harness 的搜尋 subagent | 異質模型 + 不佔主對話 |
| 大量批次改檔（可劃分獨立寫入範圍）| 全工具 subagent + 隔離（§2） | 隔離、可整批驗收 |
| 長 log / 大檔分析 | codex 模式 B 或全工具 subagent | 讀取量大 |
| 對抗式審查 | codex 模式 C，不可用時冷啟動 subagent | 異質性、獨立性 |

主對話**保留**：需求理解、切工單、仲裁 review 發現、close gate、與使用者的所有溝通。

**沒有 subagent 機制時**（或當前 harness 額度更划算時）：開一個**獨立的低成本 session**（照 §5 選該 harness 的便宜 model），把 `delegation-templates.md` 對應模板整包貼入當開場 prompt，回報照 §4 合約。效果等同 subagent，差別只是要人工把結論帶回主 session。

---

## 2. Harness 適配表（先認環境，再查表，不憑印象）

本制度倉庫被三個 harness 讀取：Claude Code、Codex、Antigravity（CLI 名 `agy`）。**委派參數沒有通用語法**：派工前先確認自己所在的 harness，只用下方對應欄的參數；表中沒有你的 harness → 以當前工具 schema 為準找等價能力，**禁止照抄其他 harness 的參數名**（會直接 Validation Error）。

| 能力 | Claude Code<br>（2026-07-03 實測） | Codex<br>（2026-12-17 官方文件與本機工具） | Antigravity / agy<br>（2026-07-04 session 回報 + 2026-07-07 本機 CLI 實測） |
|------|------|------|------|
| 唯讀搜尋型 subagent | `subagent_type: "Explore"`（廣度 quick / medium / very thorough） | 無專用型：spawn worker agent 並在 prompt 明確寫「只讀不寫」 | `TypeName: "research"`（參數名未經本端驗證） |
| 全工具 subagent | `subagent_type: "general-purpose"` | 以當次工具提供的名額與執行環境為準，不預設固定數量 | `TypeName: "self"`（繼承當前配置；參數名未經本端驗證） |
| 規劃型 subagent | `subagent_type: "Plan"` | 無專用型，用 worker + 唯讀指示 | 無對應，用 `self` + 明確唯讀指示 |
| 改 code 的隔離 | `isolation: "worktree"`（一律加） | 先確認是否共用 workspace。共用時劃分互斥寫入範圍，重疊修改改為串行或分開 worktree | `Workspace: "branch"`（隔離）或 `"share"`（共享）（未驗證） |
| 逐次指定 model | 可：`model: haiku / sonnet / opus / fable` | 預設繼承主模型與 effort。只有明確要求且工具允許才覆寫，依 schema 檢查 `fork_turns` 等限制 | CLI 啟動時 `agy --model` 可指定；**工具 payload 塞 `model` 欄位會 Validation Error** |
| effort / thinking | 可：Agent tool 的 `effort` 參數（`low` / `medium` / `high` / `xhigh` / `max`）；依工具說明，只在使用者或制度文件明確要求時才設，否則沿用預設 | 依 `/model` 與客戶端支援設定 `model_reasoning_effort`，用途見 §5 | model 名稱自帶檔位（如 `Gemini 3.1 Pro (High)`），選 model 即選 thinking 檔 |

**派發後的等待紀律（所有 harness 通用）**：背景委派派出後**不要輪詢**——不要空轉 loop、不要用無意義的工具呼叫「原地等」。Claude Code 背景 subagent 完成會自動通知（必要時用 Monitor / ScheduleWakeup 設長間隔 fallback）；Antigravity 派發後直接結束回合交還控制權，或用 `/schedule` 設 TimerCondition；Codex 平行子代理由主對話彙整。

**注意**：本制度 repo（`~/Agent_skill`）的 `agents/` 目錄下的檔案（api-architect、backend-engineer 等）是**委派用的 prompt 定義檔**，不是任何 harness 的 subagent 類型。用法：把該檔內容放進全工具 subagent 的 prompt，**不要**填進類型參數（會報錯）。

**executor 寫權（比能力更硬的邊界）**：委派前確認 executor 對「它要寫入的路徑」有寫權。`codex exec` 的 sandbox 保護 `.codex/`，`ln` 會 `Operation not permitted`——凡任務要寫某 harness 的自我保護目錄（farm 安裝、接線類），該 harness 不可當 executor，改派 Claude 或由 orchestrator 收口（來源：lessons 2026-07-27）。

**外部 CLI**：agy 可用（PATH：`~/.local/bin/agy`）。gemini CLI 已停服，**任何流程檔看到 gemini CLI 都視為過時內容**。

---

## 3. 派工三件套（缺一不派）

每次委派的 prompt 必須包含，缺任何一件就是還沒準備好派工：

1. **目標與動機**：做什麼 + 為什麼（讓 executor 遇到邊界情況能對齊意圖）
2. **驗收條件**：可客觀驗證的清單（測試通過輸出 / 檔案存在 / grep 命中），禁止「做好做滿」「品質要高」
3. **回報格式**：明確規定回什麼、多長、長產物放哪

---

## 4. 回報合約（subagent / 低成本 session 端）

- 回報以 15 行摘要為原則，附 `檔案:行號` 或來源，保留會改變結論的反證與限制
- 長產物（分析報告、大 diff、清單）寫入檔案，回傳路徑，禁止整份貼回主對話
- 必附：做了什麼 / 證據在哪 / 剩餘風險（哪怕是「無」也要寫）
- 失敗時：貼實際錯誤輸出，不寫「試過了不行」

---

## 5. 模型選擇表（三 harness 各自的實際型號）

Codex 依 2026-12-17 [Models](https://learn.chatgpt.com/docs/models) 與 [Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents) 更新，實際可用選項以當次工具與帳戶為準。Claude 與 agy 沿用 2026-07-07 資料。

| 角色 | 用在 | Claude Code | Codex | Antigravity / agy |
|------|------|------|------|------|
| 機械工 | 格式轉換、批次套用已知 pattern、單檔小修、簡單查找 | `haiku` | `gpt-6-luna` | `Gemini 3.5 Flash`（L/M） |
| 工作馬（預設） | 實作、debug、審查、研究、文件 | `sonnet` | `gpt-6.2-sol` | `Gemini 3.1 Pro (Low)` 或 `Claude Sonnet 4.6 (Thinking)` |
| 複雜推理 | 跨模組設計、根因不明的 debug、模糊需求拆解 | `opus` | `gpt-6.3-astra`（`high` 或 `xhigh`） | `Gemini 3.1 Pro (High)` 或 `Claude Opus 4.6 (Thinking)` |
| 最高階仲裁 | 制度設計、多方衝突裁決 | `fable`（額度稀缺，日常不用） | `gpt-6.3-astra`（`max`，需授權） | `Gemini 3.1 Pro (High)`（agy 池內已是頂） |

- Codex 的實際預設是使用者 `~/.codex/config.toml` 的模型與 effort（2026-12-17 為 `gpt-6.3-astra`、`high`，屬複雜推理級），子代理預設繼承，所以 Codex 委派的成本按複雜推理級估。要改用工作馬或機械工級須經使用者核准。其他 harness 未指定時用工作馬。
- Codex 另有選用設定檔 `~/.codex/astra-large.config.toml`（`gpt-6.3-astra`，context 872K），供超長 context 任務使用；啟用方式以當版 Codex 文件為準，不預設使用。
- Astra 快速初稿可用 `low`，一般推理可用 `medium`。需要並行或長時間迭代時可分別選用 Ultra 或 [Persistent](https://learn.chatgpt.com/docs/long-running-work)，不自動切換高用量模式。
- agy 額度**按 model 分池**（Gemini / Claude 各自獨立）：Gemini 池耗盡時切 Claude 池是合法的橫向移動，不算升級。
- agy 池另有 `GPT-OSS 120B`：僅當作異質第二意見來源，不當工作馬。

---

## 6. 升降級路徑

- 有新證據或可驗證的替代方案，先在授權範圍內換路。能力不足時，附失敗軌跡升至可用的下一級。
- 沒有可行路徑、需要授權或產品決策時，先問使用者並繼續獨立部分。最高階額度由使用者決定。

各級對應的實際型號查 §5 表格自己所在 harness 那一欄。

**失敗軌跡格式**（升級時必附，讓上層不用重新踩坑）：
```
任務：<原始目標一句話>
嘗試 1：做了 <what> → 輸出 <actual> → 錯在 <why>
嘗試 2：做了 <what> → 輸出 <actual> → 錯在 <why>
已排除：<確定不是原因的方向>
```

**降級**：強模型解出 pattern 後（例：確認了修法、寫出了第一個範例），把 pattern 寫成明確指令，允許調整模型時可交由機械工或工作馬批次套用。

**重試判準**：同一假設與方法連續失敗兩次且無新證據，停止該方法。依 `judgment-rubrics.md` R1、R4 評估升級或換路，禁止只更換說法重試。

**harness 差異**：Codex 子代理選模見 §2，主對話可由使用者透過 `/model` 選擇支援的檔位；agy 升級 = 停下，帶失敗軌跡**提示使用者**切換模型後重試——不要自己往工具 payload 塞 `model` 欄位。

---

## 7. 驗證要有客觀證據

| 產出類型 | 驗收方式 | 執行者 |
|---------|---------|--------|
| 寫入的檔案 | 以寫檔工具的回報為準；結果不明（批次腳本寫檔、工具沒回報內容）時才 read-back | 主對話 |
| 程式碼 | 測試實跑 / 實際執行，貼輸出 | 編譯器與測試（客觀）、不是 executor 的口頭保證 |
| 高風險判斷（金流、安全、上線）| 第二意見：codex 模式 C 或冷啟動 subagent | 異質來源 |
| 高價值生成（重要文件、關鍵設計）| 多答案評審：產 2-3 版，冷啟動 reviewer 選優 | 冷啟動 subagent |

原則：**證據要客觀**。subagent 寫的 → 主對話讀 diff 驗（不只讀完工報告）；主對話寫的程式碼 → 以測試輸出為證據，高風險再取第二意見。

---

## 8. 跨 harness 分工（什麼任務放哪個 harness）

三個 harness 共用同一份制度正本（`~/Agent_skill`），但長處不同：

| Harness | 適合 | 原因 |
|---------|------|------|
| Claude Code | 主指揮、制度維護、跨檔複雜實作、需要細粒度委派的任務 | subagent 生態最全（型別 + 逐次指定 model + worktree 隔離）；制度正本的 symlink 分發在此維運 |
| Codex | 跨模組除錯、可獨立平行的調查、長時間驗證 | 依 §2 確認隔離與名額，按 §5 選擇模型與模式 |
| Antigravity / agy | 一般實作；模型池異質時的第二意見來源 | 模型池異質（Gemini + Claude + GPT-OSS），額度與另兩家分開計。**2026-08-17 起不再是 cli-delegate 的委派目標**（ADR-021），唯讀委派一律走 codex |

規則：
- **同一件事不要兩個 harness 同時做**（衝突覆寫風險，見 lessons 2026-07-03）。動手前 `git status`，交接走 `~/.agent-sessions/<專案>/latest.md`。
- 對抗式審查的 reviewer 盡量選**與 executor 不同的模型家族**（例：Claude 寫的 code 讓 agy 的 Gemini 審），盲點不重疊。
- 一個 harness 額度見底 → 把任務連同交辦包移到另一家，不硬撐。

---

## 9. 誠實標註

- 拆解、驗證、多樣本評審補得了執行品質；**品味與模糊題補不了**（產品方向、命名美感、寫作風格）→ 升級模型、外部第二意見、或明說做不到，見 `judgment-rubrics.md`。
- 外部 CLI 的 review 幻覺率不低（agy 與 codex 皆然，見 cli-delegate.md），發現一律逐條查證後才採信，查證流程見 `tech-lead-mode.md` Phase 4。
- **未確認事項**（2026-07-07，查不到就標，不編造）：agy 的 `TypeName` / `Workspace` 參數名（來自 agy session 回報，本端無法驗證）；agy 付費 credit 換算比例；Claude「被導向 Opus 4.8 的請求是否消耗原方案額度」→ 到對應平台 usage 頁實測後回填本檔。
