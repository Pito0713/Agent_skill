# 計畫書：讓 skill 文件裡的指令可以單獨照抄執行

> 狀態：執行中（2026-12-24，使用者選定）
> 分支：`fix/skill-standalone-commands`
> 對照基準：commit `ddb2cf7`

## 1. 問題

harness 每次呼叫 shell 都是新的程序：前一段指令設的變數不會留下，工作目錄也會回到使用者當下的專案。
skill 文件卻把一件事拆成好幾段，後段依賴前段的變數或目錄。照抄就會失敗，而且有些是無聲失敗。

修改前共 48 處：

| 類型 | 數量 | 位置（`ddb2cf7` 的行號） |
|------|------|------|
| 變數沒在同一段設定 | 14 | `skills/learning/mentor-{invest,neuro,science,tech}/SKILL.md:17`、`skills/learning/_shared/mentor-protocol.md:68`、`skills/productivity/knowledge-search/SKILL.md:39,68,69,84,86`、`skills/productivity/obsidian-save/SKILL.md:127,187,219,225` |
| 路徑只在本 repo 根目錄有效 | 6 | `skills/investing/tw-stock-tracker/SKILL.md:51`、`skills/investing/tw-market-rotation/SKILL.md:43`、`skills/lifestyle/cooking-flow/SKILL.md:91,136`、`skills/convert-skill/SKILL.md:104,105` |
| 執行自己的 script 前沒切目錄 | 28 | `skills/investing/tw-stock-tracker/SKILL.md` 11 段共 25 條、`skills/lifestyle/cooking-flow/SKILL.md:105-107` |

最嚴重的是 `knowledge-search`：分段執行時 vault 變數是空的，`knowledge-grep.sh` 只搜 repo 的 `knowledge/`，
回 exit 1，skill 就告訴使用者「查無記錄」。

原有測試沒抓到，因為 `bin/test-vault-env.sh` 把兩段指令接在同一個 shell 裡執行。

## 2. 完成標準

1. `python3 bin/validate-skill-index.py` 會擋下這三類寫法；拿 `ddb2cf7` 的 `skills/` 測，必須報 48 處。
2. 現在的 `skills/` 報 0 處。
3. 用 71 篇筆記的標題搜尋，`knowledge-search` 前 5 筆找得到的從 0 篇變 51 篇（筆記增加後總數會變）。
4. 4 份 mentor 的 Phase 0 指令看得到的筆記從 0 篇變 40 篇（同上）。
5. 所有既有測試通過，沒有刪除任何測試。

## 3. 步驟

每批做完先跑該批的驗證，結果與預期不同就停（見第 5 節）。

### 第 1 批：`knowledge-search` 自己讀 vault 設定

1. `bin/knowledge-grep.sh` 的 `resolve_roots`：呼叫端沒傳 `OBSIDIAN_VAULT_PATH` 時，自己執行同目錄的 `vault-env.sh`。
   `--source vault` 缺設定 → 印設定步驟、exit 2；`--source both` 缺設定 → 提醒並只搜 `knowledge/`。
2. `skills/productivity/knowledge-search/SKILL.md`：刪掉設變數的前置指令；搜尋與讀片段各改成一條可單獨執行的指令。
3. `bin/test-knowledge-grep.sh`：用 `AGENT_SKILL_ENV_FILE` 隔離真實 `.env`，新增「沒傳變數」的案例。
4. `bin/test-vault-env.sh`：改成在新的 shell 單獨執行 SKILL.md 的搜尋指令。

驗證：

```bash
cd ~/Agent_skill && bash bin/test-knowledge-grep.sh | tail -1 && bash bin/test-vault-env.sh | tail -1
```

預期：兩行都是 `0 failed`。

### 第 2 批：mentor 與 `obsidian-save` 的 vault 路徑

1. 4 份 `skills/learning/mentor-*/SKILL.md` 與 `skills/learning/_shared/mentor-protocol.md`，把
   `ls "$OBSIDIAN_VAULT_PATH/knowledge/<領域>"/*.md` 改成
   `ls "$(~/Agent_skill/bin/vault-env.sh --optional)"/knowledge/<領域>/*.md`。
