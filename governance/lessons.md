# Lessons Log（append-only）

> 踩坑教訓日誌。格式與精簡規則見 `governance/maintenance-protocol.md` 第 3、4 節。
> 只加不改不刪。新條目加在最下面。

---

## 已歸納移除的條目（2026-08-21，走 §4 精簡流程，使用者同意）

13 條反覆踩同一件事的教訓已升級為可勾選判準，**規則沒有消失，換了地方**。
完整案例全文用 **`git log -p governance/lessons.md`** 取回（本檔的備份不進版控——
條目內文本身在講個人絕對路徑，整份備份會被 pre-commit-audit 判為洩漏，
見 `.gitignore`；`governance/backups/lessons.md.2026-08-21.bak` 只存在於當時那台機器）：

| 群 | 移除的條目日期 | 現在在哪 |
|----|--------------|---------|
| 靜默失效 / 宣稱 ≠ 實際 | 07-04、07-06、07-07、07-23、07-24、07-31（下游反注入）、08-04、08-17（hook trust hash） | `judgment-rubrics.md` **R6** |
| 驗收假訊號 | 07-22、07-31（攔截器假通過）、08-10、08-17（codex 繼承制度） | `judgment-rubrics.md` **R2**（後 4 條 checkbox） |
| codex 委派環境 | 08-17（`--search` / `timeout`） | `skills/engineering/cli-delegate/SKILL.md`（規則早已落地）＋ `delegation-templates.md` §通用檢查 |

**未移除的近似條目**：`2026-07-31 bash 變數後接全形標點` 的後半（斷言 exit code
≠ 斷言行為）雖已進 R2，但前半（中文訊息裡 shell 變數一律寫 `${VAR}`）在 `rules/`
沒有任何落地處——移除會讓規則消失，故整條保留。

## 已歸納移除的條目（2026-11-20，第二次精簡，計劃書 T2，使用者同意）

43 條移除 29 條。分類依據 `enforcement-layers.md` §3b：先看是否已下沉成檢查，再歸納到規則
**被用到的那個檔案**（不一律塞進 rubrics）。全文同樣用 `git log -p governance/lessons.md` 取回。

| 群 | 移除的條目日期 | 現在在哪 |
|----|--------------|---------|
| 已下沉成檢查 | 07-03（索引重複）、07-07 ×2（個人路徑）、08-08（diff 內文 ≠ 作用目標）、08-25（停用 skill）、08-25（regex 漏 `$`）、11-09（`--allowedTools`） | `validate-skill-index.py`、`hooks/pre-commit-audit.sh`、`test-skill-usage.sh`、`test-skill-health-b.sh` |
| 完成判準 | 08-08（對抗式評估）、08-25（寫死期望值）、10-07（原始值重算）、10-21（exit code） | `judgment-rubrics.md` **R2** |
| 停下來問 | 07-03（多 session 覆蓋，原已在 R3）、10-31（recalc-all） | `judgment-rubrics.md` **R3** |
| 動手前盤點既有 | 07-10、08-08（自我遞迴）、08-10（既有 parser）、08-21、09-01、10-12 | `judgment-rubrics.md` **R7**（新增） |
| 資料與數字真實性 | 07-23、08-10（守恆）、08-17（payload 形狀）、08-18、10-14 | `judgment-rubrics.md` **R8**（新增） |
| 派工 | 08-31 ×2（diff 快照、目的不寫手段） | `delegation-templates.md` §通用檢查 |
| executor 寫權 | 07-27（codex sandbox） | `model-orchestration.md` §2 |
| 交接品質 | 09-23（全部測試組）、09-29（免查清單判準） | `skills/productivity/handoff/SKILL.md` 品質標準 |

> 2026-11-23 補正（codex 審查 R1）：上表 10-07（原始值重算）、10-21（外部日期格式）的規則實際落在 **R8**；
> 08-25（停用前掃委派點）、07-07（副本先回寫獨有內容）的規則補進 **R7**；10-12（交接候選附理由）補進 handoff skill 品質標準。
> 精簡時這 5 條只保留了部分規則，其餘於本日補回。

**保留的 14 條**：6 條可下沉但尚未實作（07-22、07-31、09-30、11-09、11-10、11-20 push email）、
2 條屬下游專案的下沉（10-23 hook defer、11-20 AppKit，原文保留、不另開 TODO）、
6 條不適合歸納（07-04、07-27 觸發詞、10-08 含未結項、10-23 TUI、10-24、10-31 zsh）。

---

## 2026-07-04 制度檔把單一 harness 的工具參數寫成通用規則，跨 harness 執行即撞牆

- 情境：Antigravity session 依 tech-lead-mode / model-orchestration 委派 subagent，照抄 `subagent_type: "general-purpose"` / `isolation: "worktree"`，該環境只認 `TypeName` / `Workspace`，工具層直接報錯；Phase 0 的 shell 偵測在逐次核准 shell 的 harness 把開局卡成人工點擊
- 錯誤/風險：模型越忠實遵守制度檔，撞牆越硬；且「整批替換成新環境參數」的直覺修法只會反向弄壞主環境
- 修正：model-orchestration §2 改 harness 雙欄適配表；tech-lead-mode Phase 2 標註語法歸屬；coding-workflow-core Phase 0 原生工具優先（ADR-008）
- 規則：制度檔寫工具參數時必須標註適用 harness；通用原則與 harness 語法分離，執行前以當前工具 schema 為準，不照抄他 harness 參數名

## 2026-07-22 skill 改名只改了 name 欄，檔名與 30 處引用全留舊名

- 情境：`gemini-assist.md` 的底層工具早已從 gemini CLI 換成 agy，某次把 frontmatter `name` 改成 `agy-assist` 就收手，但檔名、`llms.txt` path、inject.sh、CLAUDE.md 路由、10 個 skill 的委派表共約 30 處仍是 gemini-assist——放了數週沒人發現，直到這次批量升 frontmatter 才撞出 name 與檔名不一致
- 錯誤/風險：不完整改名 = 懸空引用未爆彈（llms.txt path 指向的檔名與 name 不一致，靠檔名對應 name 的流程會斷）；且改名時若無腦全域 sed，會連 README 版本表 / memory ADR / handoff 這些**歷史紀錄**一起竄改，違反「不改史」
- 修正：先 `grep -rn` 全 repo 盤點所有引用，切成「活引用（路由指標 / 委派表 / skill 名標籤 → 改）」與「dated 歷史敘述（README changelog / memory ADR / handoff / 診斷快照 → 保留）」兩類分別處理；改完跑 §7 索引防漂移四查確認路由 resolve
- 規則：改 skill / 工具名是**原子操作**——`name` 欄、檔名、`llms.txt`(name+path)、所有活引用必須同一次全改；動手前先 `grep -rn` 全 repo 盤點，並區分活引用（改）vs 歷史紀錄（不改史，保留）

