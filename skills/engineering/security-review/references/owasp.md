# OWASP 整體合規評估

重大版本上線前、security sprint、或要交正式合規報告時用。單一 PR 的掃描用 `backend.md` / `frontend.md`。

**先查官方清單再開始**：[OWASP Top 10](https://owasp.org/Top10/)。下表為 2025 版（2026-12-23 查證），
改版時以官方為準。

| # | 項目 | 怎麼查 |
|---|------|--------|
| A01 | Broken Access Control（含 SSRF） | `backend.md` A01 |
| A02 | Security Misconfiguration | `backend.md` A02 |
| A03 | Software Supply Chain Failures | `npm audit --json`、`pip-audit --format json`；lockfile 有進 git；CI 用的 action / image 有釘版本 |
| A04 | Cryptographic Failures | `backend.md` A04；grep `MD5\|SHA1\|createHash\|Math.random` |
| A05 | Injection | `backend.md` A05、`frontend.md` Step 1；grep `eval(\|exec(\|spawn(` 與 raw query |
| A06 | Insecure Design | 關鍵流程有沒有濫用情境的考量：重放、競態、繞過步驟、額度與次數上限 |
| A07 | Authentication Failures | `backend.md` A07 |
| A08 | Software or Data Integrity Failures | 反序列化外部資料、未驗簽的 webhook 與自動更新 |
| A09 | Security Logging and Alerting Failures | 認證失敗、刪除、權限變更有 audit log（user id、ip、時間、動作），log 不含密碼與 token，異常有人會收到通知 |
| A10 | Mishandling of Exceptional Conditions | `backend.md` A10 |

## 輸出格式

```
## OWASP Top 10 合規報告
應用程式：<name>　版本：<version>　日期：<date>　清單版本：OWASP Top 10:<year>

| # | 項目 | 狀態 | 風險 | 證據 |
|---|------|------|------|------|
| A01 | Broken Access Control | 🔴 需修復 / 🟡 部分合規 / 🟢 合規 / ⚪ 未檢查 | High | <檔案:行號或指令輸出> |

需立即修復（Critical / High）：
建議改善（Medium / Low）：
下次審查重點：
```

沒查的項目標 ⚪，不可寫成合規。