2. `skills/productivity/obsidian-save/SKILL.md`：用到 `$VAULT_PATH` 的 4 段，第一行各加
   `VAULT_PATH=$(~/Agent_skill/bin/vault-env.sh) || exit 1`。
3. `bin/test-vault-env.sh`：在新的 shell 逐段執行上述指令，vault 用暫存目錄。
4. `hooks/pre-commit-audit.sh` 的 `TEST_MAP`：改到 mentor 時也跑 `test-vault-env.sh`。

驗證：

```bash
cd ~/Agent_skill && bash bin/test-vault-env.sh | tail -1
for d in invest neuro science tech; do zsh -c 'ls "$(~/Agent_skill/bin/vault-env.sh --optional)"/knowledge/'$d'/*.md | wc -l'; done
```

預期：第一行 `0 failed`；後面四行都大於 0。

### 第 3 批：執行目錄

1. `skills/investing/tw-stock-tracker/SKILL.md`：每段執行 script 的指令，第一行都是
   `cd ~/Agent_skill/skills/investing/tw-stock-tracker/scripts`。
2. `skills/investing/tw-market-rotation/SKILL.md`、`skills/lifestyle/cooking-flow/SKILL.md`：同樣改成
   `cd ~/Agent_skill/skills/<分類>/<skill>/scripts`，cooking-flow 的換算那段補上這一行。
3. `skills/convert-skill/SKILL.md` Step 5：搬檔前先 `cd ~/Agent_skill`；validator 改用完整路徑。

驗證：

```bash
cd ~/Agent_skill && grep -rnE '^cd skills/' skills --include='SKILL.md' | wc -l
```

預期：`0`。

### 第 4 批：把規則變成檢查

1. 新增 `bin/skill_snippet_checks.py`，由 `bin/validate-skill-index.py` 呼叫；pre-commit 與 `skill-health` 已經在跑它。
2. 新增 `bin/test_skill_snippet_checks.py`，用修改前的真實寫法當案例，並接上 `TEST_MAP`。
3. `bin/test-validate-skill-index.sh` 加一個整合案例。
4. pre-commit 的錯誤訊息補上這類錯誤的修法。
5. `skills/convert-skill/SKILL.md` 的品質確認清單加一條，寫 ADR-042 與 README v5.14。

驗證：

```bash
cd ~/Agent_skill && python3 bin/test_skill_snippet_checks.py 2>&1 | tail -1 && python3 bin/validate-skill-index.py | head -1
old=$(mktemp -d) && git archive ddb2cf7 skills | tar -x -C "$old" && python3 bin/validate-skill-index.py --repo "$old" | grep -c '^FAIL'
```

預期：`OK`、`PASS: 31 indexed skill packages are valid`、`48`。

## 4. 不做的事

- 不改任何 skill 的觸發詞、描述、流程、輸出格式。
- 不改 `skills/engineering/query-codemap/`：凍結到 2027-01-31（`governance/TODO.md`）。它的維護指令要在本 repo 執行。
- 不改 `skills/investing/tw-stock-tracker/references/preregistration-*.md`：那是登錄當時的紀錄。
- 不處理檔名寫錯（如 `cli-delegate.md`）與互相矛盾的指示，那是另一個方案。
- 不執行股票類 script：會連外抓資料並寫入正式資料庫。
- 不碰 `governance/`、三份索引檔、`rules/`；不 push。

## 5. 停下回報的條件

- 開工時 `git status --short` 列出本計畫要改的檔案。
- 任一既有測試失敗，而原因不是本計畫預期的改動。
- 檢查在 `ddb2cf7` 報的數量不是 48，或在修改後不是 0。
- 需要改到第 4 節列出的檔案才做得下去。

## 6. 回滾

每批一個 commit，互不依賴的部分可單獨 `git revert <commit>`。
第 4 批的檢查依賴前三批：要還原前三批任何一批，先還原第 4 批，否則 pre-commit 會擋。

## 7. 結果

（各批完成後填入）