## 2026-07-27 「收工必寫」定義太鬆，latest.md 在 session 中途被過度觸發

- 情境：交接檔 `~/.agent-sessions/<專案>/latest.md` 的鐵律寫成「開工先讀、收工必寫」。使用者觀察到模型把「完成一段 content」就當成「收工」，同一 session 中途反覆寫 latest.md，交接檔內容過早定稿。另有 Stop hook 在每次 session 結束自動逼寫，是第二條非使用者指令的自動觸發源
- 錯誤/風險：「收工」是主觀詞，交給模型自主判斷必然發散——模型傾向把任何階段性完成解讀成收工。制度用「必寫」這種強制語氣配上模糊的觸發條件，等於預設模型會過度觸發。自動化防線（Stop hook）在使用者要的是「明確指令才動」時反而變成雜訊
- 修正：ADR-014 把觸發收緊為「只由使用者明確『收工/交接』指令觸發」，寫進 4 份索引鐵律 + maintenance-protocol §6；停用 Stop hook（settings.json 移除掛載，hook 檔留 dormant）；version-log 與 latest.md 解耦
- 規則：制度裡凡是「必做 X」配上主觀觸發詞（收工、告一段落、完成、差不多好了），要嘛把觸發詞換成客觀可判定的條件，要嘛把觸發權收回給使用者明確指令。不要用強制語氣（必寫/必做）去約束一個模型會自行擴大解釋的模糊邊界——那只會保證它過度執行

## 2026-07-31 bash 變數後接全形標點會被吃進變數名，配 set -u 直接崩

- 情境：`bin/install-git-hooks.sh` 寫 `echo "...core.hooksPath=$hp，.git/hooks 不會被執行..."`。`$hp` 後面緊接全形逗號「，」，bash 把多位元組字元一起當成變數名的一部分，`set -u` 判定 unbound variable，腳本當場非零退出——警告沒印出來，而且整個 preflight 失敗
- 錯誤/風險：**這條路徑平常跑不到**（只有 repo 設了 `core.hooksPath` 才進），所以不寫測試就永遠不會發現。更陰險的是它會讓測試「假通過」：另一處同類寫法（`$CANON_ABS（需 chmod +x）`）在「preflight 應該失敗」的測試裡回傳 exit 1，剛好符合預期——**測試綠燈，但失敗原因是崩潰而非預期的檢查邏輯**
- 修正：改用 `${hp}` / `${CANON_ABS}` 大括號。並用 `grep -rnP '\$[A-Za-z_][A-Za-z0-9_]*(?=[^\x00-\x7F])'` 掃全 repo 找同類寫法（另兩處在註解、一處是跳脫的字面 `\$HOME`，無害）。測試補上「訊息內容正確」的斷言，不只斷言 exit code
- 規則：**中文訊息裡的 shell 變數一律寫 `${VAR}`**，不要裸 `$VAR`——中文標點緊跟變數是這個 codebase 的常態。另：**斷言 exit code 不等於斷言行為**，預期失敗的測試要一併斷言錯誤訊息內容，否則崩潰與正常失敗無法區分

## 2026-09-30 寫了「必跑」卻沒接上 gate 的檢查，等於沒有檢查
- 情境：`maintenance-protocol.md` §8.6 寫明新增或修改 skill 時必跑 `token-budget.sh --strict`，
  也寫了「`--strict` 是給 pre-commit 與 CI 用的」，但 hook 一直沒呼叫它（2026-08-10 handoff
  就記了，TODO 懸置到 09-30）。9/14 新增 tw-market-rotation 時沒人跑，description 以 425 bytes
  （門檻 400）、無 waiver 直接進了 main。
- 錯誤/風險：同一個超標同時讓 `bin/test-token-budget.sh` 轉紅（`over == []` 斷言失敗），
  紅了兩週半沒人看到——檢查工具與它自己的測試都存在，只是沒有任何東西會自動執行它們。
  修的時候又連撞兩個寫死的現況常數（`pass == 22`、`23,171 bytes`），任何合法的新增 skill
  都會讓測試紅，紅成常態後就沒人當真。我第一版的「導出」寫法用 pass 自己加回去算總數，
  斷言恆真，等於把檢查拆掉——自己讀回時才抓到，改成從 `index.json` 獨立取數。
- 修正：tw-market-rotation 壓到 393 bytes（使用者裁決不補 waiver）；`--strict` 掛進
  `hooks/pre-commit-audit.sh`（staged 碰 `skills/` 才跑，非 0 即擋），clone 實測四情境；
  測試裡兩個現況常數改由 index / baseline 導出，baseline 在 clean tree 重量。
- 規則：**制度檔寫「必跑」的檢查，當天就要接上會自動執行它的地方（pre-commit / CI / 測試入口），
  接不上就改寫成「建議跑」並記 TODO——不要讓文件承諾一個沒人執行的 gate。**
  導出常數時，導出來源必須獨立於被驗證的值；用受測值自己算期望值的斷言恆真，比寫死更糟。

## 2026-10-08 交易所的標記符號要讀官方註解，不要用直覺解讀
- 情境：tw-stock-tracker 全市場日線把上市 `MI_INDEX`「漲跌(+/-)」欄的 X 當成除權息標記
  （逐檔流程也這樣用），上櫃則以「漲跌」欄數字反推除權息金額。
- 錯誤/風險：sync 回報 1,667 個除權息日金額未知。查官方回應的 notes 才知道 X 是「不比價」，
  涵蓋前一日無收盤價、除權息、新上市、恢復交易——冷門股前一天沒成交就會被標 X，
  被誤當成除權息後還原價與 `has_unadjusted_exdiv` 旗標全部失真。上櫃全市場表在除權息日
  的「漲跌」填的是「除息」文字而非數字，同樣推不出金額。測試全綠，因為 fixture 是照我的錯誤理解寫的。
