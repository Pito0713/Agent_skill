# 紀錄：codex 交叉驗證方案 1–3 後的修正

> 狀態：已完成（2026-12-25）
> 分支：`fix/codex-review`，對照基準：commit `c65ac60`
> 審查範圍：`plans/skill-standalone-commands.md`、`plans/skill-usage-ledger.md`、`plans/skill-stale-instructions.md` 與它們的所有 commit

## 1. 結論

codex 重跑檢查，確認三個方案的主要數字成立：不能單獨執行的指令 49 → 0 處、照抄可執行的腳本指令 0/36 → 36/36、
讀不到的壓縮紀錄不再顯示成 0。它另外找到一些缺口，逐條重現後修正如下。

「優化 100 倍」沒有依據：就算拿掉全部 skill 描述，固定開場也只從 25,885 bytes 降到 16,234 bytes，約 1.6 倍。

## 2. 修正

| 位置 | 修正前 | 修正後 | commit |
|------|------|------|------|
| `bin/skill-usage.py` | 只要有一邊的紀錄資料夾不存在，整排仍印 0 | 印 `-` | `4abcafd` |
| `bin/skill_ledger.py` | 紀錄有解析不了的行時不提 | 回報行數，exit code 10 | `4abcafd` |
| 上面兩支 | 涵蓋期間只寫起點，掃描停擺看不出來 | 寫到哪一天 | `4abcafd` |
| `bin/skill_snippet_checks.py` | 誤擋 `echo "共 $(find . \| wc -l) 個"` | 放行；真的會被空格拆開的照樣擋 | `54d5180` |
| `tw-stock-tracker` | 試算與 `--apply` 在同一段，整段照抄就會寫入 | 拆成兩段，第二段註明要使用者同意 | `3a11a9b` |
| `knowledge-search` | 用 2–4 個關鍵字搜尋，讀片段的範例只用前兩個，只命中第三個詞的檔案會讀到空白 | 兩步用同一組 | `3a11a9b` |
| `onboarding` | 不是 git 專案時規模算成 0，被當成小專案 | 明說算不出來 | `3a11a9b` |
| `onboarding` | 給 codex 的提示最多 25 行，超過 `cli-delegate` 的 20 行上限 | 總共 20 行 | `3a11a9b` |
| 三份計畫 | 沒寫方案之間的回滾順序；方案 2 的回滾會刪掉唯一的日期紀錄；方案 1 的預期數字因後來新增檢查而過期 | 補上順序；日期紀錄保留；註明現在會報 84 | 本文件的 commit |

程式的修正都先寫測試。修正前 6 個檢查失敗（日期紀錄 2、用量表 3、指令檢查 1），修正後全部通過。

驗證：

```bash
cd ~/Agent_skill && python3 bin/test_skill_ledger.py && bash bin/test-skill-usage.sh && python3 bin/test_skill_snippet_checks.py && python3 bin/validate-skill-index.py; echo "exit $?"
```

預期最後一行：`exit 0`。

## 3. 查過但不改

| codex 的意見 | 不改的理由 |
|------|------|
| `query-codemap` 的 shell 函式不能跨段使用 | 使用者決定 2027-01-31 前不動它，計畫已列為例外 |
| 沒有時間的事件會算進期間 | 176 筆真實事件中 0 筆 |
| 指令檢查漏掉 `A=x true`、`cd /`、`find \| sort \| xargs` | 沒有真實案例；ADR-042 已註明它是正規表示式，不是 shell 解析器 |
| mentor 沒設定 vault 時 `ls` 會報錯 | 結果相同，都是「沒有筆記就跳過」 |
| 計畫的驗證指令用 `\| tail -1` 會吃掉 exit code | 計畫比對的是輸出文字，失敗時最後一行是 `FAILED` |
| 文件檢查每份讀兩次 | 只省約 1 ms |
| 最後使用日的紀錄檔沒有逐一檢查日期 | 只有程式會寫它；整體格式不對時會報錯且不覆寫 |

## 4. 回滾

```bash
cd ~/Agent_skill && git revert --no-edit 3a11a9b 54d5180 4abcafd
```

2026-12-25 在複製的 repo 演練：三個都能直接還原，還原後的程式與 skill 和 `c65ac60` 完全相同。
要連前三個方案一起還原，順序是：方案 4（如果已套用）→ 這三個 commit → 方案 3 → 方案 2 → 方案 1。
