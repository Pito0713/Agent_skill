# AI Agent Skill Project

**三個 AI coding harness 的共用制度正本**（v5.0 起）：Claude Code / Codex / Antigravity（agy）各持一份薄索引，經 symlink 指向本 repo——任何規則只有一個 source of truth。

包含 rules、skills、governance 制度層、memory。
支援 Orchestrator 模式：單一入口協調多個 skills，完成完整開發流程。

```
                         ~/Agent_skill（唯一正本）
        rules/  skills/<category>/<name>/SKILL.md  governance/
                                  │
                  ┌───────────────┼───────────────┐
             setup-claude     setup-codex     setup-agy      ← bin/ 各 harness adapter
                  │               │               │            共用 lib-skill-farm.sh
   ~/.claude/CLAUDE.md   ~/.codex/AGENTS.md   ~/.gemini/GEMINI.md   ← 全域薄索引
   ~/.claude/skills/*    ~/.codex/skills/*                          ← 單層 skill link farm
      （Claude Code）        （Codex）         （Antigravity）
```

`setup.sh` / `inject.sh` 是總入口，實作在 `bin/{setup,inject}-<harness>.sh`，
共用核心 `bin/lib-skill-farm.sh`。兩者皆為**兩階段全有全無**：先跑完所有 harness 的
preflight，全數通過才進 install，任一失敗即零寫入中止（ADR-013）。

---

## 目錄結構

```
.
├── CLAUDE.md                          # Claude Code 索引（本 repo 內自動讀取）
├── CLAUDE.global.md                   # Claude Code 全域極薄指標（symlink 到 ~/.claude/CLAUDE.md）
├── AGENTS.md                          # Codex 索引（symlink 到 ~/.codex/AGENTS.md，全域生效）
├── GEMINI.md                          # Antigravity/agy 索引（symlink 到 ~/.gemini/GEMINI.md，全域生效）
├── setup.sh                           # 全域接線總入口（串接 bin/setup-<harness>.sh）
├── inject.sh                          # 下游注入總入口（串接 bin/inject-<harness>.sh）
│
├── bin/                               # 接線實作（ADR-013：一份共用核心 + 各 harness 薄 adapter）
│   ├── lib-skill-farm.sh              # 共用核心：讀 index / preflight / 建 farm / 清孤兒
│   ├── setup-claude.sh                # Claude 全域：skill farm + rules/governance entry + CLAUDE.md
│   ├── setup-codex.sh                 # Codex 全域：skill farm + AGENTS.md
│   ├── setup-agy.sh                   # agy 全域：GEMINI.md
│   ├── inject-claude.sh               # 下游 .claude/skills + CLAUDE.md managed block（含 @ 常駐）
│   ├── inject-codex.sh                # 下游 .codex/skills + AGENTS.md managed block
│   ├── validate-skill-index.py        # index / llms.txt / package / adapter 四方一致性
│   ├── skill_snippet_checks.py        # 上一項的指令檢查：文件裡每段指令都能單獨執行
│   ├── gen-skill-frontmatter.py       # 由 index.json 生成各 SKILL.md 的 frontmatter description
│   ├── install-git-hooks.sh           # 在下游安裝指向 hooks/ 正本的 git hook wrapper
│   ├── scan-downstream.sh             # 唯讀掃描下游：斷掉的連結、`# @` 假註解、失效 hook、開場載入量
│   ├── downstream_checks.py           # 上一項的內容檢查
│   ├── freshness-guard.py             # 提問時的 hook（三 harness）：外部事實先查再答
│   ├── unverified-claim-guard.py      # Stop hook（Claude）：講了外部事實卻沒查，要求補查一次
│   ├── idle-session-guard.py          # hook：對話閒置滿 24 小時提醒重開（只提醒不攔截）
│   ├── skill-health.sh                # 體檢：A 層（排程、零 token）；--with-review 加 B 層（手動，/skill-health）
│   ├── skill-usage.py                 # Skill 使用統計掃描器（唯讀，ADR-018）
│   ├── lib_skill_usage.py             # 上一項的 transcript 抽取
│   ├── lib_skill_tally.py             # 判斷每筆紀錄能證明什麼，並彙總
│   ├── skill_ledger.py                # 記下每份 skill 的最後使用日（體檢 A13 執行，存 repo 外，ADR-043）
│   ├── token-budget.sh                # 制度層 token 成本量測入口（計劃書目標 A）
│   ├── token_budget_spec.py           # 量測規格唯一實作（§1.1）
│   ├── token_budget_report.py         # 三類成本報表 / baseline / delta 比對
│   ├── token_budget_render.py         # 報表呈現層
│   ├── test-*.sh                      # 上述工具的自我測試
│   └── migrate-downstream-paths.sh    # 舊下游 @ 路徑一次性遷移（預設 dry-run）
├── hooks/                             # git hook 正本（下游以 exec wrapper 指向這裡）
│   └── pre-commit-audit.sh            # 個人絕對路徑洩漏 lint（security.md 條文下沉，L2）
├── .claudeignore                      # Claude 工具掃描排除清單
│
├── governance/                        # 制度層（v4.5）：調度守則、判斷 rubrics、派工模板、維護協議
│   ├── harness-diagnosis.md           # 診斷依據（為什麼這樣設計）
│   ├── model-orchestration.md         # 模型調度守則（依規模委派、派工三件套、升降級）
│   ├── judgment-rubrics.md            # 判斷力外化（R1-R8，附正反例）
│   ├── delegation-templates.md        # 五種任務型態派工模板
│   ├── maintenance-protocol.md        # 制度檔修改權限分級（🟢🟡🔴）
│   ├── lessons.md                     # 踩坑教訓日誌（append-only）
│   └── letter-to-future-sessions.md   # 交接與退化預防
│
├── rules/                             # Coding 規範（自動偵測載入）
│   ├── coding-standards.md            # 通用規範（常駐）
│   ├── security.md                    # 安全規範 OWASP（常駐）
│   ├── frontend-security.md           # 前端資安：XSS / CSP / CORS / PII（按需）
│   ├── typescript.md                  # TypeScript strict 規範（自動偵測）
│   ├── react.md                       # React functional component 規範（自動偵測）
│   ├── nextjs.md                      # Next.js App Router 規範（自動偵測）
│   ├── python.md                      # Python 3.11+ 規範（自動偵測）
│   ├── testing.md                     # 測試規範（自動偵測）
│   └── git.md                         # Git workflow / commit 規範（自動偵測）
│
├── skills/                            # 工作流程 skills
│   ├── index.json                     # Machine-readable coverage 正本
│   ├── llms.txt                       # 自然語言 triggers / description
│   ├── convert-skill/SKILL.md         # GitHub → 標準格式轉換 SOP（無分類，top-level package）
│   ├── unknown-matrix-navigation/SKILL.md  # 未知矩陣判斷程序（無分類，top-level package）
│   ├── governance -> ../governance    # symlink：讓 farm 能把制度層掛成 skill entry
│   ├── rules -> ../rules              # symlink：同上
│   ├── _inbox/                        # convert-skill 的收件匣（平時為空，git 不追蹤空目錄）
│   ├── engineering/<name>/SKILL.md    # 工程與品質 workflow packages
│   ├── design/<name>/SKILL.md         # UI/UX 規劃 packages
│   ├── productivity/<name>/SKILL.md   # 交接與知識工作 packages
│   ├── learning/<name>/SKILL.md       # 學習與 mentor packages
│   │   └── _shared/mentor-protocol.md # 四個 mentor-* 的共用協定正本（非 package，執行時不載入）
│   ├── investing/<name>/SKILL.md      # 投資分析 packages
│   └── lifestyle/<name>/SKILL.md      # 生活與廚藝 packages（cooking-flow）
│
├── sources/
│   └── registry.md                    # GitHub skill 來源登記清單
│
├── knowledge/                         # RAG 知識庫（knowledge-search --source knowledge 的來源）
│   ├── README.md                      # 新增知識檔案的格式規範
│   └── engineering/ security/ workflow/
│
├── plans/                             # 制度改造計劃書與量測基準
│   ├── token-budget-optimization.md   # token 成本優化計劃書（目標 A–D'）
│   ├── skill-usage-and-self-correction.md
│   └── baselines/                     # token-budget 量測 baseline 快照（JSON）
│
└── memory/
    ├── project-context.md             # 架構決策歷史（ADR）
    └── handoff-*.md                   # 歷次收工交接文件
