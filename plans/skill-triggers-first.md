# 計畫書：觸發詞移到 skill 描述最前面

> 狀態：已完成（2026-12-25，使用者選定方案 4），實作在 commit `d601949`
> 分支：`feat/skill-triggers-first`
> 對照基準：commit `20cd00e`，下面的行號都以它為準

## 1. 問題

Claude Code 每次開場會列出所有 skill 的名稱與描述。總長超過預算時，它從最少用的 skill 開始縮短描述
（[官方說明](https://code.claude.com/docs/en/skills)）。本 repo 的描述格式是「能力說明 觸發：觸發詞」，
觸發詞在最後面，所以先被切掉的正是模型用來比對的部分。

用不存在的模型開一個隔離專案，可以不花 token 讀到 Claude Code 實際產生的清單。量到的切法：

- 上限以顯示寬度計算，中文字算 2。
- 上限的後半段裡有空白，就切在最後一個空白；沒有空白才硬切。「後半段」的起點只知道落在上限的 39%–57%。
- 中文描述裡很少空白，而「 觸發：」前面剛好有一個，所以常常整段觸發詞一起消失。

這個規則套回本機的真實紀錄，76 筆截斷全部算得出一模一樣的切點。它是量到的行為，不是官方公布的規格。

| 現況（真實紀錄） | 數字 |
|------|------|
| 2026-12-14 起的清單 | 58 次（同一分鐘內容相同的算一次），其中 46 次有描述被截 |
| 每次被截的份數 | 1 份（38 次）、4 份（2 次）、5 份（6 次） |
| 被截的是哪幾份 | `query-codemap`、`unknown-matrix-navigation`、`ui-design-flow`、`tw-market-rotation`、`knowledge-search` |
| 被截描述裡還看得到的觸發詞 | 164 / 654；不算能力說明裡剛好相同的字，只有 38 / 654 |

目前只有 Claude Code 會受益。Codex CLI 從 0.176.0 起，[預設只列名稱與路徑](https://learn.chatgpt.com/docs/build-skills)，
本機 0.178.0 之後的紀錄也是如此。agy 的 CLI 支援原生 skill，超過 20,000 token 時會
[拿掉最大項目的描述](https://antigravity.google/docs/skills/)，但本 repo 沒有替它掛 skill，所以還不會遇到。

## 2. 完成標準

1. 同一個隔離專案、同樣的過載程度，5 份被截的 skill 觸發詞由 9/46 變成 46/46。
2. 套回 46 次真實紀錄，看得到的觸發詞由 164/654 變成 654/654。
3. 選用測試通過事先定下的門檻（第 8 節）。
4. `bash bin/token-budget.sh --strict` 的 exit code 是 0，不新增 waiver。
5. 既有測試全部通過，沒有刪除或放寬任何一條。

## 3. 步驟

新格式是 `觸發：<triggers>。 <description>`，句號後面留一個半形空白。句號是從說明的結尾搬過來的，
所以每份長度都和舊格式相同，開場成本不變。空白也有作用：上限落在能力說明裡時，
會切在這個空白，觸發詞完整保留。實測更擠的清單（7 份被截）：有空白留下 55/56，沒有空白只留 50/56。

### 第 1 批：改格式並重新產生 31 份描述

程式與產生的檔案要放在同一個 commit，否則 commit hook 會因為兩邊不一致而擋下。

1. 新增 `bin/test_skill_description_format.py`：格式固定、欄位裡不能出現分隔用的字、
   每份的觸發詞段落都小於真實紀錄中最緊的上限。先確認它在舊格式會失敗。
2. `bin/token_budget_spec.py` 新增 `compose_description(entry)`，格式只在這裡定義一次。
3. `bin/gen-skill-frontmatter.py:40-59` 與 `bin/validate-skill-index.py:24,41-42` 刪掉各自的一份，
   連同呼叫處與檔頭說明一起改用它。
4. `hooks/pre-commit-audit.sh` 的 `TEST_MAP` 加一行，改到上面三支程式就跑新測試。
5. `python3 bin/gen-skill-frontmatter.py --write`

驗證：

```bash
cd ~/Agent_skill && python3 bin/gen-skill-frontmatter.py && python3 bin/validate-skill-index.py && python3 bin/test_skill_description_format.py && bash bin/token-budget.sh --strict > /dev/null; echo "exit $?"
```

預期：`PASS: 31 份…無需寫入`、`PASS: 31 indexed skill packages are valid`、`OK`，最後一行 `exit 0`。

### 第 2 批：說明文件

1. `skills/convert-skill/SKILL.md:52,87,90,117,142`：模板、檢查項與範例改成新格式。
2. `memory/project-context.md` 新增 ADR-045，取代 ADR-019 的描述順序。README 補 v5.18。本檔填入第 8 節。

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

只要還原實作的 commit；文件的 commit 可以留著當紀錄。`36b9d96` 是後來縮短 3 份說明的 commit，改到同幾行，所以要先還原。

```bash
cd ~/Agent_skill && git revert --no-edit 36b9d96 d601949 && python3 bin/gen-skill-frontmatter.py
```

只想還原縮短的說明，就只寫 `36b9d96`。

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

### 觸發詞看不看得到

| 項目 | 舊格式 | 新格式 |
|------|------|------|
| 照紀錄中最嚴重的一次截斷，5 份 | 9 / 46 | 46 / 46 |
| 實際產生的清單，110 個 skill、5 份被截 | 25 / 46 | 46 / 46 |
| 更擠的清單，7 份被截 | 17 / 58 | 58 / 58 |
| 套回 46 次真實紀錄 | 164 / 654 | 654 / 654 |
| 固定開場成本 | 25,885 bytes | 25,885 bytes |

### 有沒有選到正確的 skill

Haiku 5.5，四種清單狀況合計，看目標 skill 的描述有沒有被截：

| 目標 skill 的描述 | 舊格式 | 新格式 | 其中真實提問 |
|------|------|------|------|
| 被截 | 25 / 112 | **56 / 112** | 11 → 21 / 32 |
| 沒被截 | 168 / 336 | 168 / 336 | 125 → 128 / 256 |
| 不該選到的 skill，誤選 | 0 / 64 | 0 / 64 | 0 → 0 / 32 |

各種狀況分開看，被截的份數照真實紀錄的分布（1 份 38 次、4 份 2 次、5 份 6 次）：

| 狀況 | 模型 | 舊格式 | 新格式 |
|------|------|------|------|
| 1 份被截，32 句 × 4 次 | Haiku 5.5 | 70 / 128 | 70 / 128 |
| 4 份被截，32 句 × 4 次 | Haiku 5.5 | 63 / 128 | 71 / 128 |
| 5 份被截，32 句 × 4 次 | Haiku 5.5 | 55 / 128 | 72 / 128 |
| 沒被截，92 個 skill，32 句 × 4 次 | Haiku 5.5 | 69 / 128 | 75 / 128 |
| 5 份被截，針對這 5 份的 14 句 × 2 次 | Opus 5.6 | 24 / 28 | 26 / 28 |
| 沒被截，44 個 skill，32 句 × 2 次 | Haiku 5.5 | 36 / 64 | 41 / 64 |
| 同上 | Opus 5.6 | 52 / 64 | 52 / 64 |
| 沒被截，110 個 skill，32 句 × 2 次 | Haiku 5.5 | 39 / 64 | 36 / 64 |
| 同上 | Opus 5.6 | 53 / 64 | 54 / 64 |

三項門檻都通過。要知道的限制：

- 收益只在清單超量時出現。最常見的「1 份被截」總分沒有變，只有那一份自己的題目由 0 / 8 變成 4 / 8。
- 針對這 5 份的 14 句裡，只有 4 句是真實提問，其餘是自編的。同一句重跑不是獨立樣本，單一題目的升降多半是雜訊。
- Opus 的進步來自同一句。它在截斷時只測了這 14 句；其餘 18 句的描述沒被截，用上表 110 個 skill 那次的數據（27 → 28 / 36）。
- Opus，以及 44 與 110 個 skill 的 Haiku，測的是句號還留在說明結尾的版本；被截的文字兩版完全相同。

### 第一次測試作廢的原因

第一次的過載測試得到 92 → 90，看起來沒通過。查證後發現那一格根本沒有 skill 被截（就是上表「沒被截，110 個 skill」那兩列）：
測試中模型每選到一次 skill，Claude Code 就把使用次數加 1，而它從最少用的開始截，所以那 5 份在測試途中就不再被截。
次數已還原，並確認同一份清單又是同樣 5 份被截、長度相同。之後的測試改成直接寫入截斷後的描述，並擋下 skill 執行。

### 替代做法：縮短說明

codex 建議不調順序，只把這 5 份的說明縮短到不會被截。同樣是 5 份被截，Haiku 得到 75 / 128，和新格式的 72 / 128 差不多，而且少 895 bytes；
代價是要改寫說明文字，其中 `query-codemap` 還在凍結期。

**後續（2026-12-25，使用者同意縮短，ADR-047）**：在新格式上逐份改寫、逐份測。採用 3 份，實作在 commit `36b9d96`。

| skill | 說明長度（bytes） | 自己的題目，Haiku 5.5 選對次數 | 結果 |
|------|------|------|------|
| `unknown-matrix-navigation` | 417 → 93 | 23 / 32 → 26 / 32 | 採用第二版；第一版 12 / 16 → 8 / 16，退回 |
| `tw-market-rotation` | 248 → 88 | 22 / 32 → 74 / 96 | 採用 |
| `knowledge-search` | 179 → 61 | 5 / 16 → 21 / 48 | 採用 |
| `ui-design-flow` | 190，不變 | 14 / 40 → 16 / 40，但其中一句真實提問 5 / 8 → 3 / 8 | 四種短寫法都讓這句變差，保留原說明 |
| `query-codemap` | 不變 | 沒測 | 凍結中 |

最終組合整份重測，差距都在雜訊範圍內：

| 狀況 | 模型 | 原說明 | 最終組合 |
|------|------|------|------|
| 沒被截，92 個 skill，32 句 × 4 次 | Haiku 5.5 | 75 / 128 | 79 / 128 |
| 紀錄中最擠的清單，32 句 × 4 次 | Haiku 5.5 | 72 / 128 | 75 / 128 |
| 沒被截，44 個 skill，針對這 5 份的 14 句 | Opus 5.6 | 26 / 28（兩次） | 13 / 14（一次） |
| 不該選到的 skill，誤選 | Haiku 5.5 | 0 / 32 | 0 / 32 |

固定開場成本 25,885 → 25,283 bytes。

## 9. 劇本：比較兩種描述會選到哪個 skill

**什麼時候用**：要改 skill 的描述或觸發詞，想知道模型會不會因此選錯。會花 token：Haiku 每次約 0.001 USD，Opus 約 0.07 USD。

先寫下通過門檻再執行。改最上面的 `QUESTIONS`、`CANDIDATE`、`CUT` 即可；`CANDIDATE` 要寫描述全文。

```bash
python3 - <<'PY'
import collections, json, os, pathlib, subprocess, tempfile, unicodedata
REPO = pathlib.Path.home() / 'Agent_skill'
QUESTIONS = {'今天大盤量能夠不夠': 'tw-market-rotation', '改 getUserById 這個函式會影響哪裡？': 'query-codemap'}
CANDIDATE = {'query-codemap': '查程式碼圖譜的呼叫、影響、測試與循環。 觸發：誰呼叫了這個函式、改這個會影響哪裡'}  # 要比較的描述全文
CUT = {'query-codemap', 'tw-market-rotation'}  # 這幾份截到 LIMIT；不測截斷就改成 set()
LIMIT, RUNS, MODEL = 182, 2, 'haiku'
HOOK = {'hooks': {'PreToolUse': [{'matcher': 'Skill', 'hooks': [{'type': 'command', 'command': 'echo 只記錄選擇 >&2; exit 2'}]}]}}
usage = lambda: json.loads((pathlib.Path.home() / '.claude.json').read_text(encoding='utf-8')).get('skillUsage')
width = lambda text: sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in text)

def shorten(text):
    if width(text) <= LIMIT: return text
    while width(text) > LIMIT - 1: text = text[:-1]
    space = text.rfind(' ')
    return (text[:space] if space > 0 and width(text[:space]) > LIMIT / 2 else text) + '…'

def build(folder, replaced):
    for skill in json.loads((REPO / 'skills/index.json').read_text(encoding='utf-8'))['skills']:
        source = (REPO / skill['path']).read_text(encoding='utf-8').split('description: |\n  ', 1)[1].split('\n', 1)[0]
        text = replaced.get(skill['name'], source)
        target = folder / '.claude/skills' / skill['name'] / 'SKILL.md'
        target.parent.mkdir(parents=True)
        target.write_text(f"---\nname: {skill['name']}\ndescription: |\n  {shorten(text) if skill['name'] in CUT else text}\n---\n", encoding='utf-8')
    (folder / '.claude/settings.json').write_text(json.dumps(HOOK), encoding='utf-8')

def first_skill(folder, question):
    command = ['claude', '-p', question, '--model', MODEL, '--tools', 'Skill', '--max-turns', '1', '--setting-sources', 'project',
               '--strict-mcp-config', '--no-session-persistence', '--output-format', 'stream-json', '--verbose']
    output = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True).stdout
    for record in map(json.loads, filter(None, output.splitlines())):
        for block in record['message']['content'] if record['type'] == 'assistant' else []:
            if block['type'] == 'tool_use': return block['input'].get('skill', block['name'])
    return '沒選' if '"type":"result"' in output else '執行失敗'

before = usage()
for label, replaced in {'現在': {}, '候選': CANDIDATE}.items():
    with tempfile.TemporaryDirectory() as name:
        build(pathlib.Path(name), replaced)
        picks = {q: collections.Counter(first_skill(name, q) for _ in range(RUNS)) for q in QUESTIONS}
    print(label, sum(picks[q][want] for q, want in QUESTIONS.items()), '/', RUNS * len(QUESTIONS), {q[:12]: dict(c) for q, c in picks.items()})
print('使用次數沒有變' if usage() == before else '使用次數變了：這次結果作廢')
PY
```

**完成標準**：最後一行是「使用次數沒有變」，沒有任何「執行失敗」，而且候選的答對數不低於現在。
只看一次不算：`RUNS` 至少 2，兩次結果不同的句數就是雜訊大小。
總分之外，還要看每一份改過的 skill 自己的題目：縮短說明時有兩份的總分通過，自己的題目卻退步，加測 8 次才確定（第 8 節最後）。
