# 計畫書：改掉 skill 文件裡矛盾或過時的指示

> 狀態：已完成（2026-12-24，使用者選定方案 3）
> 分支：`fix/skill-contradictions`
> 對照基準：commit `3ecf674`，下面的行號都以它為準

## 1. 問題

| 問題 | 位置 | 實測影響 |
|------|------|----------|
| 不委派 codex 時，要模型憑既有知識回答，違反先查證規則（ADR-041） | `skills/engineering/cli-delegate/SKILL.md:34,80` | 未測，只能確認文字矛盾 |
| 掃描專案前先用 `find ./src … \| xargs cat` 匯出程式碼 | `skills/engineering/debug-flow/SKILL.md:58`、`skills/productivity/onboarding/SKILL.md:51` | 本機 9 個專案有 8 個送出 0 bytes（沒有 `./src`，或語言不在清單裡），剩下 1 個一次送出 261,437 bytes |
| 算程式碼規模時只認 ts、py、go，又把沒進 git 的檔案（如 `node_modules`）算進去 | `skills/productivity/onboarding/SKILL.md:34` | 9 個專案有 2 個超過 5,000 行卻被當成小專案，另有 2 個的行數多算約 27 倍與 80 倍 |
| 對 agy 的說法前後矛盾；審查者早已改成 codex，文字仍寫 agy | `skills/engineering/tech-lead-mode/SKILL.md:105` 與 `:237,254`；`:120` 與 `:132,238` | 未測，只能確認文字矛盾 |
| 沒提到開工要先讀的交接檔 | `skills/productivity/smart-init/SKILL.md:17` | 過去 8 次使用都有讀，因為全域規則已經要求；補上是為了說明一致 |
| 轉換範例違反自己的規則 | `skills/convert-skill/SKILL.md:141-145` 與 `:87` | 未測，只能確認文字矛盾 |
| 引用不存在的檔案（例：`cli-delegate.md`，實際是 `cli-delegate/SKILL.md`） | 8 份 skill、共 32 處 | 查過 9,927 次工具呼叫，沒有模型真的去開；改掉是為了不誤導 |

掃描那一步不是「會失敗」，而是不需要：用一個自製的小專案測試，舊寫法送出 0 bytes，codex 仍然答對，
因為它在唯讀 sandbox 裡會自己讀檔。`cli-delegate` 模式 B 本來就建議這種寫法。

## 2. 完成標準

1. 新增的兩條檢查在修改前報出 35 處（檔名 32、檔案清單 3），修改後 0 處。
2. 第 3 節每一批的驗證指令，輸出與「預期」相同。
3. 既有測試全部通過，沒有刪除或放寬任何一條。
4. 開場固定成本不變（25,885 bytes），`bash bin/token-budget.sh --strict` 的 exit code 是 0。

## 3. 步驟

每批做完先跑該批的驗證，結果與預期不同就停（見第 5 節）。改到的 `SKILL.md` 一併把 `last_updated` 改成當天。

### 第 1 批：掃描專案與計算規模的指令

1. `skills/engineering/debug-flow/SKILL.md:55-62`：刪掉 `find … | xargs cat |` 與 `--stdin`，改成
   `~/Agent_skill/bin/codex-ro.sh "在這個專案的程式碼裡，定位以下問題的可能來源，…"`，其餘 prompt 不變。
2. `skills/productivity/onboarding/SKILL.md:48-61`：同樣改成
   `~/Agent_skill/bin/codex-ro.sh "閱讀這個專案的程式碼，分析整體架構，…"`，其餘 prompt 不變。
3. `skills/productivity/onboarding/SKILL.md:34` 換成不挑語言、只算 git 追蹤檔案的寫法：
   `git grep -cI '' -- ':!*.md' ':!*.json' ':!*.lock' ':!*lock.yaml' | awk -F: '{n += $NF} END {print n+0}'`
4. `bin/skill_snippet_checks.py` 新增 `split_file_lists`：`find … | xargs`（沒加 `-0`）與沒加引號的 `$(find …)`
   會把含空格的檔名拆開，報錯。測試加在 `bin/test_skill_snippet_checks.py`。

驗證：

```bash
cd ~/Agent_skill && grep -rnE 'find .*xargs|\$\(find|\./src -name' skills --include='*.md' | wc -l; python3 bin/test_skill_snippet_checks.py 2>&1 | tail -1
```

預期：`0`，然後 `OK`。

### 第 2 批：引用不存在的檔案

1. `bin/skill_snippet_checks.py` 新增 `missing_skill_files`：文件寫到 `<skill 名稱>.md`，而同一個資料夾沒有這個檔案就報錯。
   前面帶路徑的（`docs/handoff.md`）不算。測試加在同一個測試檔。
2. 把 32 處的 `.md` 去掉，只留 skill 名稱。涉及 `skills/engineering/` 的 `code-review`、`coding-workflow-ref`、`debug-flow`、
   `deploy-prep`、`new-feature`、`tech-lead-mode`，以及 `skills/design/ui-design-flow`、`skills/productivity/onboarding`。

驗證：

```bash
cd ~/Agent_skill && python3 bin/validate-skill-index.py >/dev/null && echo 通過; python3 bin/test_skill_snippet_checks.py 2>&1 | tail -1
```

預期：`通過`，然後 `OK`。

### 第 3 批：互相矛盾的說法

1. `skills/engineering/cli-delegate/SKILL.md:34,80`：不委派或找不到 codex 時，網路搜尋改用自己的搜尋工具查證並附來源，
   查不到就標「未查證」；大檔掃描改為直接讀取。版本改為 2.1。