```

---

## 快速開始

### 1. Clone 並執行 Setup

```bash
git clone https://github.com/Pito0713/Agent_skill.git
cd Agent_skill
bash setup.sh
```

`setup.sh` 是總入口，依序呼叫 `bin/setup-{claude,codex,agy}.sh`。**兩階段全有全無**：
先跑完三個 harness 的 preflight，全數通過才進 install；任一 preflight 失敗就零寫入中止，
不會留下「Claude 接好了、agy 沒接」的半接線狀態。可用
`AGENT_SKILL_HOME=/tmp/test-home bash setup.sh` 做隔離 dry-run，也可單獨執行某個 harness
（`bash bin/setup-codex.sh`）。

| Symlink | 供誰讀 | 由誰建 |
|---------|--------|--------|
| `~/.claude/skills/<name> → repo/skills/<category>/<name>` | Claude Code 單層 native discovery | `setup-claude.sh` |
| `~/.claude/skills/rules → repo/rules` | Claude `@~/.claude/skills/rules/*.md` 常駐路徑 | `setup-claude.sh` |
| `~/.claude/skills/governance → repo/governance` | Claude 舊路徑相容 | `setup-claude.sh` |
| `~/.claude/governance → repo/governance` | Claude Code（制度層）| `setup-claude.sh` |
| `~/.claude/CLAUDE.md → repo/CLAUDE.global.md` | Claude Code 全域（未 inject 的專案也有極薄路由）| `setup-claude.sh` |
| `~/.codex/skills/<name> → repo/skills/<category>/<name>` | Codex 單層 native discovery；保留 `.system` 與第三方 entries | `setup-codex.sh` |
| `~/.codex/AGENTS.md → repo/AGENTS.md` | Codex 全域 | `setup-codex.sh` |
| `~/.gemini/GEMINI.md → repo/GEMINI.md` | Antigravity（agy）全域 | `setup-agy.sh` |

> `rules` / `governance` 兩條**只掛在 Claude**：`@` 常駐語法只認 `~/.claude/skills/` 前綴，
> Codex / agy 走絕對路徑讀正本，不需要。這是拆分後 harness 差異各自收斂的實例。

---

### 2. 在目標專案注入 Claude / Codex adapters

進入你要開發的專案目錄，執行 inject.sh：

```bash
cd ~/my-project
bash ~/Agent_skill/inject.sh
```

`inject.sh` 同樣是總入口，兩階段呼叫 `bin/inject-{claude,codex}.sh`（agy 無下游 adapter，
只吃全域 GEMINI.md）。會在 `.claude/skills` 與 `.codex/skills` 建立單層 per-skill link farm，
並在 `CLAUDE.md`、`AGENTS.md` 最上方維護帶 marker 的薄區塊。既有內容保留；
若任一同名 entry 已被其他內容占用，腳本會在寫入前停止；非同名第三方內容保留。

**常駐載入**：Claude 的 managed block 含兩行 `@` 常駐（`rules/coding-standards.md`、
`rules/security.md`），安全底線不靠模型自覺。Codex 沒有 `@` 語法且 AGENTS.md 受 `project_doc_max_bytes`（預設 32 KiB）限制，
只能寫成「開工必讀」的文字要求——**兩者強制力不對等**，已知取捨見 ADR-013。

**舊專案遷移**：v5.x 之前注入的專案，其 `@~/.claude/skills/<category>/<name>.md` 路徑在
package 化之後全部失效，且 Claude Code 對不存在的 `@` 路徑靜默略過。用
`bash bin/migrate-downstream-paths.sh <專案路徑>`（預設 dry-run，加 `--apply` 寫入）改寫。

所有 indexed skill 都採 `category/name/SKILL.md` package。`skills/index.json`
是 machine-readable coverage 正本；`skills/llms.txt` 保留自然語言觸發說明，
`bin/validate-skill-index.py` 負責防止兩者 coverage 漂移。

`.codex/hooks.json` 不分發到下游：目前 hook 契約未穩定，避免覆蓋專案設定。

「先查再答」的 hook 掛在使用者層，換機器時要手動加回：

| 工具 | 設定檔 | 事件 → 腳本 |
|------|--------|------------|
| Claude Code | `~/.claude/settings.json` | `UserPromptSubmit` → `freshness-guard.py`；`Stop` → `unverified-claim-guard.py` |
| Codex | `~/.codex/hooks.json` | `UserPromptSubmit` → `freshness-guard.py`；新增或修改後要在 `/hooks` 信任 |
| agy | `~/.gemini/config/hooks.json` | `PreInvocation` → `freshness-guard.py` |

`~/.agents/skills` 視為 legacy discovery root，本流程不讀寫或刪除。

---

### 2b. 既有專案遷移（v5.1 之前注入過的專案）

skill package 化之後，link farm 是**扁平**的（沒有 `engineering/` 這層），舊的
`@~/.claude/skills/<category>/<name>.md` 全部失效。**Claude Code 對不存在的 `@` 路徑
靜默略過**——不修就是無聲失去常駐規範，不會有任何錯誤訊息。

`rules/*.md` 與 `governance/*.md` 不受影響（`setup-claude.sh` 掛回 farm entry 後自動復活），
需要改寫的是其餘 category 的引用，含**被 `#` 註解掉的按需載入項**（隨時可能被啟用）。

**先確認這個專案需不需要遷移：**

```bash
grep -nE '@~/\.claude/skills/(engineering|productivity|learning|design|investing)/' <專案路徑>/CLAUDE.md
```

有輸出就需要遷移。完整三步（照順序）：

```bash
P=~/your-project

# 1. 改寫路徑：先看 dry-run，確認 diff 後才 --apply
bash ~/Agent_skill/bin/migrate-downstream-paths.sh $P
bash ~/Agent_skill/bin/migrate-downstream-paths.sh $P --apply

# 2. 擋掉 adapter symlink 進 git（已有規則的可跳過）
grep -q '.claude/skills' $P/.gitignore 2>/dev/null || printf '\n.claude/skills/\n.codex/skills/\n' >> $P/.gitignore

# 3. 注入新的 managed block 與 adapter
cd $P && bash ~/Agent_skill/inject.sh
```

> ⚠️ 三步都要跑。只跑步驟 3 的話 managed block 會就位，但舊路徑仍然全斷——
> `inject.sh` 只維護 marker 內的區塊，marker 外的既有內容一律原樣保留。

**驗證**（每一行都該是 `OK`，含註解掉的按需項）：

```bash
cd $P
while read -r l; do p="${l#*@\~/.claude/skills/}"; test -e ~/.claude/skills/$p && echo "OK   $l" || echo "斷鏈 $l"; done < <(grep -E '^#? ?@~/\.claude/skills/' CLAUDE.md)
git status --short   # 不該出現 .claude/skills/... 一大串
```

確認無誤後刪掉備份：`rm $P/CLAUDE.md.pre-migrate.bak`

遷移後 `coding-standards` / `security` 會各出現兩次（managed block 一次、舊常駐區塊
一次）。重複 `@` 只是多載入一次，無害；想乾淨可以把舊區塊那兩行刪掉，讓安全底線
只由 managed block 負責。

**回退單一專案**：

```bash
cd $P
mv CLAUDE.md.pre-migrate.bak CLAUDE.md   # 已刪備份則用 git checkout CLAUDE.md
rm -rf .claude/skills .codex/skills       # 只是 symlink farm，不影響實體檔案
```

---

### 3. 更新 Skills

```bash
cd Agent_skill
git pull
```

Symlink 指向原始檔，`git pull` 後**立即生效**，不需重新執行 setup。

---

### 4. 安裝 codex CLI

本專案使用 `codex` 進行 AI 分工協作（網路搜尋 / 大檔掃描 / 交叉驗證），
委派協定見 `skills/engineering/cli-delegate/SKILL.md`：

```bash
# 安裝（擇一）
npm i -g @openai/codex
brew install codex

# 驗證
codex --version
```

> **委派一律唯讀**：`codex exec -s read-only`，網路搜尋另加 `-c tools.web_search=true`。
> 2026-08-17 起委派層由 agy 換成 codex（ADR-021）；agy 仍是第三個 harness，
> 只是不再作為 cli-delegate 的委派目標。

---

### 5. 新增 GitHub Skill（可選）

參考 `sources/registry.md` 登記來源，再依照 `skills/convert-skill/SKILL.md` 流程轉換格式。

---

## Orchestrator 架構

本專案採用 **Orchestrator Skill** 模式：一個入口 skill 協調多個 skills / agents，完成端到端流程。

```
使用者說出觸發詞
      ↓
Orchestrator Skill（入口）
      ↓
Phase 0 → Phase 1 ──→ Phase N
   ↓          ↓     ↑       ↓
rules      agents  ⏭      codex 交叉驗證
載入       委派   跳過條件   最終輸出
              ↓
           🚫 CRITICAL GATE
         （發現嚴重問題 → 停止）
```

每個 Phase 開頭皆標注 **⏭ 跳過條件**，滿足條件時自動略過該 phase，避免不必要的 token 消耗。安全相關 Phase 額外設有 **🚫 CRITICAL GATE**，發現 CRITICAL 問題時強制詢問是否繼續。

### 可用 Orchestrators

| Orchestrator | 觸發詞 | 協調資源 |
|------|------|------|
| `new-feature` | 「新增功能」、「實作 X」 | 自帶 references（API 設計、實作要點）、testing-strategy、documentation、codex |
| `code-review` | 「code review」、「PR review」 | security-review 的 backend / frontend 清單、testing、git、codex（Phase 1.5 過度設計掃描已內聯）|
| `debug-flow` | 「bug」、「為什麼錯」、「找不到原因」 | debug、codex 模式B/C（Phase 2 具體舉例已內聯）|
| `deploy-prep` | 「要上線了」、「deploy 前」 | code-review、security-review 清單、testing-strategy 的 E2E 段、version-log、codex |
| `security-review` | 「安全審查」、「OWASP」、「XSS」、「前端安全」 | 自帶三份清單：backend、frontend、owasp（Top 10:2025） |
| `ui-design-flow` | 「規劃 UI」、「設計這個頁面」、「資訊架構」、「wireframe」、「視覺風格」 | 自身三模式 A/B/C + references/design-patterns.md、new-feature 的 references、codex |
| `onboarding` | 「接手專案」、「幫我了解這個 repo」 | codex 模式B、ui-design-flow 模式 A、handoff |

---

## Lazy Engineer 模式

靈感來自 [Ponytail](https://github.com/DietrichGebert/ponytail)，針對本專案重新設計的「最小化實作」規範。

> **v5.10（ADR-025）起不再是獨立 skill**：`lazyengineer` 與 `lazyengineer-review` 兩份
> 使用統計皆為 0，內容已內聯進 `code-review` 的 Phase 1.5，原檔在 git 歷史（ADR-040）。
> 本節保留下方的決策梯與實測數據作為設計依據，觸發方式見「使用方式」。

### 決策梯

每次生成程式碼前，AI 必須依序通過六關：

```
1. 這個需要存在嗎？       → YAGNI
2. stdlib 有提供嗎？      → 用標準庫
3. 平台原生功能有嗎？     → 用內建
4. 現有套件能做嗎？       → 複用依賴
5. 一行能搞定嗎？         → 最小化
6. 才寫最小必要程式碼
```

### 實測 Token 節省（agy 實際測量）

| 任務類型 | 正常模式 | lazyengineer | 節省 |
|---|---|---|---|
| Email 驗證 | 590 行（含測試）/ ~4,500 tokens | 9 行 / ~425 tokens | **↓ 90%** |
| Debounce 函式 | 168 行 / ~1,844 tokens | 89 行 / ~954 tokens | **↓ 48%** |
| 加權平均 | — | — | **↓ 65–70%** |

> Output token 比 input token 貴 3–5 倍，此數字直接反映 API 費用節省。

### 使用方式

```
說出「有沒有過度設計」、「可以刪什麼」、「太複雜了」、「lazyengineer」
→ 觸發 code-review 的 Phase 1.5（過度設計掃描 + 六關決策梯）
```

### 適用場景

| ✅ 適合 | ❌ 不適合 |
|---|---|
| Prototype / MVP | 上線功能（邊界條件要完整）|
| 內部工具 / script | 對外 library（型別需完整）|
| 需求明確的小功能 | 安全敏感功能 |

---

## 常駐 vs 按需 vs 自動偵測

> **v5.2 起下游只剩兩條常駐**：`inject.sh` 的 managed block 只寫入
> `rules/coding-standards.md` 與 `rules/security.md`（安全底線不靠模型自覺），
> 其餘一律改走 native skill discovery——說出觸發詞即可，不需要在 CLAUDE.md 列出。
> 本 repo 自身的 `CLAUDE.md` 另外常駐 `coding-workflow-core`，那是制度倉庫的特例。
>
> Codex 沒有 `@` 語法且 AGENTS.md 受 `project_doc_max_bytes`（預設 32 KiB）限制，只能寫成「開工必讀」的文字要求，
> **強制力弱於 Claude**；agy 同理。此不對等為已知取捨，見 ADR-013。

| 類型 | 內容 | 說明 |
|------|------|------|
| 常駐 | `rules/coding-standards.md` | 語言無關，每次都適用 |
| 常駐 | `rules/security.md` | 安全規範，不可省略 |
| discovery | `skills/engineering/coding-workflow-core/SKILL.md` | Phase 0-4 實作守則（含自動偵測）；本 repo 內為常駐 |
| discovery | `skills/engineering/cli-delegate/SKILL.md` | 搜尋 / 掃大檔 / 交叉驗證時載入（v4.5 起由常駐降級，原因見 governance/harness-diagnosis.md）|
| 自動偵測 | `rules/typescript.md` | tsconfig.json 存在時 |
| 自動偵測 | `rules/react.md` / `nextjs.md` | package.json 含 react / next 時 |
| 自動偵測 | `rules/python.md` | requirements.txt / pyproject.toml 存在時 |
| 自動偵測 | `rules/testing.md` | *.test.* / jest.config.* / pytest.ini 存在時 |
| 自動偵測 | `rules/git.md` | 任務涉及 commit / PR / branch 時 |
| 自動偵測 | `rules/frontend-security.md` | package.json 含 react / vue / next 時 |
| 按需 | `skills/engineering/coding-workflow-ref/SKILL.md` | 查實作模式時 |
| 按需 | `skills/engineering/tech-lead-mode/SKILL.md` | 卡關 / 跨檔案 / 高風險任務容易 scope creep 時（工單化 + executor 委派 + close gate）|
| 按需 | `skills/productivity/knowledge-search/SKILL.md` | 查既有規範或個人筆記時（`--source knowledge` / `vault` / `both`）|

---

## 注入後的 CLAUDE.md 規格

注入區塊的**單一事實來源是 `bin/inject-claude.sh` 的 `MANAGED_BLOCK`**（Codex 側在
`bin/inject-codex.sh`），本節不重複維護完整清單（避免漂移）。結構摘要：

```markdown
<!-- agent-skill:begin -->
## Agent Skill adapter（claude）

@~/.claude/skills/rules/coding-standards.md
@~/.claude/skills/rules/security.md

其餘 skill 優先使用 native discovery；未命中時讀 index.json 再載入 SKILL.md。
<!-- agent-skill:end -->

（marker 之後為專案原有內容，注入時原樣保留）
```

> 只有安全底線兩條走 `@` 常駐，其餘一律 native discovery——說出觸發詞即可，不需要在此列出。
> 重跑 inject 只會替換 marker 內的區塊，marker 外的內容不動。
> `rules/` 與 `governance/` 由 `setup-claude.sh` 掛進 link farm（`~/.claude/skills/rules`、
> `~/.claude/skills/governance`），下游 `@~/.claude/skills/rules/...` 路徑因此有效；
> `~/.claude/governance` 一級 symlink（v4.9）保留，兩條路徑皆可用。

---

## 版本紀錄

| 版本 | 日期 | 主要變更 |
|------|------|---------|
| v1.0 | 2026-06-01 | 初始化專案：rules、skills、agents、hooks 基礎骨架 |
| v1.1 | 2026-06-09 | 修復 pre-commit.sh 語法錯誤；補強 frontend-engineer、python-expert agents |
| v1.2 | 2026-06-09 | 重構 skills 分類（engineering / marketing / productivity）；新增 GitHub skill 收集系統 |
| v1.3 | 2026-06-09 | 新增 smart-init、.claudeignore；拆分 coding-workflow-core / ref；CLAUDE.md 常駐/按需架構 |
| v1.4 | 2026-06-09 | 新增 skills/learning/ 分類；建立 feedback-loop skill；更新 README 與 CLAUDE.md 結構 |
| v1.5 | 2026-06-09 | 新增 skills/design/ 分類；收錄 wireframing、ui-visual-design、information-architecture |
| v1.6 | 2026-06-09 | 新增 concrete-example skill（具體情境舉例 + A/B 方案框架）|
| v1.7 | 2026-06-09 | 移除 hooks/ 目錄（Claude Code 已內建危險指令防護）|
| v1.8 | 2026-06-09 | 新增 setup.sh（一鍵 symlink 到 ~/.claude/skills/）；更新 README 安裝與更新說明 |
| v1.9 | 2026-06-09 | 新增 inject.sh（自動生成或注入 CLAUDE.md 到目標專案）|
| v2.0 | 2026-06-12 | 新增 gemini-assist skill（AI 分工協作：網路搜尋 / 大檔掃描 / 對抗式審查）；設為常駐實驗性載入 |
| v2.1 | 2026-06-15 | 新增 frontend-security rule + auditor agent；coding-workflow-core 加入 Phase 0 自動偵測堆疊 |
| v2.2 | 2026-06-15 | 新增 5 個 Orchestrator skills（code-review / new-feature / debug-flow / deploy-prep / ui-design-flow / onboarding）|
| v2.3 | 2026-06-15 | Gemini CLI → Antigravity CLI（agy）全面遷移；新增 agy 安裝說明；更新 README 架構說明 |
| v2.4 | 2026-06-16 | 為全部 6 個 Orchestrator 加入 Phase 跳過條件（17 條）及 CRITICAL Gate（5 個）；agy 交叉驗證確認設計合理性；預估節省 15–20% token 消耗 |
| v2.5 | 2026-06-17 | 新增 lazyengineer / lazyengineer-review skill（靈感來自 Ponytail）；gemini-assist 加入三層 CLI 偵測（agy → ~/.local/bin/agy → gemini）；code-review 加入 Phase 1.5 over-engineering 掃描；實測節省 65–90% output token |
| v2.6 | 2026-06-20 | 修復三個工程邊界問題：新增 security-review orchestrator 統一安全審查入口；釐清 security-auditor（快速掃描）vs owasp-reviewer（合規報告）職責邊界；切分 testing-strategy（只輸出計畫）vs test-engineer（只負責實作）；修正 CLAUDE.md 雙路徑委派問題 |
| v2.7 | 2026-06-22 | 對標 gsap-skills 架構：新增 skills/llms.txt（25 個 skill 統一索引）；新增多平台 agent 入口（AGENTS.md / GEMINI.md / .github/copilot-instructions.md）；5 個核心 skill 加入 ✅/❌ 對照區塊（debug-flow / code-review / security-review / new-feature / lazyengineer）；CLAUDE.md 快速入口大表精簡為 llms.txt 單行引用 |
| v2.8 | 2026-06-22 | gemini-assist 模式 C 加入 Claude Subagent Fallback：agy 不可用時強制走冷啟動 subagent 審查，交叉驗證不得直接跳過；補充 Subagent prompt 模板與輸出標示規範 |
| v2.9 | 2026-06-23 | gemini-assist 三個模式加入明確 timeout 機制：模式 A agy 90s/Bash 120s、模式 B agy 4m/Bash 270s、模式 C agy 3m/Bash 210s；修正 agy 預設 5m 與 Bash 預設 2m 衝突導致靜默 kill 的問題 |
| v3.0 | 2026-06-24 | 新增 RAG 知識庫（knowledge/）與 rag-search skill；Grep-based 檢索，零外部依賴 |
| v3.1 | 2026-06-25 | 新增跨專案進度追蹤：~/.agent-sessions/ 快照機制、project-dashboard skill、inject.sh 安裝 post-commit hook |
| v3.2 | 2026-06-25 | inject.sh 全面升級（heredoc 修復、prompt_productivity 互動、Python 保留使用者啟用項）；git.md / handoff.md / version-log.md 升常駐；convert-skill.md 四處同步 checklist；version-log 加前置判斷 |
| v3.3 | 2026-06-29 | 新增 Obsidian 整合：obsidian-query（搜尋歷史筆記）+ obsidian-save（寫入知識） |
| v3.4 | 2026-06-30 | VAULT_PATH 改為 .env 讀取（移除 hardcode）；新增 .env.example 範本與 .gitignore；skill 內建 .env 缺失教學，適合公開專案 |
| v3.5 | 2026-06-30 | 新增 academic-mentor skill：學術導師模式，四段結構（機制→文獻→社會影響→深化提問），確定性分級（✅⚠️❓🚫），主動糾正常見迷思，絕不捏造文獻 |
| v3.6 | 2026-06-30 | obsidian-save 新增 academic-mentor 專屬學術模板（Phase 0 自動偵測來源、欄位對應、存入 knowledge/<領域>/ 而非 inbox/）|
| v3.7 | 2026-06-30 | academic-mentor 強化規格：介入確定性上限原則（機制確定性不移轉介入）、解剖範圍聲明規則、期刊改名標注、Checklist 擴充至 12 項 |
| v3.8 | 2026-07-01 | gemini-assist 模式 A 搜尋/格式化分離（agy 只取英文原始資料，Claude 負責翻譯與整合）；全模式 timeout 拉到 Bash 上限：A agy 5m/Bash 360s、B/C agy 9m/Bash 570s |
| v3.9 | 2026-07-01 | 新增 mentor-neuro 神經科學專屬導師：Phase 0 自動讀取 knowledge/neuro/ vault 上下文、六區塊回覆結構（定位聲明→機制鏈→文獻定錨→行為橋接→知識圖譜節點）、神經迷思雷達（7 條）、確定性三鐵律（fMRI≠因果 / 動物跨物種降級 / 機制不移轉介入）|
| v4.0 | 2026-07-01 | 新增 mentor-society 社會科學專屬導師：確定性天花板 ⚠️（觀察性研究為主流）、七區塊結構（研究方法盤點→競爭解釋框架→脈絡聲明）、社會科學四鐵律（相關≠因果 / 單一文化≠普遍 / 短期≠長期 / 高異質 meta 降級）、社會迷思雷達（7 條）|
| v4.1 | 2026-07-01 | 新增 mentor-science 自然科學專屬導師：定律/理論/模型/假說嚴格區分、第一原理推導鏈、適用範圍與邊界條件聲明、科學三鐵律（模型≠現實 / 自然≠安全 / 相關≠因果）、科學迷思雷達（8 條）、概念層次知識圖譜 |
| v4.2 | 2026-07-02 | 新增 mentor-tech 科技與工程專屬導師：tradeoff 矩陣為核心、技術知識七分類（標準/演算法/benchmark/模式/慣例/趨勢/廠商宣稱）、三鐵律（效能比較附條件 / Best Practice 有時效 / 技術可行≠工程適合）、工程迷思雷達（8 條）、與 coding-workflow 的概念/實作分工界線 |
| v4.3 | 2026-07-02 | 新增 mentor-invest 投資策略專屬導師：行為偏誤掃描優先於策略討論、四鐵律（過去報酬≠未來 / 報酬附風險 / 時間軸改變結論 / 市場預測永遠❓）、7 條行為偏誤表（含 Nobel 研究）、投資迷思雷達（7 條）、跨域連結 neuro/society、個人情境聲明與免責說明 |
| v4.4 | 2026-07-03 | 新增 tech-lead-mode 執行策略 skill：工單化（範圍/禁區/驗收條件）、executor 委派（subagent worktree / agy 臨時授權）、reviewer 發現逐條仲裁、close gate 三選一（CLOSE/REOPEN/ESCALATE）；接線至 coding-workflow-core / new-feature / debug-flow |
| v4.5 | 2026-07-03 | 新增 governance/ 制度層（7 檔）：harness 診斷、模型調度守則、判斷力 rubrics（R1-R5）、派工模板、維護協議、lessons 日誌、給未來 session 的信；CLAUDE.md 精簡為 48 行純路由；gemini-assist 由常駐降為按需；經冷啟動 subagent 對抗審查修正 7 項 |
| v4.6 | 2026-07-04 | 全面功能性 review：修復 rules/ 斷鏈（新增 skills/rules → ../rules symlink，下游 @~/.claude/skills/rules/... 路徑恢復有效）；code-review Phase 5 改冷啟動交叉驗證（對齊 governance 獨立性原則）；5 個 orchestrator 內嵌 agy 指令補 $CLI_CMD 偵測與 timeout；orchestrator Phase 0 偵測表去重複（指向 coding-workflow-core 單一事實來源）；convert-skill 移除 CLAUDE.md 同步項（對齊 maintenance-protocol）；obsidian-save 補專科 mentor 偵測與 tech/invest 目錄；agents frontmatter 過時模型名更新；deploy-prep Phase 6 diff 範圍改 release tag..HEAD；rag-search 補 frontmatter；llms.txt 補 debug 索引與 onboarding/smart-init 歧義樹；README/setup.sh 過時常駐清單同步 |
| v4.7 | 2026-07-04 | governance/ 分發到下游：新增 skills/governance → ../governance 相對 symlink（比照 v4.6 rules/ 模式，零腳本改動）；inject.sh INJECT_BLOCK 加「制度層路由」段（用到才讀，不 @ 常駐）；既有下游專案重跑 inject.sh 即取得路由 |
| v4.8 | 2026-07-04 | harness 適配層：model-orchestration §2 改 Claude Code / Antigravity 雙欄參數適配表（subagent 類型 / 隔離 / model 逐次指定差異）+ 派發後等待紀律；tech-lead-mode Phase 2 標註語法歸屬並附 Antigravity 等價參數；coding-workflow-core Phase 0 改原生唯讀工具優先、shell 降 fallback（避免核准制 harness 開局卡點擊）；ADR-008 |
| v4.9 | 2026-07-06 | governance 分發改一級路徑：setup.sh 直建 `~/.claude/governance` symlink、inject.sh 路由改指 `~/.claude/governance/...`（原 skills/governance 巢狀路徑保留相容）；修復 setup.sh 檢查順序缺陷（實體目錄擋路時半途退出會刪掉 skills symlink 未重建 → 檢查全部前置）；ADR-007 修訂 |
| v5.0 | 2026-07-07 | 三 harness 制度統一（ADR-009）：setup.sh 增建 `~/.codex/AGENTS.md`、`~/.gemini/GEMINI.md` 全域 symlink；AGENTS.md / GEMINI.md 改寫為薄索引（絕對路徑 + harness 專屬區塊）；agy 升級完整 harness（excludeTools 解鎖）；model-orchestration 補 Codex 欄 + 三 harness 型號表 + 跨 harness 分工；maintenance-protocol §6 記憶回寫正本表（交接正本 = ~/.agent-sessions/）+ §7 索引防漂移四查；harness-diagnosis 三家差異診斷 |
| v5.0.1 | 2026-07-07 | agy 對抗審查修正（8 條發現：6 修 / 1 駁回 / 1 已知取捨）：三索引鐵律加「專案規則優先、安全底線不得放寬」；交接檔 `<專案>` 定義與無鎖併發合併規約；§7 補 16KB 大小檢查；lessons 精簡觸發時機 |
| v5.0.2 | 2026-07-07 | Claude 全域載入點補齊：新增 CLAUDE.global.md（18 行極薄指標，不常駐載入），setup.sh 第五條 symlink `~/.claude/CLAUDE.md`——三家全域覆蓋對稱 |
| v5.1 | 2026-07-23 | skill package 化（ADR-012）：38 個 skill 統一 `category/name/SKILL.md`；新增 `skills/index.json` machine coverage 正本與 `bin/validate-skill-index.py`；Claude/Codex 改單層 link farm native discovery |
| v5.2.1 | 2026-07-23 | 遷移腳本改通用 regex（原逐條列舉只覆蓋 5/21 條，漏掉 14 條註解按需項與舊名 `gemini-assist`）+ 改寫後存在性驗證；README 補「2b. 既有專案遷移」完整操作指令與架構圖 |
| v5.2 | 2026-07-23 | 接線腳本按 harness 拆分（ADR-013）：`bin/lib-skill-farm.sh` 共用核心 + `bin/{setup,inject}-<harness>.sh` 薄 adapter，`setup.sh`/`inject.sh` 降為總入口並改**兩階段全有全無**（先全 preflight 再全 install）；修復三缺陷——① `rules`/`governance` 掛回 Claude farm，舊 `@` 常駐路徑不再靜默斷鏈 ② 半接線中間態改零寫入中止 ③ 孤兒 entry 自動清除且 validator 會 FAIL；新增 `bin/migrate-downstream-paths.sh` 遷移舊下游專案；inject 恢復兩條安全底線常駐 |
| v5.3 | 2026-08-04 | 棄用專案退場 + hook 部署漂移修復：`scan-downstream.sh` 已知下游從 7 個收斂為 3 個（4 個棄用專案其中 3 個目錄已不存在），TODO 舊 `@` 路徑遷移項經逐條 resolve 實測後刪除；修復 ADR-016 兩項未落地成果——補裝 4 份 pre-commit wrapper（實際安裝數原為 0，文件卻宣稱 6 份）、刪除 `shopee` 殘留 post-commit hook（ADR-014/015 禁止的 latest.md 自動寫入路徑）；`enforcement-layers.md` 部署清單改附現跑指令 |
| v5.4 | 2026-08-04 | 交接檔納入版本控制（ADR-017／TODO Phase D）：`~/.agent-sessions` git 化並附 README 三紅線（不加 remote／不裝 pre-commit-audit／commit 不掛 hook），`handoff` skill 寫完 latest.md 立刻 commit、標頭新增 `> 寫入者：` 必填欄，`maintenance-protocol §6` 與 `handoff-verifier` 同步；解除五漏洞中的 #3 覆蓋即永久丟失與 #4 無寫入者身分，並發覆蓋（#1/#2/#5）仍待 Phase A–C |
| v5.4.1 | 2026-08-04 | 文件清理：刪除 `memory/project-context.md` 的 17 處通用模板空占位（架構概覽／技術選型／禁止改動／外部依賴／環境設定／版本歷史，制度倉庫永遠不會有內容，卻被連續 4 份 handoff 誤掃成待辦），改寫為一段「為什麼沒有這些欄位 + 不要加回來」；TODO 依自身慣例收掉已完成的 Phase D 細項；`letter-to-future-sessions` 未完成事項同步 |
| v5.5 | 2026-08-07 | 常駐 skill description 瘦身：38 份 SKILL.md 的 frontmatter description 由 11,592 → 4,641 字元（−60%，每 session 常駐約省 5k tokens），刪除的是對選擇無用的內部流程清單（body 全數保留、diff 未動 body），觸發清單改與 `skills/llms.txt` 正本逐字對齊（同步檢查 0 不一致）；`llms.txt` 歧義樹補 E 選項（模糊詞「優化／完善」加入 unknown-matrix-navigation 出口，補既有缺口）；`academic-mentor` 觸發詞排除條款由「神經科學優先 mentor-neuro」擴為「神經／社會／自然／技術科學優先走對應 mentor-*」，修掉與 mentor-society 的路由撞車。驗證：代號化 A/B 冷啟動路由測試（38 能力匿名化、30 句語句、兩個互不知情 subagent）新舊一致 28/30，差異兩處皆非退步 |
| v5.6 | 2026-08-08 | skill 使用統計 Phase 1（ADR-018）：新增唯讀掃描器 `bin/skill-usage.py` + `bin/lib_skill_usage.py`，事後挖 Claude transcript 與 Codex rollout（agy 為 sqlite blob，明示不涵蓋），三指標 `inv`／`read`／`edit` **永不合併**——「讀到」不等於「選用」；workdir 缺失或落在本 repo 內的讀取一律進 `?` 不猜；`skills/index.json` 新增 `lifecycle` 欄，validator 改為只以四個路由欄位與 `llms.txt` 比對。計畫書經 Codex 冷啟動對抗式審查（6 BLOCKER 全採納，2 處駁回記於 §9）。**首版只輸出觀測值，不分層不退場**——實算顯示現有樣本會把半數 skill 含 `deploy-prep`／`security-review` 丟進退場評估 |
| v5.6.1 | 2026-08-16／17 | 新增 lifestyle 分類與 cooking-flow（ADR-021）：開 `skills/lifestyle/` 第六個分類（既有五類都不含非技術的生活類 skill），cooking-flow 為協調器 + 三模式（食譜產生／冰箱反查／週餐規劃），共用同一組 references 與 script 故不拆三個 skill；**數字全部走 `scripts/` 計算**（份量縮放、單位換算、烤溫烤模、採購加總），LLM 只寫敘述與挑菜，職責切分複用 tw-stock-tracker；換算係數正本只放 `scripts/units_table.py`，`references/units.md` 一個係數都不重抄（兩處各抄一份正是靜默漂移的來源）。**同批推翻初版決策：`cli-delegate` 委派層由 agy 全面換成 codex**——安全邊界從設定檔（`excludeTools`）改為逐次旗標 `-s read-only`，Step 2 的 settings.json bootstrap 整段刪除（−38 行），網搜走 `-c tools.web_search=true`（`codex exec` 不吃 `--search`，傳入 exit 2）；範圍限唯讀委派，agy 仍是第三個 harness，tech-lead-mode Path B 不動。另移除 cooking-flow 食安層（使用者取捨，`rules/security.md` 底線未放寬）；frontmatter description 640 → 317 bytes，**選擇壓縮而非申請 waiver**。驗證：validator PASS 39、gen-skill-frontmatter 39/39、pre-commit-audit exit 0，兩支 script 實跑含四條錯誤路徑 |
| v5.6.2 | 2026-08-18 | cooking-flow 模式 A 步驟改五欄表格（步驟／時間／做什麼／✅ 完成訊號／⚠️ 注意）：使用者實測第一份食譜後的回饋——邊做邊看時散文式編號步驟掃視太慢，文末的「關鍵控制點」要等做完才讀到，等於沒作用。**表格逼出一條約束：每格一句話**，`做什麼` 撐不下一句就代表這步該拆成兩步，不准塞長句繞過；散文格式下可以寫三句混過去的步驟，進表格會直接暴露它其實是兩件事。關鍵控制點不再自成一節，火候／順序／時機一律下沉到所屬步驟的 `⚠️` 格，做到那一步才讀得到，只有跨步驟原則留在表格上方 `⚠️ 全程`；`🔺` 標最容易失敗的那一步、整份只標一個，且該列 `⚠️` 必須寫失敗後果不能只寫「小心」。「想調整的話」正式化為「＋ 加分調整」並標明選配區，與必做步驟切乾淨 |
| v5.7 | 2026-08-18 | mentor 共用骨架抽取（ADR-022）：新增 `skills/learning/_shared/mentor-protocol.md` 作為五個 `mentor-*` 的協定正本（Phase 0 vault 讀取／【0. 你已有的節點】／迷思處理格式／知識圖譜節點／末行輸出／共用 Checklist ＋ 五 domain 變數對照表），五份 SKILL.md 各以 12 行內聯摘要取代原本逐字重複的段落。**採內聯而非引用**——引用式要在執行時多讀一份共用檔，省下的體積等額付回，單次呼叫幾乎不省。實測 17,127 → 16,158 tok（−969，每份 −123～−228），**低於規劃預估的 −350～−400／份**，差距來自摘要本身要價約 300 tok（要保住五個 domain 各異的關係詞／箭頭標籤／迷思符號／文獻來源）。本次主要價值是消除五份重複與建立第六個 mentor 的模板，不是省 token；槓桿更大的兩段純冗餘（觸發詞列表、mentor 差異表，估 −1,600）經使用者裁決本次不動，記於該檔 §10。frontmatter description 未動，固定開場成本不變；validator 與 `token-budget --strict` 前後皆 exit 0 |
| v5.8 | 2026-08-21 | mentor SKILL.md 跨 mentor 對照內容全數移出（ADR-023，執行 ADR-022 §10 的未處理項）：動手後發現冗餘是**三段**不是兩段——【角色定位】的「與其他 mentor 的根本差異」維度表與【觸發條件】的「與其他 mentor 的分工」路由表在講同一件事、格式卻不同，加上「直接觸發」關鍵詞列表（正本在常駐 frontmatter `description`）。判準是**「這段在 skill 載入前就被消費完了嗎？」**，是則移出；三段全數命中，合併為 `_shared/mentor-protocol.md` §11.1 路由矩陣 + §11.2 方法論維度矩陣（執行時不載入，維護者視角）。合併後才看得出五張原表比較對象各不相同。保留三處執行時行為：neuro 衝突時詢問樣板、society「兩個 mentor 都需要→先問使用者」、tech 與 coding-workflow 界線；neuro 獨有的優先期刊清單併入【3. 文獻定錨】。實測 55,404 → 50,620 bytes（**−4,784，−8.6%**，約 −1,367 tok），刪 6,577／換上 1,742。**與 v5.7 對照**：同樣消除五份重複，上輪抽骨架只省 −969 tok，本輪省 4.9 倍——差別在這三段是無條件冗餘，不需要換上替代內容。frontmatter 未動，固定開場成本維持 25,766 bytes；validator（PASS 39）與 `token-budget --strict` 皆 exit 0 |
| v5.9 | 2026-08-21 | lessons.md 首次走 maintenance §4 精簡流程（ADR-024）：32 條 / 227 行跨過 30 條門檻，按「反覆踩同一件事」分三群歸納——靜默失效／宣稱≠實際 8 條 → **新增 R6**「部署／接線類改動的完成判準」（沒報錯不是證據、舊路徑仍可 resolve、部署物已重生成、停用要含下游反注入、部署狀態禁止寫成散文）；驗收假訊號 4 條 → **擴充 R2** +4 個 checkbox（真實初始化路徑、攔截器要測陰性案例、斷言錯誤訊息內容、委派看 `git diff --stat` 不看 exit code）；codex 委派 1 條 → `delegation-templates.md` §通用檢查。**關鍵前置：歸納前先查規則有沒有落地處**——codex 那兩條的規則 grep 後確認 `cli-delegate` 與 `delegation-templates` 兩處都沒有，只活在 lessons 裡，因此先補進派工模板再移除。**一條刻意不移**：`07-31 bash 全形標點` 的前半（中文訊息裡 shell 變數寫 `${VAR}`）在 `rules/` 無落地處，移除會讓規則消失，14 → 13 條。lessons 32 → 19 條（157 行，含檔頭「已歸納移除」索引表指向 git 歷史與備份）；judgment-rubrics 102 → 152 行；三檔改動前皆備份至 `governance/backups/*.2026-08-21.bak` |
| v5.10 | 2026-08-25 | 依使用統計停用 7 個 skill、合併 5 個，39 → 28（ADR-025）：`bin/skill-usage.py --days 0`（窗口 3 週）顯示只有 9 個 skill 曾被主動選用（`inv > 0`）、15 個三指標全零，使用者裁決停用 `coding-workflow` / `concrete-example` / `feedback-loop` / `lazyengineer` / `lazyengineer-review` / `mentor-society` / `academic-mentor`，並把 `information-architecture` + `wireframing` + `ui-visual-design` 收成 `ui-design-flow` 三模式（查表移入 `references/design-patterns.md`）、`obsidian-query` + `rag-search` 收成 `knowledge-search`（`--source` 參數）。**「停用」只能是移出索引，加 lifecycle 標記無效**——validator 用 `skills/**/SKILL.md` 與 index 雙向比對（放 `skills/` 內就 FAIL），且 link farm 照 index 建 symlink，標記改變不了可見性；因此檔案搬到 `skills/` 樹外的 `deprecated/`，index 與 llms.txt 各刪一筆，`setup.sh` 的 `prune_orphan_entries` 清掉兩個 farm 共 12 個殘留 entry。委派點一律內聯不留 `deprecated/` 路徑：debug-flow Phase 2 收下具體舉例的格式選擇表與雙方案輸出、code-review Phase 1.5 收下五 tag 表與六關決策梯；學術路由收斂為四個專科 mentor，四個都不匹配→一般回答不硬套 mentor 模式（原 society 的三條方法論限制留在 `_shared/mentor-protocol.md` §11.2 表下）。**實測**：固定開場成本 25,432 → **23,171** bytes（−2,261，−8.9%，佔門檻 84.8% → 77.2%），降幅全來自 description（10,761 → 8,496，−21.0%）；維護 inventory 194,051 → 160,687（−17.2%）；waiver 8 → 6 筆。連帶修掉三處寫死斷言：`test-skill-usage.sh` 的 skill 數與 fixture、`test-token-budget.sh` 的 waiver 清單／`pass` 數／成本字串（換上新 baseline）與越界 padding（`5000` → `30000 - subtotal + 1000`，寫死的 padding 在成本下降後會靜默失效，讓「超標是勸告不是硬牆」永遠測不到）。驗證：validator PASS 28、`token-budget --strict` exit 0、`test-skill-usage.sh` 與 `test-token-budget.sh` 皆 ALL TESTS PASSED、`setup.sh` 重新接線 28 skills。**同批修掉掃描器低估**：`lib_skill_usage.py` 的路徑 regex 字元類不含 `$`，`$HOME/...` 從第二字元起算、抓到的 `HOME/...` 被判為相對路徑而靜默進 unresolved，實測歸戶後 coding-workflow-core read 19→20、cli-delegate 6→7、code-review edit 0→1 |
| v5.11 | 2026-09-30 | 新增 tw-market-rotation（大盤量能＋類股輪動），skills 28 → 29：TWSE MI_INDEX（`type=ALLBUT0999` 一次含類股指數／大盤成交／漲跌家數）＋ BFIAMU 類股成交金額 ＋ t187ap03_L 產業別，算大盤狀態（量能比 × 5 日寬度 → 充足／普通／不足）與類股 RRG 近似象限、成交比重變化；**所有數字走 script，stdlib only，不引入 pandas-ta（一年無正式版）**。openapi `twtazu_od` 實測資料停在 2026-06-05，禁用。母類股（電子工業、化學生技醫療等）排除以免比重重複計算；兩資料源類股命名不一致，以產業代碼為 key。與 tw-stock-tracker 以共用 DB 契約表整合（不互相 import）：predictions 新增 `market_state`／`sector_quadrant`（冪等 migration），`report` 尾端追加分組命中率，**不影響六維評分**——待對帳證明有預測力再議。證據基率：產業動能有學術支持（Moskowitz & Grinblatt 1999），景氣循環輪替偏弱（Stangl et al. 2009），總經本版不納入。驗證：unittest 14＋5 全過、實跑 TWSE 回補 60 交易日（約 7 分鐘，暫存 DB）、tracker 舊版 report 輸出前 24 行逐字不變、validator PASS 29、`token-budget --strict` exit 0 |
| v5.12 | 2026-12-22 | 收到糾正後預設修正根因並接入回歸檢查（ADR-038、039）。新增三個全域入口的同步工具，pre-commit 比對暫存區。下游缺少同步腳本時只略過該項檢查。 |
| v5.13 | 2026-12-23 | 依實際用量瘦身（ADR-040）。下游掃描改查實際載入內容與 hook，修掉 Shopee 開場多載的 77 KB。B 層模型體檢移出排程，改由 `/skill-health` 手動執行。`agents/` 併入使用它的 skill，OWASP 編號更正為 2025 版。刪除 `governance/backups/` 與 `deprecated/`，codemap 凍結到 2027 年 1 月底再決定去留。新增閒置 24 小時提醒。codex 委派搜尋改用即時結果（原本查的是快取索引）。先查再答的提醒納入腳本與估算裡的外部數字，並擴及 Codex 與 agy；Claude Code 另加回答後檢查（ADR-041）。 |
| v5.14 | 2026-12-24 | 修好 skill 文件裡照抄會失敗的指令（ADR-042）。每次呼叫 shell 都是新的程序，文件卻依賴前一段設的變數或目錄，共 49 處。照抄執行時，`knowledge-search` 搜不到 vault 筆記，4 份 mentor 列不出既有筆記。`validate-skill-index.py` 新增檢查，pre-commit 會擋下同類寫法。 |
| v5.15 | 2026-12-24 | 讓 skill 用量紀錄可信（ADR-043）。統計工具會指出讀不到的 Codex 壓縮紀錄，不再顯示成沒用過；使用者輸入的 `/名稱` 另外計算。體檢新增 A13，記下每份 skill 的最後使用日，看得到日期的由 18 份變 26 份。token 估算改用實測的 2.2 bytes/token。 |
| v5.16 | 2026-12-24 | 改掉 skill 裡矛盾或過時的指示（ADR-044）。不委派時改用自己的搜尋工具查證；掃描專案讓 codex 自己讀檔，計算規模不再挑語言（9 個專案有 2 個原本判斷錯）；引用 skill 不再寫成不存在的檔名（32 處）。validator 新增兩條檢查。 |
| v5.17 | 2026-12-25 | 用 codex 交叉驗證 v5.14–v5.16，修正逐條重現過的缺口：一邊的紀錄資料夾不存在時，用量表不再印成 0；台股校準的試算與寫入分成兩段指令；不是 git 專案時 `onboarding` 會說算不出規模，不再當成小專案；指令檢查不再誤擋引號裡的 `$(find …)`。紀錄見 `plans/skill-codex-review.md`。 |
| v5.18 | 2026-12-25 | 觸發詞移到 skill 描述最前面（ADR-045）。Claude Code 的 skill 清單超量時會從描述尾端截，原本先被截掉的正是觸發詞。每份長度不變；實測描述被截的 skill，Haiku 選對的次數由 25/112 變 56/112，沒被截的不變。計畫附兩份劇本：檢查清單有沒有被截、比較兩種描述會選到哪個 skill。 |
| v5.19 | 2026-12-25 | 手動體檢的用量統計改由程式直接輸出，不再經過模型（ADR-046）；README 與 `governance/` 裡 14 處不存在的 skill 檔名改掉，檢查也涵蓋這兩處；縮短 3 份 skill 說明，固定開場成本 25,885 → 25,283 bytes，選用測試沒有變差（ADR-047）。 |
| v5.20 | 2026-12-25 | 模型資料全部更新並對齊官方建議（ADR-048）。規則只寫家族名，不寫版本號，validator 新增一條檢查，換版時不用再改；收集清單用 `haiku`，原因已知的 bug 用 `sonnet`，獨立審查用 `opus`；失敗時先分辨該換模型還是提高 effort。選模測試 Haiku 64/80 → 80/80、Sonnet 39/48 → 48/48。 |
