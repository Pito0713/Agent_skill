# 計畫書：讓 skill 用量紀錄可信

> 狀態：已完成（2026-12-24，使用者選定方案 2）
> 分支：`feat/skill-usage-ledger`（疊在 `fix/skill-standalone-commands` 上）
> 對照基準：commit `388036d`

## 1. 問題

停用 skill 的依據是「3 個月沒用」，但統計工具會把「讀不到」顯示成「沒用過」。

| 現象 | 證據 |
|------|------|
| Codex 紀錄閒置約 7 天就被壓縮成 `.jsonl.zst`，`bin/lib_skill_usage.py:223` 只找 `.jsonl`，也不提示 | 2026-12-23 有 329 個檔案被壓縮（8 月 96、9 月 92、10 月 60、11 月 81）。`code-review` 顯示全是 0，解壓後有 32 次對話讀過，最後一次是 2026-11-24 |
| Claude 對話檔預設保留 30 天（[官方說明](https://code.claude.com/docs/en/claude-directory)），舊的使用紀錄會消失 | 最舊的對話檔是 2026-11-23，證明不了「3 個月沒用」 |
| 使用者直接輸入 `/名稱` 沒有被算到 | 2026-12-14 有 2 次對話輸入 `/project-dashboard` |
| 開場成本的 token 數偏低 | `bin/token_budget_spec.py:17` 以 3.5 bytes 算 1 token；用 552 筆工具輸出實測，中位數是 2.21 |

7 天的依據是 [Codex 原始碼](https://github.com/openai/codex/blob/main/codex-rs/rollout/src/compression.rs) 的 `MIN_ROLLOUT_AGE`。

> 方案原文寫「手動輸入的 `/skill-health` 也沒算到」。查證後，那一次是程式用 `claude -p` 執行的，不是使用者輸入。
> 這類紀錄改放進「無法歸類」，不算成使用者的使用。

## 2. 完成標準

1. 有讀不到的壓縮檔時，`skill-usage.py` 會警告；受影響的欄位顯示 `-`，不顯示 0。
2. 使用者輸入的 `/名稱` 單獨一欄；程式執行的歸入 `?`。
3. 每次體檢更新 `~/.agent-reports/skill-health/skill-last-used.json`。日期只會往後推，紀錄檔損壞時報錯且不覆寫。
4. 補登後，`code-review` 看得到 2026-11-24 的讀取（在本 repo 內，無法歸類）與 2026-11-16 的確定使用。
5. `token-budget.sh` 用實測比例顯示 token 數；bytes 門檻不變。
6. 所有既有測試通過，沒有刪除任何測試。

## 3. 步驟

每批做完先跑該批的驗證，結果與預期不同就停（見第 5 節）。

### 第 1 批：統計工具不再把讀不到當成 0

1. `bin/lib_skill_usage.py`
   - `iter_claude_events` 多認一種紀錄：`type` 是 `user`、內容以 `<command-` 開頭，而且 `<command-name>` 是索引裡的 skill，事件種類為 `typed`。
   - `entrypoint` 是 `sdk` 開頭或缺少時，歸入 `unknown`。
   - 解讀證據的 `classify_scope`、`aggregate` 搬到新檔 `bin/lib_skill_tally.py`，避免超過 300 行；
     `aggregate` 改成按證據種類各記一個最後日期。
2. `bin/skill-usage.py`
   - 新增 `typed` 欄。
   - 統計期間內有 `.jsonl.zst` 時，`read`、`edit`、`?` 三欄的 0 改成 `-`（JSON 為 `null`），並列出檔案數與日期範圍。
3. `bin/test-skill-usage.sh`：新增壓縮檔、使用者輸入、程式執行三種案例。

驗證：

```bash
cd ~/Agent_skill && bash bin/test-skill-usage.sh | tail -1
```

預期：`ALL TESTS PASSED`。

### 第 2 批：記下每份 skill 的最後使用日

1. 新增 `bin/skill_ledger.py`：掃描紀錄，把日期併進紀錄檔。測試放 `bin/test_skill_ledger.py`。
2. `bin/skill-health.sh` 新增 A13，用 `$REPORT_DIR/skill-last-used.json` 當紀錄檔。
   `bin/skill_health_report.py`、`bin/skill_health_regressions.py`、`bin/skill_health_contracts.json` 各補一行。
3. `bin/skill-usage.py` 新增 `last-known` 欄，合併紀錄檔與這次掃描的日期並標明證據種類。
   無法歸類的讀取（`?`）較新時另外列出，不蓋掉確定的使用日期。
4. `bin/skill-health-review.md` 的 B3 說明 `-` 不可寫成 0。
5. `hooks/pre-commit-audit.sh` 的 `TEST_MAP` 接上新測試。
6. 用第 7 節的劇本補登 8 月到 11 月的 Codex 紀錄。

驗證：

```bash
cd ~/Agent_skill && python3 bin/test_skill_ledger.py 2>&1 | tail -1 && bash bin/test-skill-health.sh | tail -1
```

預期：第一行是 `OK`，第二行沒有失敗。

```bash
cd ~/Agent_skill && python3 bin/skill-usage.py --days 0 | grep '^code-review '
```

預期：該行結尾是 `2026-11-16 read, 2026-11-24 ?`。之後再使用過 `code-review`，日期會更新。

### 第 3 批：token 估算改用實測比例

1. `bin/token_budget_spec.py` 的 `TOKEN_DIVISOR` 改為 2.2，`bin/token-budget.sh` 檔頭同步。
2. `plans/token-budget-optimization.md` §4 目標 A 註明新比例。

驗證：

```bash
cd ~/Agent_skill && bash bin/token-budget.sh --strict | grep -E '小計 .*tokens'
```

預期：bytes 與修改前相同，token 數約為 bytes ÷ 2.2，exit 0。

### 第 4 批：文件

ADR-043、README（檔案樹與 v5.15）、`plans/skill-health-check.md` 的 A13，以及本檔第 10 節的實測結果。

## 4. 不做的事

- 不停用、不合併、不建議停用任何 skill。
- 不做已被駁回的週檔與使用分層（`plans/skill-usage-and-self-correction.md` 的 Phase 2、3）。紀錄檔放在 repo 外，不寫 `governance/`，也不新增 skill。
- 不在統計工具裡解壓 `.zst`。系統的 Python 3.9 沒有解壓功能，而體檢每 3 到 4 天執行一次，早於 7 天的壓縮時間。
- 不裝 hook，不改 Claude 或 Codex 的設定。
- 不回改舊文件與 baseline 裡用 3.5 換算的 token 數，那是當時的口徑。
- 不涵蓋 agy；它的對話存在 sqlite 裡。

## 5. 停下條件

符合任一項就停下回報，不要自行變通：

- 補登後 `code-review` 的無法歸類日期不是 2026-11-24。
- 需要刪除或放寬既有斷言才能通過測試。A 層總數由 12 變 13 是新增檢查造成的，不算。
- 紀錄檔已存在，但內容不是本計畫的格式。
- 需要修改 `CLAUDE.md`、`governance/`、`setup.sh` 或 `inject.sh`。

## 6. 回滾

先還原較新的修改：codex 審查後的修正，以及 `plans/skill-stale-instructions.md`。
再由新到舊復原：第 4 批文件、第 3 批 `cc556e5`、第 2 批 `2dd0bf8` 與 `644ed00`、第 1 批 `585b5bc`。

```bash
cd ~/Agent_skill
DOCS=$(git log --format=%h -1 --grep '^docs(governance): ADR-043')
git revert --no-edit "$DOCS" cc556e5 2dd0bf8 644ed00 585b5bc
```

`~/.agent-reports/skill-health/skill-last-used.json` 是唯一不在 git 裡的產物。舊版程式不會讀它，留著就好；
不要刪除，已消失的對話留下的日期只存在這裡。

## 7. 劇本：補登 Codex 壓縮紀錄

**什麼時候用**：A13 顯示「份 Codex 紀錄沒有計入」，或需要完整的歷史次數。

需要 Node 22.15 以上（[官方文件](https://nodejs.org/docs/latest-v22.x/api/zlib.html)，zstd 仍標示為實驗功能）。整段一次執行：

```bash
cd ~/Agent_skill
WORK=$(mktemp -d)
cat > "$WORK/expand.mjs" <<'EOF'
// 把 Codex 紀錄整理成一個全部讀得到的資料夾。只留統計要用的行，並保留原本的修改時間。
import fs from 'node:fs'; import path from 'node:path'; import zlib from 'node:zlib'
const [source, target] = process.argv.slice(2)
let count = 0
for (const entry of fs.readdirSync(source, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !/\.jsonl(\.zst)?$/.test(entry.name)) continue
  const from = path.join(entry.parentPath, entry.name)
  const to = path.join(target, path.relative(source, from)).replace(/\.zst$/, '')
  const raw = fs.readFileSync(from)
  const text = (from.endsWith('.zst') ? zlib.zstdDecompressSync(raw) : raw).toString('utf8')
  fs.mkdirSync(path.dirname(to), { recursive: true })
  fs.writeFileSync(to, text.split('\n').filter(l => l.includes('SKILL.md') || l.includes('session_meta')).join('\n') + '\n')
  const { atime, mtime } = fs.statSync(from)
  fs.utimesSync(to, atime, mtime)
  count++
}
console.log(`展開 ${count} 個檔案`)
EOF
NODE=$(ls -d ~/.nvm/versions/node/v*/bin/node | sort -V | tail -1)
"$NODE" "$WORK/expand.mjs" ~/.codex/sessions "$WORK/sessions" \
  && python3 bin/skill_ledger.py --codex-root "$WORK/sessions" \
  && python3 bin/skill-usage.py --days 0 --codex-root "$WORK/sessions"
rm -rf "$WORK"
```

**完成標準**：

- 展開的檔案數等於 `find ~/.codex/sessions -name '*.jsonl*' | wc -l`。
- 紀錄檔的 Codex 涵蓋起點等於最舊的 Codex 紀錄。
- 再跑一次 `python3 bin/skill_ledger.py`，沒有「沒有計入」的警告。
- 暫存資料夾已刪除。裡面有對話內容，不可留下或外傳。

## 8. 劇本：重量每個 token 有多少 bytes

**什麼時候用**：換了 tokenizer 不同的模型，或常駐內容的中英文比例大幅改變。

有 `ANTHROPIC_API_KEY` 時，用 `bash bin/token-budget.sh --exact` 取得常駐 rules 的精確值，再拿 bytes 相除。
沒有 key 時，用本機對話檔估算：

```bash
python3 - <<'EOF'
# 兩次 API 呼叫之間只新增工具輸出時，context 增加的 token 數就是那些輸出的 token 數。只印比例，不印內容。
import glob, json, os, statistics

def text_of(content):
    if isinstance(content, str):
        return content
    return "".join(b.get("text") or "" for b in content or [] if isinstance(b, dict) and b.get("type") == "text")

ratios = []
for path in glob.glob(os.path.expanduser("~/.claude/projects/**/*.jsonl"), recursive=True):
    before, added, clean, last_id = None, 0, True, None
    for line in open(path, encoding="utf-8", errors="replace"):
        try:
            record = json.loads(line)
        except ValueError:
            continue
        message = record.get("message") if isinstance(record.get("message"), dict) else {}
        content, usage = message.get("content"), message.get("usage")
        if record.get("type") == "assistant" and usage:
            size = sum(usage.get(k) or 0 for k in ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
            if message.get("id") != last_id and before and clean and added >= 4000 and before[1] == message.get("model"):
                grown = size - before[0]
                if grown > 0 and 0.8 < added / grown < 6:
                    ratios.append(added / grown)
            before, added, clean, last_id = (size + (usage.get("output_tokens") or 0), message.get("model")), 0, True, message.get("id")
        elif record.get("type") == "user":
            results = content if isinstance(content, list) else []
            clean = clean and bool(results) and all(isinstance(b, dict) and b.get("type") == "tool_result" for b in results)
            added += sum(len(text_of(b.get("content")).encode()) for b in results if isinstance(b, dict))
        elif record.get("type") == "attachment":
            clean = clean and len(json.dumps(record, ensure_ascii=False)) < 0.03 * max(added, 1)
low, middle, high = statistics.quantiles(ratios, n=4)
print(f"{len(ratios)} 筆，中位數 {middle:.2f}，中間一半 {low:.2f}–{high:.2f} bytes/token")
EOF
```

**完成標準**：樣本至少 100 筆；中位數與 `TOKEN_DIVISOR` 差 10% 以上才修改，並在 `bin/token_budget_spec.py` 註明日期與樣本數。

## 9. 劇本：判斷 skill 是不是 3 個月沒用

1. 執行 `python3 bin/skill-usage.py --days 0`。
2. 以下條件**全部**成立，才能說「3 個月沒用」：
   - `last-known` 空白，或列出的日期全部早於 3 個月前。
   - 輸出底部的 Claude 與 Codex 涵蓋起點都早於 3 個月前。
   - 沒有「never recorded」的警告。
3. `lifecycle` 有值的不用使用次數判斷，例如 `critical-on-demand` 是低頻但出事代價高。
4. 證據種類是 `read` 時，只代表檔案被讀過，不能單獨當成停用的理由（ADR-018）。
5. 確定的使用早於 3 個月、但 `?` 較新的，另列一組「最近只有無法歸類的讀取」。`?` 多半是在本 repo 內維護時讀的，
   由使用者判斷。

**完成標準**：分兩組列出 skill 與證據日期交給使用者決定，不自行停用。一併說明統計不含 agy，也不含 Claude 用 shell 指令讀的 SKILL.md。

## 10. 實測結果

| 指標 | 修改前 | 修改後 |
|------|--------|--------|
| 看得到最後使用日的 skill | 18 / 31 份 | 26 / 31 份 |
| `code-review` 的最後使用日 | 空白，次數全是 0 | 2026-11-16 read, 2026-11-24 ? |
| 讀不到的 Codex 紀錄 | 不提示 | 警告 329 份，2026-08-04 至 2026-11-24 |
| 使用者輸入的 `/名稱` | 不計 | 2 次對話（`project-dashboard`） |
| 開場成本顯示（同為 25,885 bytes） | 7,396 tokens | 11,766 tokens |
| 體檢 A 層時間（3 次中位數） | 0.9 秒 | 2.7 秒 |

- 不用 repo 的程式、另外寫一次搜尋重算，31 份 skill 的最後日期全部一致。
- 刻意改壞程式 27 處，第一輪抓到 25 處，補上 2 個案例後全部抓到。
- 除了 `skill-health` 那次程式執行，既有的次數與日期都沒有改變。

與計畫不同的地方：

- 改動的檔案比方案估的 5 個多。最後使用日做成體檢的正式檢查項目，失敗才會出現在報告裡，因此報告、契約與測試都要跟著改。
- `code-review` 在 2026-11-24 那次是在本 repo 內讀的，無法歸類。在其他專案最後一次是 2026-11-16。
- Claude 的紀錄從 2026-11-25 起才確定沒有缺口，所以最早要到 2027-02-25 才能判斷「3 個月沒用」。

目前沒有任何紀錄的 5 份：`coding-workflow-ref`、`deploy-prep`、`mentor-neuro`、`tw-market-rotation`、
`unknown-matrix-navigation`。
