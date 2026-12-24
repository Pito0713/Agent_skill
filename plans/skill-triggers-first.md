# 計畫書：觸發詞移到 skill 描述最前面

> 狀態：執行中（2026-12-25，使用者選定方案 4）
> 分支：`feat/skill-triggers-first`
> 對照基準：commit `20cd00e`，下面的行號都以它為準

## 1. 問題

Claude Code 每次開場會列出所有 skill 的名稱與描述。總長超過預算時，它從最少用的 skill 開始縮短描述
（[官方說明](https://code.claude.com/docs/en/skills)）。本 repo 的描述格式是「能力說明 觸發：觸發詞」，
觸發詞在最後面，所以先被切掉的正是模型用來比對的部分。

用不存在的模型開一個隔離專案，可以不花 token 讀到 Claude Code 實際產生的清單。量到的切法：

- 上限以顯示寬度計算，中文字算 2。
- 上限的後半段裡有空白，就切在最後一個空白；沒有空白才硬切。
- 中文描述裡很少空白，而「 觸發：」前面剛好有一個，所以常常整段觸發詞一起消失。

這個規則套回本機的真實紀錄，76 筆截斷全部算得出一模一樣的切點。

| 現況（真實紀錄） | 數字 |
|------|------|
| 2026-12-14 起的清單 | 61 次，其中 46 次有描述被截 |
| 每次被截的份數 | 1 份（38 次）、4 份（2 次）、5 份（6 次） |
| 被截的是哪幾份 | `query-codemap`、`unknown-matrix-navigation`、`ui-design-flow`、`tw-market-rotation`、`knowledge-search` |
| 被截描述裡還看得到的觸發詞 | 164 / 654 |

只有 Claude Code 會受益。Codex CLI 從 0.176.0 起，[預設只列名稱與路徑](https://learn.chatgpt.com/docs/build-skills)，
本機 0.178.0 之後的紀錄也是如此。agy 會不會截斷：未查證。

## 2. 完成標準

1. 同一個隔離專案、同樣的過載程度，5 份被截的 skill 觸發詞由 9/46 變成 46/46。
2. 套回 46 次真實紀錄，看得到的觸發詞由 164/654 變成 654/654。
3. 選用測試通過事先定下的門檻（第 8 節）。
4. `bash bin/token-budget.sh --strict` 的 exit code 是 0，不新增 waiver。
5. 既有測試全部通過，沒有刪除或放寬任何一條。

## 3. 步驟

新格式是 `觸發：<triggers>。 <description>`，句號後面留一個半形空白。空白有作用：上限落在能力說明裡時，
會切在這個空白，觸發詞完整保留。實測更擠的清單（7 份被截）：有空白留下 55/56，沒有空白只留 50/56。

### 第 1 批：改格式並重新產生 31 份描述

程式與產生的檔案要放在同一個 commit，否則 commit hook 會因為兩邊不一致而擋下。

1. 新增 `bin/test_skill_description_format.py`：格式固定、欄位裡不能出現分隔用的字、
   依真實紀錄的上限截斷後觸發詞仍然完整。先確認它在舊格式會失敗。
2. `bin/token_budget_spec.py` 新增 `compose_description(entry)`，格式只在這裡定義一次。
3. `bin/gen-skill-frontmatter.py:40-59` 與 `bin/validate-skill-index.py:24,41-42` 刪掉各自的一份，改用它。
4. `hooks/pre-commit-audit.sh` 的 `TEST_MAP` 加一行，改到上面三支程式就跑新測試。
5. `python3 bin/gen-skill-frontmatter.py --write`

驗證：

```bash
cd ~/Agent_skill && python3 bin/gen-skill-frontmatter.py; python3 bin/validate-skill-index.py | head -1; python3 bin/test_skill_description_format.py 2>&1 | tail -1; grep -A1 '^description: |' $(python3 -c "import json;print(*[s['path'] for s in json.load(open('skills/index.json'))['skills']])") | grep -c '  觸發：'
```

預期：`PASS: 31 份…無需寫入`、`PASS: 31 indexed skill packages are valid`、`OK`、`31`。

### 第 2 批：說明文件

1. `skills/convert-skill/SKILL.md:52,87,90,117,142`：模板、檢查項與範例改成新格式。
2. `memory/project-context.md` 新增 ADR-045，取代 ADR-019 的描述順序。README 補 v5.17。本檔填入第 8 節。

驗證：

```bash
cd ~/Agent_skill && grep -rnE '。 觸發：|" 觸發："' skills bin --include='*.md' --include='*.py' | wc -l
```

預期：`0`。

## 4. 不做的事

- 不改任何觸發詞與能力說明的文字，不改 `skills/index.json`、`skills/llms.txt`。
- 不調高清單預算（`skillListingBudgetFraction`）：每次開場都會多花 token。
- 不改 Claude Code 與 Codex 的設定，不停用外掛。要不要做由使用者決定。
- 不改 `governance/`。`maintenance-protocol.md:243` 只說由兩個欄位導出，仍然正確。

## 5. 停下條件

符合任一項就停下回報，不要自行變通：

- 選用測試沒有通過第 8 節的門檻。
- 有 skill 的描述超過 400 bytes 而需要新的 waiver。
- 需要刪除或放寬既有測試，或需要修改第 4 節列出的檔案。

## 6. 回滾

由新到舊復原兩批 commit，再確認描述與索引一致：

```bash
cd ~/Agent_skill
DOCS=$(git log --format=%h -1 --grep '^docs(skills): ADR-045')
FORMAT=$(git log --format=%h -1 --grep '^feat(skills): 觸發詞移到描述最前面')
git revert --no-edit "$DOCS" "$FORMAT" && python3 bin/gen-skill-frontmatter.py
```

預期最後一行是 `PASS: 31 份 frontmatter description 已與 index.json 一致，無需寫入`。

## 7. 劇本：檢查清單有沒有被截斷

**什麼時候用**：新增 skill 或外掛之後，或覺得模型沒有選到該用的 skill。只讀本機紀錄，不印對話內容。

```bash
python3 - <<'PY'
import glob, json, os, re
skills = json.load(open(os.path.expanduser('~/Agent_skill/skills/index.json')))['skills']
logs = sorted(glob.glob(os.path.expanduser('~/.claude/projects/*/*.jsonl')), key=os.path.getmtime)[-20:]
for line in (l for path in logs for l in open(path, encoding='utf-8', errors='replace') if '"skill_listing"' in l):
    record = json.loads(line)
    listing = record.get('attachment') or {}
    if listing.get('type') != 'skill_listing' or listing.get('skillCount', 0) < 30:
        continue
    shown = dict(re.findall(r'(?m)^- ([\w:.-]+): (.*)$', listing['content']))
    cut = [s for s in skills if shown.get(s['name'], '').endswith('…')]
    words = [(s['name'], w) for s in cut for w in s['triggers'].split('、')]
    print(record['timestamp'][:10], '共', listing['skillCount'], '個，被截', len(cut), '份，觸發詞留', f"{sum(w in shown[n] for n, w in words)}/{len(words)}")
PY
```

**完成標準**：每一行「觸發詞留」的兩個數字相同。不同就代表該 skill 的觸發詞太長，先縮短它，不要調高預算。

## 8. 實測結果

選用測試的門檻，在執行前就定下：32 句提問（20 句真實、12 句自編）× 2 個模型 × 2 次。

1. 清單沒被截時，新格式答對數不少於舊格式減去雜訊（同一格式兩次重跑結果不同的句數）。
2. 清單過載時，新格式答對數不少於舊格式。
3. 不該選到的 skill，誤選次數不增加。

（實作後填入）