- 修正：上市前一交易日無行情且查無事件者清掉旗標（725 筆）；上櫃改用官方除權除息計算結果表
  `exDailyQ` 的參考價比例（991 筆）。未知數 1,667 → 1。
- 規則：**解析外部資料的代碼、符號、特殊值前，先讀回應裡的 notes／欄位說明並抽查幾筆原始列；
  fixture 要用實際抓到的原始資料，不要用自己對格式的想像。** 數字異常大（如未知事件上千筆）
  時先懷疑解讀，不要先懷疑資料源。逐檔流程 `fetch_twse.py` 的 X 判讀可能有同樣問題，尚未處理。

## 2026-10-23 全螢幕 TUI 不能在 Claude Code 的 `!` 裡驗證
- 情境：SwarmTide（rich Live 全螢幕動畫）。agent 叫使用者「在終端機跑」，使用者用 `! python3 ...` 在 Claude Code 內執行。
- 錯誤/風險：`!` 走的是非互動 shell，不是 TTY，畫面完全不出現；程式無限迴圈，120 秒後被移到背景常駐，使用者以為壞掉。同一 session 發生兩次。
- 修正：TaskStop 停掉背景程序；README 註明 `!` 看不到動畫；agent 驗證一律用 `--snapshot` 印單張畫面。
- 規則：**交付全螢幕／互動式 TUI 時，明說「要在另一個終端機視窗執行，不要用 `!`」**，並提供不需 TTY 的驗證模式（snapshot / 單幀輸出）；使用者回報「看沒出來」先查是否在非 TTY 環境跑。

## 2026-10-23 PreToolUse hook 的 `defer` 不是「不表態」，會讓背景 subagent 卡死
- 情境：WakaWaka 的 `pretooluse.mjs` 在 Claude Code auto mode 下，想把呼叫交給 classifier 審，回了 `permissionDecision: "defer"`。SwarmTide session 通報背景 subagent 一碰工具就結束。
- 錯誤/風險：主 session 收到 `defer` 會落回正常權限流程，看起來完全正常；背景 subagent 收到則把呼叫掛起等 resume，Agent tool 不會 resume，subagent 沒有 tool_result 也沒有回報就結束。本機 transcript：主 session 約 2,000 次全數正常，subagent 16 次全數掛起。問題存在超過一個月才被發現。
- 修正：要「交還 Claude Code」時 exit 0、stdout 不輸出任何東西（WakaWaka `dbf9613`）。
- 規則：**hook 不表態就什麼都不輸出，不要回 `defer`**；改了 hook 的決策行為，除了主 session，也要在背景 subagent 裡實測一次（transcript 出現 `hook_deferred_tool` 就是被掛起）。

## 2026-10-24 TUI 回報「沒更新 / 沒看到」，先查程序啟動時間、暫停與捲動狀態
- 情境：SwarmTide（rich Live 全螢幕儀表板）一天內三次被回報「畫面沒即時更新 / 沒看到新功能」。
- 錯誤/風險：三次原因都不是資料讀取——(1) 使用者在 Terminal.app 用觸控板往上捲，全螢幕畫面中滾輪捲的是一般畫面的緩衝區，上方露出 shell 舊內容、畫面像凍住；(2) 誤按空白鍵，暫停連帶停掉真實資料輪詢；(3) 程式碼改了，但使用者還在跑改版前啟動的程序。另外 rich Live 期間 `sys.stdout` 被換成代理，直接寫跳脫序列（開滑鼠回報）會被吃掉。
- 修正：開滑鼠回報（1000+1006）接管滾輪、序列寫 `sys.__stdout__`；暫停只作用在模擬；請使用者 `q` 重開。
- 規則：**收到「TUI 沒更新」先 `ps -o lstart` 比對程序啟動時間與最後 commit 時間**，再看截圖 / 錄影的 HUD（PAUSED？）與畫面是否被捲動；全螢幕 TUI 要接管滾輪，資料輪詢不要掛在使用者可暫停的時鐘上。

## 2026-10-31 zsh 不會對未加引號的變數做 word splitting
- 情境：Bash tool（zsh）裡用 `j='-H Content-Type:application/json'; curl $j ...` 送 API 寫入。
- 錯誤/風險：zsh 把 `$j` 當成單一參數，header 沒送出，7 個 POST/PATCH 全部無聲失敗（`curl -s` 也沒有輸出），差點誤以為已寫入。
- 修正：改用 shell function 並直接寫出 `-H 'Content-Type: application/json'`，加 `-w '%{http_code}'` 確認狀態碼。
- 規則：**zsh 下不要把多個參數塞進一個變數**（要拆就用 array `${=var}` 或 function）；寫入型 curl 一律帶 `-sS -w '%{http_code}'`，寫完再查 DB 確認。

## 2026-11-09 worktree 隔離的 subagent 不是從本地 HEAD 開分支
- 情境：tech-lead-mode 派 Ticket B（`isolation: worktree`），本地 main 已 ff 到 Ticket A 的 `51d0ee8`（未 push）。
- 錯誤/風險：executor 的 worktree 基底是 `a31b6df`（origin/main），沒有 A 層檔案；它依工單停下回報。之後用 SendMessage 授權 ff，但該 worktree 因「無變更」已被自動清掉，無處可做，只能重派。Round 2 也一樣是從 `a31b6df` 開始。
- 修正：工單加「第 0 步」：`git log -1` 確認基底，不符就 `git merge --ff-only <sha>`（預先授權），再 `git diff --name-only` 核對帶進來的檔案。
- 規則：**本地 main 領先 origin 時派 worktree executor，工單必含基底確認 + 預授權 ff**；executor 未改檔就停下時，worktree 會消失，補授權要重派，不要用 SendMessage 續跑。

