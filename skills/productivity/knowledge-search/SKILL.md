---
name: knowledge-search
description: |
  知識檢索，--source 決定搜哪裡：knowledge（repo 規範庫）、vault（Obsidian 筆記）、both（預設）。片段一律標來源路徑，沒命中就明說沒有。 觸發：查知識庫、rag、查一下我們的規範、這個我們有沒有記錄、有沒有相關規範、查我的筆記、Obsidian 有沒有記錄、之前有記過嗎、查歷史筆記
metadata:
  trigger: 需要先查既有知識（repo knowledge/ 或 Obsidian vault）再回答時觸發
  version: "1.1"
  last_updated: "2026-12-25"
---

# Knowledge Search（知識檢索）

> 由 `rag-search`（repo 知識庫）與 `obsidian-query`（個人 vault）合併而成。
> 兩者的差別只有「搜哪個目錄」，流程完全相同，因此收成一個 skill 加一個 `--source` 參數。

---

## Phase 0：決定 source

| 使用者說的 | source |
|-----------|--------|
| 查知識庫、我們的規範、這個有沒有記錄、rag | `knowledge` |
| 查我的筆記、Obsidian 有沒有、之前有記過嗎、查歷史筆記 | `vault` |
| 沒指定來源 | `both`（預設）|

| source | 搜尋根目錄 | 內容性質 |
|--------|-----------|---------|
| `knowledge` | `~/Agent_skill/knowledge/` | 專案共用規範與模式，跟著 repo 版控 |
| `vault` | `$OBSIDIAN_VAULT_PATH` | 個人筆記與歷史決策，含 mentor 存入的學術節點 |

**衝突時 vault 贏**：個人筆記代表使用者實際採用的做法，與通用規範不同時照 vault，並主動說明差異。

---

## 前置：vault 設定由 script 讀取

`knowledge-grep.sh` 會自己讀 vault 設定，不必先設變數。缺設定時：

- `vault`：exit 2，stderr 列出設定步驟，轉述後停止。
- `both`：**不是錯誤**，降級成只搜 `knowledge/`，並在輸出中說明「vault 未設定，本次只涵蓋 repo 知識庫」——**必須說**，否則使用者會以為筆記裡真的沒有。

---

## Phase 1：萃取關鍵字

從問題提取 2–4 個核心關鍵字，中英都試（技術詞優先英文）。

```
問：「Docker 容器要怎麼設定環境變數？」
→ Docker、環境變數、container、env
```

**不要直接把整句話拿去 grep**——那幾乎必然 0 命中。

---

## Phase 2：搜尋

```bash
# --source 填 Phase 0 判定的值，每個關鍵字各用引號包住
~/Agent_skill/bin/knowledge-grep.sh --source both --top 5 "關鍵字1" "關鍵字2" "關鍵字3"
```

輸出是命中檔案的完整路徑，一行一個，命中越多關鍵字排越前面。關鍵字當字面字串比對、不分大小寫。

exit code：0 有命中／1 無命中／2 設定或讀取錯誤——照 stderr 回報，**不得當成「查無記錄」**。

無命中 → 拆分關鍵字再搜一次；仍無命中 → 明確告知「查無記錄」，改用一般知識回答並標注。

---

## Phase 3：讀取命中片段

```bash
# 每個要讀的檔案跑一次：路徑貼 Phase 2 輸出的那一行，關鍵字和 Phase 2 用同一組
grep -iF -A 5 -B 2 -e "關鍵字1" -e "關鍵字2" -e "關鍵字3" "<命中檔案的完整路徑>" | head -20
```

**上限：最多 3 個檔案、每檔最多 2 個片段**，避免 context 爆掉。命中 > 5 筆時只取跨關鍵字命中次數最多的 3 筆。

---

## Phase 4：組合輸出

每則資訊都標來源路徑，來源以外的補充明確分開。

**repo 知識庫命中：**
```
📚 來源：knowledge/<路徑>
<整理後的片段>

（片段不足以完整回答時補一句「以下為模型補充，非知識庫內容」）
```

**vault 一般筆記命中：**
```
📓 從 Obsidian 找到相關筆記：
  • Docker 設定筆記（knowledge/tech/2026-06-30-docker-notes.md）
    → 上次記錄：使用 .env 檔搭配 --env-file 旗標

以下回答結合歷史筆記與當前知識：
```

**vault 學術筆記命中**（含 `#academic` 標籤，由 mentor-* 存入）：
```
📚 從 Obsidian 找到學術筆記：
  • 多巴胺與動機迴路（knowledge/neuro/2026-06-30-dopamine.md）
    最高確定性：✅
    → 核心機制：多巴胺是預測與渴望系統，非快樂本身
    → 文獻：Schultz et al.（1997）✅、Twenge et al.（2018）⚠️
    → 深化問題（未解）：戒除手機設計策略應如何改變？

以下回答結合歷史學術筆記與當前知識：
```

**`both` 兩邊都命中**：先列 vault（個人的優先），再列 knowledge，衝突處明講「你的筆記跟通用規範不同，我照你的」。

---

## Checklist

```
[ ] source 已判定（both 為預設，vault 不可用時已降級並說明）
[ ] 關鍵字是萃取出來的，不是整句話
[ ] grep 真的執行過，不是從記憶回答
[ ] 每則資訊都標了來源檔案路徑
[ ] 無命中時明確告知，沒有假裝查到
[ ] 回答長度合理（單一 source 不超過 300 字）
```