2. `skills/engineering/tech-lead-mode/SKILL.md`：`:132`、`:238` 的審查者改成 codex；`:237` 改成 agy 可直接派工；
   `:254` 改成「發現 `excludeTools` 又被設定就自行解鎖」是錯誤做法，與 `:109` 一致。
3. `skills/productivity/smart-init/SKILL.md:17`：先讀 `~/.agent-sessions/<專案>/latest.md`，再讀 `memory/project-context.md`。
4. `skills/convert-skill/SKILL.md:141-145`：範例的 description 改成「一句話定位 + 觸發：觸發詞」。

驗證：

```bash
cd ~/Agent_skill && grep -rnE '以現有知識(處理|回答)|需臨時授權|agy 不可用|agy 或 Claude Subagent|放寬後忘記還原|觸發場景：' skills --include='*.md' | wc -l; grep -c 'agent-sessions/<專案>/latest.md' skills/productivity/smart-init/SKILL.md
```

預期：`0`，然後 `1`。

### 第 4 批：文件

`memory/project-context.md` 新增 ADR-044，README 補 v5.16，本檔填入第 8 節的實測結果。

## 4. 不做的事

- 不改 `governance/`：那裡有 7 處同樣寫成 `cli-delegate.md` 這類檔名，要改須先問使用者。
- 不改 README 的 10 處同類寫法（其中 3 處是歷史紀錄）。
- 不改任何 skill 的描述與觸發詞，不改 `skills/index.json`、`skills/llms.txt` 與常駐檔。
- 不改 codex、agy 的設定，不改 `smart-init` 的輸出格式。
- 不改 `skills/learning/_shared/mentor-protocol.md:57` 的 `ls … | xargs -I{}`：它一行處理一個檔名，空格不受影響。

## 5. 停下條件

符合任一項就停下回報，不要自行變通：

- 修改前，兩條檢查報出的數量不是 32 與 3。
- 需要刪除或放寬既有測試，或需要修改第 4 節列出的檔案。
- 開場固定成本改變。

## 6. 回滾

先還原 codex 審查後的修正，它改過同一批檔案（`plans/skill-codex-review.md` 第 4 節）。
再由新到舊復原：第 4 批文件、第 3 批 `eb4c5c7`、第 2 批 `6d3e1bc`、第 1 批 `ef296ec`。

```bash
cd ~/Agent_skill
DOCS=$(git log --format=%h -1 --grep '^docs(skills): ADR-044')
git revert --no-edit "$DOCS" eb4c5c7 6d3e1bc ef296ec
```

## 7. 劇本：量測掃描與規模指令

**什麼時候用**：要在 skill 文件裡放「掃描整個專案」或「計算規模」的指令之前。先在幾個語言不同的真實專案上跑，
不要只在本 repo 試。只讀檔，不修改專案。

```bash
check_project() (
  cd "$1" || exit 1
  sent=$(find ./src \( -name '*.ts' -o -name '*.tsx' -o -name '*.py' \) -print0 2>/dev/null | xargs -0 cat 2>/dev/null | wc -c)
  lines=$(git grep -cI '' -- ':!*.md' ':!*.json' ':!*.lock' ':!*lock.yaml' | awk -F: '{n += $NF} END {print n+0}')
  code=$(git ls-files -z | grep -zE '\.(ts|tsx|js|jsx|mjs|py|go|swift|sh|rb|java|kt|rs|c|h|cpp|cs|php|vue|sql|css|html)$' | xargs -0 cat 2>/dev/null | wc -l)
  echo "舊掃描送出 $((sent)) bytes｜新規模 $((lines)) 行｜程式碼副檔名合計 $((code)) 行"
)
for project in ~/Agent_skill; do check_project "$project"; done   # 換成要量的專案路徑，可列多個
```

**完成標準**：

- 至少量 5 個專案，涵蓋 3 種以上語言。
- 「新規模」與「程式碼副檔名合計」相差 2% 以內；沒有程式碼的專案兩者都接近 0。

## 8. 實測結果

| 指標 | 修改前 | 修改後 |
|------|--------|--------|
| 新檢查報出的問題 | 35 處（檔名 32、檔案清單 3） | 0 處 |
| 第 3 批驗證指令找到的矛盾說法 | 7 處 | 0 處 |
| 掃描指令送出 0 bytes 的專案 | 9 個中有 8 個 | 不再匯出，由 codex 自己讀 |
| 超過 5,000 行卻被當成小專案 | 9 個中有 2 個 | 0 個 |
| 規模指令的誤差（與程式碼副檔名合計相比） | 最多 80 倍，或算成 0 | 2% 以內 |
| 開場固定成本 | 25,885 bytes | 25,885 bytes |

- 新的兩段掃描指令都在自製的小專案實跑過，codex 讀得到檔名含空格的 Swift 檔，也找出預先放進去的錯誤。
- 舊的除錯掃描指令在同一個專案也答對了，所以這項改動省下的是無用的步驟，不是修正錯誤答案。
- 只改文字、沒有實測模型是否照做的：不委派時自己查證、agy 的派工說明、`smart-init`、`convert-skill` 的範例。

比方案原文多做的：

- `onboarding` 的規模指令、`tech-lead-mode` 把審查者寫成 agy 的 2 處，是核對依據時才發現的，屬於同一類問題。
- `tech-lead-mode` 有 3 處寫 `Mode C`，在 `cli-delegate` 裡查不到，改成該檔用的「模式 C」。
- 兩條檢查與測試（`bin/` 2 個檔）。方案原文只寫改文字，這是為了避免同樣的問題再出現。