## 2026-11-10 worktree 快照跑測試，依賴自身絕對路徑的測試會誤報
- 情境：project-review L1 在 HEAD 的 git worktree 快照跑檢查；冒煙測試拿 Agent_skill 跑 `bin/test-skill-usage.sh`。
- 錯誤/風險：原地跑通過、快照裡失敗 3 項——測試讀真實 `~/.codex/skills` farm，symlink 指回 `~/Agent_skill`，換到快照路徑就對不上。沙盒測試全綠也抓不到，只有對真實 repo 實跑才現形。
- 修正：試點專案避開此類測試（使用者選 a）；Floating `swift test` 在快照實跑 390 tests 全過才登記。
- 規則：**把專案登記進 project-review 前，先用 scratchpad 的登記表與報告目錄在快照上實跑一次**；原地過、快照不過 = 測試不 hermetic，不是專案壞了。

## 2026-11-20 push 到公開 repo 前沒檢查 commit author email
- 情境：使用者建好 GitHub 空 repo 要求搬入專案，直接 commit + push；事後使用者問「有沒有私人資料」才掃描。
- 錯誤/風險：檔案內容乾淨，但 commit author/committer 帶全域 git config 的個人 Gmail，已 push 到 public repo；要清除只能改寫歷史 + force push。
- 修正：回報使用者，提供「改 noreply + 改寫歷史」選項，未經同意不動。
- 規則：**第一次 push 到新 remote 前，先查 repo 是否 public，並跑 `git log --format='%ae %ce' @{u}..HEAD`（或全歷史）確認不是個人信箱；不是 noreply 就先問使用者。**
- 下沉：script——pre-push 檢查：`git log --format='%ae%n%ce' <range> | grep -v 'users.noreply.github.com\|noreply@anthropic.com'` 有輸出就警告並要求確認

## 2026-11-20 AppKit 選單列 App 沒有主選單時 ⌘V 無效
- 情境：SwiftPM 手刻的 accessory（LSUIElement）App，SwiftUI TextField 無法貼上。
- 錯誤/風險：⌘C/⌘V/⌘A/⌘Z 是靠主選單 Edit 項目的 key equivalent 送進 responder chain；沒設 `NSApp.mainMenu` 就全部失效，編譯與基本測試都抓不到。
- 修正：補 Edit 主選單（cut/copy/paste/selectAll/undo/redo）。
- 規則：**不用 Xcode 範本自建 AppKit App 時，啟動就裝 Edit 主選單**；驗收要實際測貼上。
- 下沉：架構——之後的 menu-bar App 範本內建 `installEditMenu()`；驗收清單加「⌘V 貼上」一項

## 2026-11-22 背景執行 codex exec 沒給 stdin，卡在等輸入 40 分鐘
- 情境：三路 codex 交叉驗證用 `&` 背景並行，其中一路沒有 pipe 輸入也沒有 `</dev/null`。
- 錯誤/風險：codex 印出「Reading additional input from stdin...」後一直等，外層 `wait` 跟著卡住；另兩路早已完成，整批結果被拖了 40 分鐘才拿到。沒有任何錯誤訊息，只看得到「沒有新輸出」。
- 修正：停掉該 task，補 `</dev/null` 重跑，數分鐘內完成。
- 規則：**非互動呼叫 codex exec 時 stdin 一定要有來源**——要嘛 pipe 資料，要嘛 `</dev/null`；背景並行時尤其要檢查每一路。
- 下沉：架構——T6 C4 的 `bin/codex-ro.sh` wrapper 在沒有 pipe 輸入時自動接 `</dev/null`，並固定帶唯讀旗標；文字規則擋不住，因為每次手寫指令都可能漏，只有讓所有呼叫都經過同一個入口才能讓錯誤不可能發生

## 2026-11-23 精簡 lessons 時只按「主題」歸納，條目裡的次要規則被丟掉
- 情境：T2 把 43 條教訓歸納進 R2／R7／R8 等去處，歸納表也逐條標了去處；codex 結案審查逐句比對後發現 5 條只搬了主規則。
- 錯誤/風險：10-07 被標在 R2，但 R2 引用它的是「先弄壞一次」，真正的規則「換規則重算要回到原始值」不見了；10-21、08-25、07-07、10-12 也各掉了半句。歸納表看起來每條都有去處，反而讓遺失更難被發現。
- 修正：五條補回 R7／R8／handoff 品質標準，歸納表下加補正註記（`396f2a5`）。
- 規則：**移除一條教訓前，它「規則」欄的每一個子句都要能在去處 grep 到對應文字**；只確認「主題對得上」不算歸納完成。
- 下沉：cop——歸納是語意比對（同一規則常被改寫成不同字句），regex 判不出；架構層也無法讓「刪除前比對」不可能被跳過。做法：精簡時對「移除條目 × 去處檔案」派冷啟動 reviewer 逐子句比對，本次 codex R1 即此形式

## 2026-11-23 NSPopover 關掉後 SwiftUI timer 動畫照跑，debug build 閒置吃 15–20% CPU
- 情境：WakaWaka 的 popover 閒置畫面有 Pac-Man 動畫（`Timer.publish(every: 0.14)` 推進 `@State frame`）。popover 關掉後 hosting view 還活著。
- 錯誤/風險：每秒約 7 次重新 layout 一個不在畫面上的視窗，開機 2.5 天累積 88 分鐘 CPU。看程式碼時以為 1 秒 poll 那類 timer 才是成本，實際上 `sample` 顯示 app 自己的 code 不到 1%，全在 SwiftUI display cycle。
- 修正：view model 加 `isPopoverShown`（`NSPopoverDelegate` 更新），timer tick 時不可見就不改 state（`bfb877c`），閒置 CPU 降到 <1%。
- 規則：**常駐 app 的 CPU 問題先 `sample <pid>` 再看 code**；另外，任何 timer 驅動的 SwiftUI 動畫都要綁可見性，popover／隱藏視窗裡的 view 不會自己停。
- 下沉：不能——架構：timer 綁可見性要寫在每個 view 裡，沒有共用範本可以內建；script：regex 判斷不了某個 `Timer.publish` 所在的 view 在不可見時會不會還活著；test：要量閒置 CPU，屬 profiling，不適合單元測試；cop：沒有固定的觸發點能強制喚醒。只能靠 code review 時注意 `Timer.publish` + `@State` 有沒有可見性守門

