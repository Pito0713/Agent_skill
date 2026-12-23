# Skill 體檢 V2

排程只跑 `bash bin/skill-health.sh`（A 層），B 層用 `/skill-health` 或 `--with-review` 手動執行（ADR-040）。先用獨立目錄測試，避免覆蓋同日報告。

```bash
reports=$(mktemp -d)
SKILL_HEALTH_REPORT_DIR="$reports" SKILL_HEALTH_NOTIFY=off bash bin/skill-health.sh
python3 -B -m unittest discover -s bin -p 'test_skill_health*.py'
bash bin/test-skill-health.sh
```

## V2.1　資料完整性

A5 檢查兩份索引的路由，A9 掃 SKILL.md 的 repo、bin 與 skill 內 scripts 引用。B 層須依 `bin/skill-health-review.md` 順序輸出三節與完成行。驗證器比對發現、證據定位格式、信心和筆數。格式錯誤標為審查失敗，保留 A 層結果。證據所述內容仍需核實。

## V2.2　問題追蹤

每日 Markdown 末行保留機器可讀快照。舊版報告可供檢查項目比對，沒有問題 ID 的歷史不回推個別問題。ID 由檢查代號和穩定鍵的 SHA-256 前 16 碼組成。路徑檢查依明細分開，A8 忽略行數變動。B1、B2 使用模型提供的識別鍵，改鍵會被當作新問題。

- 同日重跑以昨天以前的資料為基準。每個日期只保留最後一次結果。同日已手動跑過 B 層時，再跑 A 層請指定獨立目錄，避免取代 B 層資料。
- 新增、持續、已解決、再次發生依觀測更新。略過或檢查崩潰保留未複查狀態。B1 為全量審查，B2 為增量審查（基準是上一份有成功執行 B 層的報告），B2 沒出現不自動結案。歷史中斷時不推定已解決。
- 可在報告目錄放 `feedback.json`。以報告的 ID 為鍵，日期對應該問題最後出現的 `last`。只接受 `confirmed`、`false_positive`、`resolved`。裁決只在日期相符時套用，不讓舊裁決壓過新發現。工具不自動改裁決檔。

```json
{"B2-0123456789abcdef":{"last":"2026-12-18","verdict":"resolved"}}
```

## V2.3　路由和依賴

`bin/skill_health_contracts.json` 以各 skill 的正例、常見反例和歧義提示作為回歸基準。A11 使用正規化後的最長觸發詞，平手時核對提示及優先順序。常駐的 coding-workflow-core 及由 debug-flow 內部載入的 debug 免正例。這只衡量指定樣本。

A12 分開檢查已登記的 skill 依賴、Markdown shell 指令和自動化腳本呼叫點。新增接線時補登合約和實跑測試。靜態檢查能排除註解與部分不可執行區塊，無法證明所有分支可達、外部排程已安裝或 App 狀態。測試使用暫存 repo 及假 Claude 驗證實際報告流程。

## V2.4　趨勢與誤報

報告採最近 26 份可讀的每日快照（含本次），標出起始日期和讀檔時略過的損壞份數。固定開場成本取 A6 已量測的 bytes。當日 A6 無法量測時不顯示歷史差額。B 層以 Claude CLI JSON 的 usage 為準，分列輸入、輸出、快取讀取與寫入及各自樣本數。缺欄位不補零，不推算帳單金額。原有純文字 wrapper 仍可使用。

重複問題指同一 ID 在至少兩份報告中實際出現。復發按重新開啟的事件數計算。誤報率僅取窗口內有人工判定的「ID、最後出現日期」組合，分子為 false_positive，分母為 false_positive 加 confirmed。resolved 只用於結案。沒有人工判定時不提供百分比。這項比率受人工選樣影響，無法推論其餘問題的誤報率。

## V2.5　自動回歸與修正建議

每次產生報告時，自動從問題歷史建立 `regressions` 測試資料，固定規則依檢查代號選擇建議。A 層針對當日仍出現的問題報失敗，既有問題未再出現且本次有覆蓋時通過。B 層新線索交給人判斷，明確確認存在才標失敗。判為誤報的那一次排除計算，下次重新出現會重新檢查。偵測到檢查中斷或缺資料時不推定通過。

以下命令針對指定快照產生並執行 unittest。它會依問題狀態重新判定，忽略報告中先前記錄的測試結果。要驗證程式修改，先跑新體檢再對新報告執行。執行過程不會把模型文字轉成程式或自動修改 repo。

```bash
python3 -B bin/skill_health_regressions.py "$HOME/.agent-reports/skill-health/$(date +%F).md"
```

| 回傳碼 | 意義 |
|---|---|
| 0 | 目前範圍內沒有失敗或待驗證項目，包括正常的零案例與已判誤報 |
| 1 | 至少一項回歸失敗 |
| 2 | 待人工複核、檢查中斷、無法驗證或只有舊版報告 |

`skill-health.sh` 維持原有只出報告的 exit 0 契約。CLI 重播檢查的是快照中記錄的狀態，無法獨立證明實際 App、模型選擇、程式呼叫或人工裁決是否正確。缺少 ID 的 V1 報告只參與可比較的歷史量測。

## 2026-12-18 分階段驗證紀錄

每階段用獨立 Claude CLI 對話（回傳模型 claude-opus-5-5）靜態推演反例，停用工具並關閉對話保存。由本機測試具體重現並驗證修正。以下為代表性反例，完整測試在 bin 目錄。

| 階段 | Claude 反例及採取的修正 | 本機驗收 |
|---|---|---|
| V2.1 | 無發現後藏問題、網址充當證據、中文邊界與副檔名、巢狀觀測。補格式及路徑檢查。Claude 對 exit 11 的疑慮經 shell 映射與整合測試排除 | Claude21Tests、ValidationTests |
| V2.2 | Unicode 換行切斷快照、歷史中斷及日期格式混用。以 LF 分隔，資料缺口不推定結案，要求完整 ISO 日期 | Claude22Tests、LifecycleTests、三個日期的暫存報告 |
| V2.3 | 分流勝者相反、否定句提到 skill、heredoc 內的假呼叫。比對優先順序、依賴定位與指令上下文 | Claude23Tests、ContractTests、改壞索引與入口的整合測試 |
| V2.4 | V1 夾帶未驗證欄位、損壞樣本覆蓋、A6 當日失敗卻沿用舊差額。隔離舊欄位，標記覆蓋並要求當日量測 | Claude24Tests、TrendTests、9 份歷史報告回讀 |
| V2.5 | 當次誤報仍報失敗、已結案的模型問題卡住重播、乾淨零案例誤判。區分排除、未複查、已結案及未知檢查代號 | Claude25Tests、RegressionTests、實跑 CLI 修正前 exit 1 與修正後 exit 0 |

獨立目錄實跑一次 Claude B 層，解析 3 條中信心與 3 條低信心。用該輸出回放 V2.5 得到 6 條待複核，模擬隔天只跑 A 層，6 條皆保留為未複查。測試期間不會覆蓋正式排程報告。
