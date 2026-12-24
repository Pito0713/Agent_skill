# 計畫書：讓 skill 文件裡的指令可以單獨照抄執行

> 狀態：已完成（2026-12-24，使用者選定）
> 分支：`fix/skill-standalone-commands`
> 對照基準：commit `ddb2cf7`

## 1. 問題

harness 每次呼叫 shell 都是新的程序：前一段指令設的變數不會留下，工作目錄也會回到使用者當下的專案。
skill 文件卻把一件事拆成好幾段，後段依賴前段的變數或目錄。照抄就會失敗，而且有些是無聲失敗。

修改前共 49 處：

| 類型 | 數量 | 位置（`ddb2cf7` 的行號） |
|------|------|------|
| 變數沒在同一段設定 | 14 | `skills/learning/mentor-{invest,neuro,science,tech}/SKILL.md:17`、`skills/learning/_shared/mentor-protocol.md:68`、`skills/productivity/knowledge-search/SKILL.md:39,68,69,84,86`、`skills/productivity/obsidian-save/SKILL.md:127,187,219,225` |
| 路徑只在本 repo 根目錄有效 | 6 | `skills/investing/tw-stock-tracker/SKILL.md:51`、`skills/investing/tw-market-rotation/SKILL.md:43`、`skills/lifestyle/cooking-flow/SKILL.md:91,136`、`skills/convert-skill/SKILL.md:104,105` |
| 執行自己的 script 前沒切目錄 | 29 | `skills/investing/tw-stock-tracker/SKILL.md` 11 段共 26 條、`skills/lifestyle/cooking-flow/SKILL.md:105-107` |

> 開工時盤點為 48 處。檢查寫好後多報 1 處：`tw-stock-tracker/SKILL.md:158` 前面只有相對路徑的 `cd ../../…`，
> 盤點腳本誤當成已切目錄。查證後確認是真的錯誤，總數改為 49。

最嚴重的是 `knowledge-search`：分段執行時 vault 變數是空的，`knowledge-grep.sh` 只搜 repo 的 `knowledge/`，
回 exit 1，照流程就會告訴使用者「查無記錄」。

原有測試沒抓到，因為 `bin/test-vault-env.sh` 把兩段指令接在同一個 shell 裡執行。

## 2. 完成標準

1. `python3 bin/validate-skill-index.py` 會擋下這三類寫法；拿 `ddb2cf7` 的 `skills/` 測，必須報 49 處。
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
   目錄會切換，所以 cooking-flow 的 JSON 參數註明要用完整路徑。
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
4. pre-commit 與體檢 A1 的錯誤訊息補上這類錯誤的修法，否則會指引讀者去改索引。
5. `skills/convert-skill/SKILL.md` 的品質確認清單加一條，寫 ADR-042 與 README v5.14。

驗證：

```bash
cd ~/Agent_skill && python3 bin/test_skill_snippet_checks.py 2>&1 | tail -1 && python3 bin/validate-skill-index.py | head -1
old=$(mktemp -d) && git archive ddb2cf7 skills | tar -x -C "$old" && python3 bin/validate-skill-index.py --repo "$old" | grep -c '^FAIL'
```

預期：`OK`、`PASS: 31 indexed skill packages are valid`、`49`。

`plans/skill-stale-instructions.md` 之後多了兩條檢查，同一指令改報 `84`：本方案的 49 加上新增的 35。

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
- 檢查在 `ddb2cf7` 報的數量不是 49，或在修改後不是 0。
- 需要改到第 4 節列出的檔案才做得下去。

## 6. 回滾

每批一個 commit，用 `git revert <commit>` 還原。後來的方案改過同一批檔案，要先還原它們：
codex 審查後的修正 → `plans/skill-stale-instructions.md` → `plans/skill-usage-ledger.md` → 本方案。
只還原本方案會衝突（2026-12-25 實測）。以下是 2026-12-24 在複製的 repo 實測本方案內部的順序：

- 第 4 批可單獨還原。要還原前三批，先還原第 4 批，否則 pre-commit 會擋下舊寫法。
- 第 2、3 批可各自單獨還原；還原第 1 批前要先還原第 2 批，否則 `bin/test-vault-env.sh` 會衝突。
- 依 4 → 3 → 2 → 1 全部還原後，與 `ddb2cf7` 沒有差異。

## 7. 結果

| 指標 | 修改前 | 修改後 |
|------|------|------|
| 用 71 篇筆記的標題搜尋，前 5 筆找得到 | 0 篇 | 51 篇 |
| 4 份 mentor 看得到的既有筆記 | 0 篇 | 40 篇 |
| 從別的資料夾執行 36 條 script 指令，找得到檔案 | 0 條 | 36 條 |
| 檢查報出的問題 | 49 處 | 0 處 |

其餘 20 篇在修改前手動傳入 vault 路徑時也找不到，是搜尋規則的限制，不在本計畫範圍。

## 8. 量測劇本

改了 `bin/knowledge-grep.sh`、`bin/vault-env.sh`，或任何 skill 文件裡的指令時照做。

1. 改之前先跑下面三項，記下數字。
2. 改完再跑一次。

文件裡的指令能不能單獨執行：

```bash
python3 ~/Agent_skill/bin/validate-skill-index.py | head -1
```

mentor 看得到幾篇筆記：

```bash
for d in invest neuro science tech; do ls "$(~/Agent_skill/bin/vault-env.sh)"/knowledge/$d/*.md | wc -l; done
```

用每篇筆記標題裡最長的兩個詞去搜，該篇有沒有在前 5 筆（只印總數，不印標題）：

```bash
python3 - <<'PY'
import os, re, subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

BIN = Path.home() / "Agent_skill/bin"
vault = Path(subprocess.run([BIN / "vault-env.sh"], capture_output=True, text=True, check=True).stdout.strip())
env = {k: v for k, v in os.environ.items() if k != "OBSIDIAN_VAULT_PATH"}  # 新的 shell 沒有這個變數

def is_found(note):
    words = [w for w in re.split(r"[-_\s,，、（）()]+", note.stem[11:]) if len(w) >= 2]
    if not words:
        return None
    command = [BIN / "knowledge-grep.sh", "--source", "both", "--top", "5", *sorted(words, key=len, reverse=True)[:2]]
    return str(note) in subprocess.run(command, capture_output=True, text=True, env=env).stdout.splitlines()

notes = [p for p in vault.rglob("*.md") if re.match(r"\d{4}-\d\d-\d\d-", p.name)]
with ThreadPoolExecutor(8) as pool:
    results = [r for r in pool.map(is_found, notes) if r is not None]
print(sum(results), "/", len(results))
PY
```

完成標準：

- 第一項是 `PASS`。
- 第二項四行都大於 0。
- 第三項的比例不低於修改前。是 0 就代表 vault 沒讀到，不是沒有筆記。
- 新增測試時，先在修改前的版本跑到失敗，才算有效；一次只在新的 shell 跑一段指令，不補變數。