## 2026-11-23 改 noreply 後 `--reset-author` 沒改到任何 commit，也沒報錯
- 情境：全域 `user.email` 換成 noreply 後，對 Agent_skill 未 push 的 15 個 commit 跑 `git rebase --exec 'git commit --amend --no-edit --reset-author'`。
- 錯誤/風險：repo 層級 `.git/config` 還留著個人 Gmail，它的優先順序比全域高，所以改寫後作者照舊是 Gmail。rebase 正常結束、沒有任何警告，看起來就像改好了；如果沒有回頭查，下一次 push 會把個人信箱公開。
- 修正：`git config --unset user.email`（repo 層級）後重跑 rebase，再用 `git log --format='%ae / %ce' origin/main..HEAD` 確認每個 commit 都是 noreply。另外 3 個 repo 的 repo 層級 Gmail 一起移除。
- 規則：**改 git 身分前先跑 `git config --show-origin --get-all user.email`，確認實際生效的是哪一層**；改寫完一定要列出作者信箱逐筆核對，不能把「指令沒報錯」當成改好了。
- 下沉：script——Agent_skill 的 pre-push 信箱檢查（W6）會擋住非 noreply 的 commit；其他 repo 依使用者裁決不安裝

## 2026-11-23 codex 同時跑 7 個審查，大部分被 429 限流
- 情境：codex 用量恢復後，把 C1、C3、C5、W1–W5 的第二意見審查一次並行送出 7 個。
- 錯誤/風險：多數因 429 失敗，C5 只好改用 Claude subagent 審查，C1 到第三次單獨跑才成功。失敗的那幾個要逐個檢查輸出檔才知道沒有結果，並行並沒有省到時間。
- 修正：改成一次只跑一個，之後每個都成功。
- 規則：**codex 審查一次最多同時跑 1–2 個**；送出後檢查每個輸出檔確實有內容，429 的那個就單獨重跑，不要整批重送。
- 下沉：不能——架構：限流發生在服務端，wrapper 無法讓它不發生；script：並行上限寫死會隨服務端調整而失準；test／cop：問題只在執行期出現，靜態檢查看不到。若再發生，就讓 `bin/codex-ro.sh` 遇到 429 時以明確的 exit code 回報（屬可觀測性，不是攔截）

## 2026-11-24 只跑 install.sh 沒先 build，裝回兩週前的舊版還回報「已安裝新版」
- 情境：Floating v0.14.2 改了行程轉提醒的時間門檻，commit 後跑 `scripts/install.sh` 就回報裝好；使用者隔天早上看到還是提前轉。
- 錯誤/風險：`install.sh` 只把 `build/FloatingAgenda.app` 複製到 ~/Applications，不會重建；`build/` 停在 11/11，裝上去的仍是舊版。腳本照樣印「✅ installed」，`swift test` 綠燈也只證明原始碼對，證明不了裝上的 binary。結果舊版又寫入一次使用者資料（多建了一輪提醒）。
- 修正：`build.sh && install.sh`，比對 binary mtime 是剛剛，並實際觀察行為（06:37 啟動後未轉換）。
- 規則：**回報「已安裝」前，確認裝上的產物比最後一個 source commit 新**（看 binary mtime 或版本字串），不能只看安裝腳本的成功訊息；安裝腳本不含 build 時一律 `build && install` 串著跑。
- 下沉：script——install.sh 開頭比對 `build/` 執行檔 mtime 與 `git log -1 --format=%ct`，產物比 HEAD 舊就拒絕安裝並提示先跑 build.sh

## 2026-11-25 篩選開關做成「開啟才出現的一列」，同一頁出現兩種版面
- 情境：shopee 預購總覽要讓首頁「候補」卡直接看到候補。在三群 chip（待辦／進行中／結束）下方加了「只看候補 ✕」，只有網址帶 `only=waitlist` 時才渲染。
- 錯誤/風險：同一頁有篩選時多一列、沒篩選時少一列，使用者對照兩張截圖才發現版面不一致；切換時內容整塊往下跳，而且這個開關在沒開啟時根本看不到、找不到入口。驗證時只截了「篩選開啟」那一張，沒有跟預設狀態並排比較，所以自己沒發現。
- 修正：改成常駐在 chip 同一列的「#候補 N」toggle tag，開關只改樣式（藍框＋✕），不增減元素。
- 規則：**篩選／模式開關要常駐在固定位置，只用樣式表示開或關，不要用「條件成立才渲染」增減整列**；驗證 UI 狀態切換時，要把每一種狀態都截圖並排比較，不能只看新狀態。
- 下沉：不能——架構：沒有共用的「篩選列」元件可以強制常駐，各頁的篩選 UI 各自實作；script／cop：regex 分辨不出 `{cond && <div>}` 是正當的回饋訊息還是會讓版面跳動的開關；test：要比較多個狀態的截圖，屬視覺回歸測試，這個專案沒有。只能在驗證 UI 改動時照「規則」逐一截圖比較

## 2026-11-27 更新 Command Line Tools／SDK 後重建，原本正常的 SwiftUI 版面整塊下移
- 情境：QuickTranslate 為了用 FoundationModels，把 CLT 從 16.4 升到 27.2，之後照常改功能、build、安裝。使用者截圖回報版面壞掉：頂端語言列沒和關閉鈕同一行、底部快捷鍵提示被切掉。
- 錯誤/風險：視窗是 `.fullSizeContentView`＋透明標題列，新 SDK 會替標題列保留 safe area，把整個固定高度的 VStack 往下推。程式碼沒改那段，但換了 SDK 重編後行為就變了。agent 沒有螢幕錄製權限、截不到圖，只能靠「build 成功」回報，所以沒發現。
- 修正：根 view 加 `.ignoresSafeArea()`，底部提示加 `lineLimit(1)`＋`minimumScaleFactor`。
- 規則：**升級 Xcode／CLT／SDK 後第一次重建，即使沒改 UI 也要目視（或截圖）確認版面**；agent 無法截圖時要明說「版面未驗證」並請使用者看。
- 下沉：不能——架構：safe area 行為由 SDK 決定，程式碼看不出差異；script：可以在 build.sh 記錄 SDK 版本、版本變動時印提醒，但判斷版面對不對仍要靠人眼；test：專案沒有 UI 快照測試

