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
| 網路搜尋 | codex 模式 A（`cli-delegate`）或本 harness 的搜尋 subagent | 異質模型 + 不佔主對話 |
| 大量批次改檔（可劃分獨立寫入範圍）| 全工具 subagent + 隔離（§2） | 隔離、可整批驗收 |
| 長 log / 大檔分析 | codex 模式 B 或全工具 subagent | 讀取量大 |
| 對抗式審查 | codex 模式 C，不可用時冷啟動 subagent | 異質性、獨立性 |

主對話**保留**：需求理解、切工單、仲裁 review 發現、close gate、與使用者的所有溝通。

**沒有 subagent 機制時**（或當前 harness 額度更划算時）：開一個**獨立的低成本 session**（照 §5 選該 harness 的便宜 model），把 `delegation-templates.md` 對應模板整包貼入當開場 prompt，回報照 §4 合約。效果等同 subagent，差別只是要人工把結論帶回主 session。

---

## 2. Harness 適配表（先認環境，再查表，不憑印象）

本制度倉庫被三個 harness 讀取：Claude Code、Codex、Antigravity（CLI 名 `agy`）。**委派參數沒有通用語法**：派工前先確認自己所在的 harness，只用下方對應欄的參數；表中沒有你的 harness → 以當前工具 schema 為準找等價能力，**禁止照抄其他 harness 的參數名**（會直接 Validation Error）。

| 能力 | Claude Code<br>（2026-12-25 官方文件） | Codex<br>（2026-12-25 官方文件） | Antigravity / agy<br>（2026-07-04 session 回報；模型兩列為 2026-12-25 本機 CLI 實測） |
|------|------|------|------|
| 唯讀搜尋型 subagent | `subagent_type: "Explore"`（廣度 quick / medium / very thorough） | 內建 `explorer`；它沒有自己的唯讀沙箱，prompt 仍要寫「只讀不寫」 | `TypeName: "research"`（參數名未經本端驗證） |
| 全工具 subagent | `subagent_type: "general-purpose"` | 以當次工具提供的名額與執行環境為準，不預設固定數量 | `TypeName: "self"`（繼承當前配置；參數名未經本端驗證） |
| 規劃型 subagent | `subagent_type: "Plan"` | 無專用型，用 worker + 唯讀指示 | 無對應，用 `self` + 明確唯讀指示 |
| 改 code 的隔離 | `isolation: "worktree"`（一律加） | 先確認是否共用 workspace。共用時劃分互斥寫入範圍，重疊修改改為串行或分開 worktree | `Workspace: "branch"`（隔離）或 `"share"`（共享）（未驗證） |
| 逐次指定 model | 可：`model: haiku / sonnet / opus / fable`；不指定就沿用主對話的模型 | 預設繼承主模型與 effort。只有明確要求且工具允許才覆寫，依 schema 檢查 `fork_turns` 等限制 | CLI 啟動時 `agy --model` 可指定；**工具 payload 塞 `model` 欄位會 Validation Error** |
| effort / thinking | 可：Agent tool 的 `effort` 參數（`low` / `medium` / `high` / `xhigh` / `max`）；依工具說明，只在使用者或制度文件明確要求時才設（何時提高見 §6），否則沿用預設 | 依 `/model` 與客戶端支援設定 `model_reasoning_effort`，用途見 §5 | 檔位寫在 model 名稱最後（如 `gemini-helium-high`），選 model 即選檔位 |

**派發後的等待紀律（所有 harness 通用）**：背景委派派出後**不要輪詢**——不要空轉 loop、不要用無意義的工具呼叫「原地等」。Claude Code 背景 subagent 完成會自動通知（必要時用 Monitor / ScheduleWakeup 設長間隔 fallback）；Antigravity 派發後直接結束回合交還控制權，或用 `/schedule` 設 TimerCondition；Codex 平行子代理由主對話彙整。

**注意**：skill 的 `references/`（例如 `security-review` 的審查清單）是**給主對話讀、或放進全工具 subagent prompt 的內容**，不是任何 harness 的 subagent 類型，**不要**填進類型參數（會報錯）。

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

## 5. 模型選擇表（三 harness 各自的級別）