## 2026-11-29 攔截第三方網頁資料時先猜管道，連兩版都攔不到
- 情境：Netflix 雙字幕擴充。舊版 netflix-dual-sub 只 hook `JSON.parse`，攔不到 manifest；重寫的 v0.1.1 推測是 XHR `responseType=json`，補上後實測仍攔不到。
- 錯誤/風險：agent 無法登入 Netflix 實測，每一版都只是「猜資料走哪條管道 → 請使用者測 → 失敗」，而且舊版的 console 診斷要使用者自己開 DevTools 才看得到、回報很零碎。
- 修正：v0.1 就把各管道命中次數、Worker、播放器 API、字幕檔 XHR 收進面板的「複製診斷資訊」。使用者貼一次就證實 manifest 不經任何 JS 管道，但字幕檔走主執行緒 XHR、播放器 API 可用 → v0.2 改路線，一次成功。
- 規則：**改造無法自行實測的第三方頁面時，第一版就要附一鍵匯出的診斷，把所有候選管道「有沒有看到資料」都量出來**；拿到診斷才決定路線，不要依推測連改多版。
- 下沉：不能——架構：每個目標網站的候選管道都不同，沒有共用的攔截框架；script／test：本機無法重現對方的登入環境，只能靠使用者回傳診斷。可沿用 ~/tools/netflix-dualsub 的 `diag` + popup 複製模式當範本

## 2026-11-30 CLT 升到 macOS 27.2 SDK 後，SwiftUI 專案 `swift build` 全面失敗
- 情境：Floating 加完功能要 build，`swift build`（預設 swiftbuild 與 `--build-system native` 都試過）在沒動過的檔案報 `external macro implementation type 'SwiftUIMacros.StateMacro' could not be found ... plugin for module 'SwiftUIMacros' not found`。11/24 還能 build，期間 CLT 被更新（同 2026-11-27 那條的 27.2 升級）。
- 錯誤/風險：27.2 SDK 的 `@State` 改成 macro，但 Command Line Tools 只附 `libObservationMacros`／`libSwiftMacros`，沒有 SwiftUIMacros 外掛 → 只要有 `@State` 就編不過；在 Claude Code sandbox 內還會再疊一層 nested sandbox 失敗，容易誤判成權限問題。
- 修正：安裝完整 Xcode，`sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`；build 在 sandbox 外跑。
- 規則：**SwiftUI 專案出現 `plugin for module 'SwiftUIMacros' not found`，先看 `xcode-select -p` 是不是 CLT**；是的話直接請使用者裝 Xcode，不要在 build system 旗標上繞。
- 下沉：script——build.sh 開頭檢查 `xcode-select -p` 含 `CommandLineTools` 且 `xcrun --show-sdk-version` 主版本 ≥ 27 時 `exit 1`，提示裝 Xcode 並執行 `sudo xcode-select -s /Applications/Xcode.app/Contents/Developer`（尚未做）。架構做不到：缺 SwiftUIMacros 外掛是 Apple 工具鏈的發行內容，專案程式碼結構消除不了（不可能不用 `@State`），只能在 build 入口擋

## 2026-12-14 macOS App 功能做完只跑 `swift build`/`swift test`，沒裝進使用者實際在跑的 App
- 情境：Floating 新增「每天複製行程到 Google」，`swift build` 與 416 個測試都過，回報「做好了」。隔天使用者問為什麼沒自動同步——實際在跑的是 `~/Applications` 裡 11-30 的舊 build。
- 錯誤/風險：`swift build` 只產生 `.build/debug`，`scripts/install.sh` 只複製 `build/` 現有產物；兩步都沒跑，使用者那邊完全沒有新功能，還以為是功能壞了。
- 修正：`bash scripts/build.sh && bash scripts/install.sh`，並用 `strings <已安裝執行檔> | grep <新設定 key>` 確認裝上的是新版。
- 規則：**會常駐執行的 App，回報完成前要嘛自己 build＋install 並驗證已安裝的執行檔含新 code，要嘛明講「尚未安裝，要跑 X 才生效」**；不能只報測試通過。
- 下沉：script——唯讀比對 `python3 ~/Agent_skill/bin/verify-app.py binary <build 執行檔> <已安裝執行檔>`，不一致 exit 1（用法見 `coding-workflow-core/references/app-verification.md`，SKILL.md Phase 4 引用）。架構做不到：build 與 install 分開是刻意的，install 會關掉使用者正在用的 App，不自動跑

## 2026-12-17 Codex CLI 與 App Server 可能是不同版本
- 情境：核對 Astra 支援與本機設定。
- 錯誤/風險：獨立 CLI 為 0.159.0，App Server 已是 0.178.0。只看其中一方會誤判另一方的可用功能。
- 修正：獨立執行 `codex update`，再以 `codex --version` 與本機 CLI 載入檢查確認。
- 規則：分開核對 PATH 的 CLI、實際執行程序與模型清單。設定檔與快取不能證明本次推論使用的模型。
- 下沉：script，兩個客戶端各自安裝更新，無法靠目錄架構保證同步。診斷時可比對 `command -v codex`、`codex --version` 與當前 App Server 的執行檔版本。

## 2026-12-17 macOS 原生選單截圖與鍵盤焦點驗證
- 情境：Floating 的 SwiftUI 選單含原生 Picker、Toggle、Menu，詳細設定使用獨立 NSWindow。
- 錯誤/風險：ImageRenderer 產生的 PNG 有尺寸但控制項是佔位符。只用 RunLoop 等候的臨時視窗未取得焦點，模擬點擊沒有切換頁面。
- 修正：以 NSHostingView.cacheDisplay 擷取原生控制項，在 NSApp.run() 下確認 isActive、isKeyWindow，實測六個側欄項目都能切換。
- 規則：驗收原生控制項要看圖中實際文字與按鈕，模擬點擊前確認測試視窗焦點，點擊後檢查目標狀態。
- 下沉：架構，Floating 的 DevSnapshot.renderMenuPreviews 已改走 NSHostingView，執行 --snapshot 後檢查 menu-light 和 menu-quicklaunch-dark。

## 2026-12-18 Draw Things 的滑桿值可能未寫入配置
- 情境：用 macOS Accessibility 新增 Draw Things 1.20260520.0 的本地配置。
- 錯誤/風險：設定 AXSlider 回傳成功，但數字按鈕和匯出的配置仍保留舊值。此版繁中 copy_configuration 與 paste_configuration 的標籤對調。
- 修正：比對英文及繁中 Localizable.strings，按實際功能修改配置 JSON 並還原剪貼簿。切換配置再載入，核對數字按鈕和匯出值。
- 規則：第三方 App 經由 AX 寫入後，重載並獨立讀取持久化參數，避免只驗證剛寫入的控制項。
- 下沉：script，第三方 App 的資料綁定無法在自身架構修正。自動化工具可比對重新匯出的 width、height、steps、guidanceScale、loras 與目標值，不符即停止。

## 2026-12-19 對抗驗證時順手修 LOW 反而製造新 HIGH
- 情境：query-codemap 修正與 Codex 多輪對抗驗證（第 3–13 輪），TS/TSX 手寫 tokenizer 的泛型 / JSX 判斷。
- 錯誤/風險：每輪把 Codex 的 LOW 一起修，修法是擴大啟發式（全域同名結束標籤、更寬的泛型白名單），下一輪就找到 R(n) 新回歸的 HIGH；第十輪阻擋項從 3 增到 9。「`<T>` 是泛型還是 JSX」換了三種做法，每種都修好舊反例、帶出新 HIGH。
- 修正：依 R4 停下問使用者，選「凍結收斂」：只保留局部、確定的訊號，判斷不了就照舊行為；長尾寫進 SKILL.md 已知限制並附可觸發的補查條件，第十三輪雙方一致通過。
- 規則：對抗驗證每輪只修阻擋項（以「實際機率 × 後果」判）；LOW 預設列已知限制，不順手擴大啟發式。同一子問題換過兩種做法仍出新 HIGH，就停下問要凍結還是換架構（例如改用真正的 parser）。新規則避免依賴檔案其他位置的內容（全域訊號會讓無關程式互相影響）。
- 下沉：script，每輪新增 `bin/test_codemap_roundN.py`，並確認它在上一版必定失敗（重建舊版 bin 跑一次），回歸才有客觀證據。

## 2026-12-19 巡檢腳本攔截 POST 造成假錯誤；truncate 裁掉 ::after 點擊層
- 情境：shopee 前端全頁 UX 巡檢，Playwright 攔截所有非 GET `/api/**` 回 `{}` 以保護 live DB；手機點擊範圍用 `::after` 透明層擴大。
- 錯誤/風險：批次調價頁顯示「預覽失敗：Cannot read properties of undefined」，差點回報成 bug，實為唯讀的 POST preview 被 mock 回 `{}`。另外 `::after` 點擊層套在有 `truncate`（overflow:hidden）的連結上會被裁掉，點擊範圍沒有變大。
- 修正：查後端確認該 POST 只計算不寫入，單獨放行後重測無錯。truncate 的連結改用 `py-3 -my-3` 擴大點擊範圍，並以 elementFromPoint 在中心 ±20px 實測命中。
- 規則：mock 攔截後出現的錯誤，先比對是否發生在被攔截的請求上再下結論；擴大點擊範圍要實測命中點，不能只看 class 有沒有加上。
- 下沉：script，巡檢腳本的非 GET 白名單明列唯讀端點（如 `*/preview`），錯誤輸出標註是否來自被 mock 的請求。

## 2026-12-20 SwiftUI 預覽通過仍可能開出只有標題列的 AppKit 視窗
- 情境：WakaWaka Dashboard 的 SwiftUI 預覽與資料測試皆通過，從選單列開啟時實際 NSWindow 只有 1 × 28 點。
- 錯誤/風險：NSHostingController 關閉自動尺寸後直接裝入視窗，AppKit 採用近零的內容尺寸，並把錯誤 frame 存到下次啟動。
- 修正：安裝前設定 host.view.frame，安裝後套用內容尺寸與下限。已保存的尺寸無效時恢復預設並置中，合法尺寸則保留。
- 規則：變更 hosting 或視窗尺寸時，從實際入口開窗，檢查內容範圍、縮放與關閉重開，另覆蓋先前存下的失效尺寸。
- 下沉：架構。UsageDashboardWindowController.installContent 統一處理尺寸，由 DashboardWindowTests.installingDashboardRecoversCollapsedFrameAndKeepsUserResize 驗證。

## 2026-12-20 `tsc -p .` 在 project references 架構下什麼都不檢查
- 情境：shopee 前端（Vite 範本），根 `tsconfig.json` 為 `"files": []` 加上 references，多個 session 都用 `npx tsc --noEmit -p .` 當型別檢查。
- 錯誤/風險：指令永遠 0 錯誤、秒回，實際沒有編譯任何檔案；先前回報的「tsc 通過」全部無效，型別錯誤只會在 build 或執行時才發現。
- 修正：改用 `npx tsc --noEmit -p tsconfig.app.json`，馬上抓到刪 prop 後殘留的呼叫端錯誤。
- 規則：專案根 tsconfig 有 `references` 或 `files: []` 時，型別檢查要指名子專案（或 `tsc -b`）；第一次跑時故意放一個型別錯誤確認檢查器真的會報錯。
- 下沉：script，detect-stack 偵測到根 tsconfig 為 references-only 時，輸出正確的檢查指令。

## 2026-12-20 分多個 commit 時，依賴新檔案的 commit 排在新檔案之前
- 情境：shopee 一次累積的大改動拆成 3 個 commit（新增商品頁、首頁、共用元件＋列表），先 commit 了只動頁面的兩個。
- 錯誤/風險：前兩個 commit 引用的 `PageCard`／`StatusTabs` 在第三個 commit 才加入，單獨 checkout 會編譯失敗，`git bisect` 會在這裡壞掉。
- 修正：`reset --soft` 回基底，依「共用元件 → 使用它的頁面」重排 commit，再用 `git worktree` 逐一 checkout 每個 commit 跑 tsc + eslint 確認。
- 規則：拆 commit 前先看新增檔案被誰引用，被依賴的放前面；拆完用 worktree 逐 commit 驗證（不碰工作目錄，避免 live DB 等追蹤檔被切換）。
- 下沉：script，commit 後可跑「逐 commit worktree 型別檢查」小腳本。