2026-12-25 依官方文件與本機模型清單核對：Claude [選模指南](https://platform.claude.com/docs/en/about-claude/models/choosing-a-model)、[Subagents](https://code.claude.com/docs/en/sub-agents)；Codex [Models](https://learn.chatgpt.com/docs/models)、[Subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents)；agy [Models](https://antigravity.google/docs/models)。數據與取捨見 ADR-048。

**只寫家族名，不寫版本號**，換版時本表就不用改（寫了版本號，`bin/validate-skill-index.py` 會報錯）。Claude 的別名自動指向現行版本；Codex 與 agy 從當下的清單選該家族版本最新的一個（Codex 看 `/model`，agy 執行 `agy models`）。

| 角色 | 用在 | Claude Code | Codex | Antigravity / agy |
|------|------|------|------|------|
| 機械工 | 做法明確、可重複：收集檔案清單、檢查連結、格式轉換、抽取分類、批次套用已知 pattern | `haiku` | Luna（effort 從 `high` 開始） | Helium 或 Hydrogen |
| 工作馬（工單預設） | 範圍與驗收條件寫得清楚：實作、原因已知的 bug、調查、資料分析、文件 | `sonnet` | Sol | Helium 或 Hydrogen |
| 複雜推理 | 跨模組設計、大型重構、根因不明的 debug、模糊需求拆解、獨立審查 | `opus` | Astra（`high` 或 `xhigh`） | Neon 或 Carbon（付費方案才有） |
| 最高階仲裁 | 複雜推理級開到高 effort 仍做不到的工作 | `fable`（先問使用者） | Astra `max`（先問使用者） | 沒有，改派其他 harness |

- Claude Code 不指定 `model` 就沿用主對話的模型，所以機械工與工作馬級的工作要明寫，否則照主對話的單價計費。
- 獨立審查放在複雜推理級：主對話能剔除 reviewer 的誤報，補不回它漏掉的問題（官方找缺陷的實測見 ADR-048）。
- `fable` 依方案可能不含在訂閱額度內，另外扣點數；`claude -p` 這類非互動執行會直接扣，不會先問（[官方](https://code.claude.com/docs/en/model-config)）。
- Codex 的實際預設是使用者 `~/.codex/config.toml` 的模型與 effort（2026-12-25 為 Astra、`high`，屬複雜推理級）。子代理預設繼承，官方也建議從與主模型相同的設定開始，所以 Codex 委派的成本按複雜推理級估。要改用工作馬或機械工級須經使用者核准。
- Codex 要處理超長 context 時，在 `config.toml` 設 `model_context_window`（Astra 與 Sol 上限都是 872,000），不預設使用。
- Astra 快速初稿可用 `low`，一般推理可用 `medium`。需要並行或長時間迭代時可分別選用 Ultra 或 [Persistent](https://learn.chatgpt.com/docs/long-running-work)，不自動切換高用量模式；官方說多數工作不需要 `max` 或 Ultra。
- agy 能選的模型隨方案變動，2026-12-25 本機帳號只有 Helium 與 Hydrogen。額度用完就改派其他 harness。

---

## 6. 升降級路徑

- 先分辨失敗的原因（[官方判準](https://claude.com/resources/articles/claude-model-and-effort-level-in-claude-code)）：資訊齊全、也認真做了仍然錯，升一級模型；漏讀檔、沒跑測試或半途停下，同一級把 effort 提高一檔重派；指令或 context 不清楚，先補清楚，不升級。機械工級不分原因，錯一次就改派工作馬（`judgment-rubrics.md` R1）。
- 有新證據或可驗證的替代方案，先在授權範圍內換路。能力不足時，附失敗軌跡升至可用的下一級。
- 沒有可行路徑、需要授權或產品決策時，先問使用者並繼續獨立部分。最高階額度由使用者決定。

各級對應的模型查 §5 表格自己所在 harness 那一欄。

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
| Antigravity / agy | 一般實作；第二意見來源 | 模型是 Gemini 家族，與另兩家不同；額度分開計。**2026-08-17 起不再是 cli-delegate 的委派目標**（ADR-021），唯讀委派一律走 codex |

規則：
- **同一件事不要兩個 harness 同時做**（衝突覆寫風險，見 lessons 2026-07-03）。動手前 `git status`，交接走 `~/.agent-sessions/<專案>/latest.md`。
- 對抗式審查的 reviewer 盡量選**與 executor 不同的模型家族**（例：Claude 寫的 code 讓 Codex 審），盲點不重疊。
- 一個 harness 額度見底 → 把任務連同交辦包移到另一家，不硬撐。

---

## 9. 誠實標註

- 拆解、驗證、多樣本評審補得了執行品質；**品味與模糊題補不了**（產品方向、命名美感、寫作風格）→ 升級模型、外部第二意見、或明說做不到，見 `judgment-rubrics.md`。
- 外部 CLI 的 review 幻覺率不低（agy 與 codex 皆然，見 cli-delegate），發現一律逐條查證後才採信，查證流程見 `tech-lead-mode` Phase 4。
- **未確認事項**（查不到就標，不編造）：agy 的 `TypeName` / `Workspace` 參數名（來自 agy session 回報，本端無法驗證）；agy 付費 credit 換算比例；Claude 的請求被安全機制改用其他模型時，訂閱方案怎麼扣額度（API 的算法[官方有寫](https://platform.claude.com/docs/en/build-with-claude/refusals-and-fallback/pricing)）→ 到對應平台 usage 頁實測後回填本檔。