## 2026-12-20 手機版清單用 flex-wrap 堆疊，每列換行位置不同而上下對不齊
- 情境：shopee 共用清單元件，桌機用 CSS grid 對齊欄位，手機改成 `flex flex-wrap` 堆疊。
- 錯誤/風險：每格寬度跟著內容長短走，「加入出庫」、狀態等在每一列落在不同位置；只截一兩列看起來正常，使用者滑多列才發現。
- 修正：手機也用 grid，改成固定等寬欄（`repeat(n, minmax(0,1fr))`），名稱 `col-span-full`，欄名放值上方，空格子傳 null 並 `max-md:empty:hidden`。
- 規則：要跨列對齊的清單，手機也用固定軌道的 grid，不用 flex-wrap；驗證時量多列每格的 left，跨列應只有 n 個不同的 x 值。
- 下沉：script，版面巡檢腳本加「跨列 left 值集合」檢查。

## 2026-12-22 共用 pre-commit 不能從一支工具推斷其他工具也存在
- 情境：下游 repo 有 skills/index.json 和可執行的 validator，但沒有 bin/sync-correction-rule.py。
- 錯誤/風險：修改 AGENTS.md 時，hook 嘗試執行不存在的同步腳本，誤擋提交並中斷後續檢查。
- 修正：只在同步腳本存在時執行該項檢查，其餘測試照跑。
- 規則：共用 hook 每個選用檢查都要獨立確認依賴，涵蓋只安裝部分工具的情境。
- 下沉：script，無法要求每個下游安裝完整工具集。hooks/pre-commit-audit.sh 以 -f 判斷，bin/test-pre-commit-audit.sh 的 downstream-validator 案例驗證正常放行與其他測試失敗仍攔截。

## 2026-12-22 憑記憶斷言「Opus 5.6 不存在」，實際前一天已發布
- 情境：使用者問為什麼 `/model` 清單沒有 Opus 5.6。
- 錯誤/風險：沒有搜尋就照訓練資料回答「這個模型不存在」，但 Opus 5.6 在 2026-12-21 已經發布（晚於知識截止日）。claude-api skill 的觸發條件「never answer from memory」也被略過。
- 修正：WebSearch 確認已發布，重新回答清單沒有它的原因（Claude Code 版本／方案開放）。
- 規則：模型或產品的版本、發布、價格、是否存在，一律先搜尋或查官方文件再回答並附來源；知識截止日之後的事不能憑記憶判定「不存在」。
- 下沉：script。`bin/freshness-guard.py` 掛在 `~/.claude/settings.json` 的 UserPromptSubmit，比對到版本化產品名或時效關鍵字就注入「先 WebSearch」提醒；`bin/test_freshness_guard.py` 修正前 FAILED、修正後 OK。架構層做不到：harness 無法阻止模型直接生成回答，只能在送出前注入上下文。（2026-12-23 更正：回答後可用 Stop hook 要求補查，見 ADR-041。）

## 2026-12-22 先查再答不限於模型版本，涵蓋所有外部事實
- 情境：上一條修正只針對模型版本，使用者指出新聞等其他外部事實也一樣。
- 錯誤/風險：只靠關鍵字觸發，換個說法的新聞或事件問題就漏掉，又會憑記憶回答。
- 修正：`freshness-guard.py` 改成每個 prompt 都注入通用的「先查再答」規則，命中關鍵字時加強標示。
- 規則：答案取決於 repo 和對話以外的事實時（新聞、事件、發布、版本、價格、文件、API、人物、公司、法規），先搜尋或讀官方文件再回答並附來源。
- 下沉：script。`bin/test_freshness_guard.py` 加入新聞類案例，並檢查一般 prompt 也會收到通用規則；擴充前 FAILED、擴充後 OK。只靠關鍵字（前一版）做不到，因為說法無法窮舉，所以改成每個 prompt 都注入。

## 2026-12-23 估算腳本裡的價格比例沒查證，報告也沒標示
- 情境：為瘦身方案估算可省用量，用腳本重播 30 天 transcript。
- 錯誤/風險：快取讀取價憑記憶設成 0.1 倍，官方價 Opus 5.5／5.6 是 0.05 倍。B 層「3–4%」實際約 5%。另外「刪光常駐規則約省 12%」重算只有約 6%，用舊比例也是 6.5%，對話紀錄裡找不到 12% 的計算過程。當時「先查再答」的提醒每則都有注入，仍然漏掉，因為假設藏在腳本裡。
- 修正：讀官方定價頁重算，更正 ADR-040 與 `idle-session-guard.py` 的說明，並向使用者更正。
- 規則：腳本與估算用到的外部數字（價格、比例、稅率、上限）同樣要先查並附來源；查不到就在該數字旁標「未查證」。報告中的每個數字都要對得回一次實際計算。
- 下沉：script。`freshness-guard.py` 的規則納入這兩點，`bin/test_freshness_guard.py` 修正前 FAILED、修正後 OK。這仍是提醒，不能保證模型照做；回答後的檢查見 ADR-041，但它也抓不到藏在腳本裡的假設。

## 2026-12-23 修改失敗卻照樣提交，提交訊息寫了沒做到的事
- 情境：同一次指令裡先用 Python 改檔，再 `git add` 與 `git commit`。
- 錯誤/風險：系統 Python 沒有 `tomllib`，改檔中途失敗，後面的提交照跑，訊息卻寫「已更正」。
- 修正：重跑修改，確認內容後修正那筆還沒 push 的提交。
- 規則：改檔與提交分兩次指令；一定要放一起時用 `set -e`，提交前先確認預期的內容真的在暫存區。
- 下沉：文字。提交訊息與內容是否相符需要語意判斷，pre-commit 無法判定。

## 2026-12-25 回報「測試全部通過」，其實只跑了 `bin/`
- 情境：每批改動後用自己寫的腳本跑測試，回報「39 個測試檔全部通過」。
- 錯誤/風險：腳本只掃 `bin/`，漏了 `skills/investing/` 的 20 個檔，連續幾次回報都沒發現，寫交接檔時才查到。補跑後全過，但中間若有紅燈不會有人知道。
- 修正：改用 `git ls-files` 列出全部測試檔再跑，指令在 `memory/handoff-20261225.md`。
- 規則：說「全部通過」之前，先數 repo 共有幾個測試檔，跑的數量要對得上；對不上就寫明哪幾組沒跑。
- 下沉：script，單一測試入口，列出全部測試檔並印總數。架構層做不到，測試分散在兩個目錄，沒有共同的 runner。尚未實作，待使用者決定。
