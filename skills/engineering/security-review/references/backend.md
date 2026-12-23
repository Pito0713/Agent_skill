# 後端安全掃描

PR / commit 前、或懷疑某個後端功能有漏洞時用。**只讀不改**，不輸出合規表格（那是 `owasp.md`）。
瀏覽器端問題改用 `frontend.md`。基本規則見 `rules/security.md`，這裡只列逐項要查的。

編號依 [OWASP Top 10:2025](https://owasp.org/Top10/2025/)。

```
A01 Broken Access Control
[ ] 每個 endpoint 都有認證，也有授權（不只認證）
[ ] 水平越權：user A 拿不到 user B 的資源（查 req.params.id 有沒有比對本人）
[ ] 垂直越權：admin 功能有 role check
[ ] 敏感操作有二次確認或額外驗證
[ ] SSRF：伺服器會去抓的外部 URL 有白名單
[ ] Path traversal：檔案路徑有驗證，擋得住 ../

A02 Security Misconfiguration
[ ] production 錯誤訊息不含 stack trace、debug mode 關閉
[ ] HTTP security headers 有設；CORS 不是 wildcard
[ ] 沒有不必要的 service / port 對外

A03 Software Supply Chain Failures
[ ] npm audit / pip-audit 無 high、critical

A04 Cryptographic Failures
[ ] 無 hardcoded secrets，也沒進過 git history 或 log
[ ] 密碼用 bcrypt / argon2，不是 MD5 / SHA1
[ ] 傳輸用 TLS、敏感資料儲存有加密
[ ] token 等隨機值用 crypto 等級的亂數，不是 Math.random

A05 Injection
[ ] SQL 用 parameterized query 或 ORM；raw query 逐一看
[ ] exec / spawn / eval 沒有直接拼接使用者輸入
[ ] 輸出有 escape，innerHTML 有 sanitize

A07 Authentication Failures
[ ] 有 brute force 防護（rate limiting）
[ ] 登出後 session 失效；密碼重置 token 有效期 < 1h
[ ] access token < 24h、refresh token < 30d；高風險操作有 MFA

A10 Mishandling of Exceptional Conditions
[ ] 出錯時是拒絕而不是放行（授權、付款、驗證流程的 catch 逐一看）
```

## 輸出格式

```
## 後端安全掃描
審查範圍：<files/modules>　嚴重度分布：Critical X / High X / Medium X / Low X

[CRITICAL/HIGH/MEDIUM/LOW] <標題>
位置：file.ts:line　OWASP：A0X <分類>
描述：<問題>
攻擊場景：<怎麼被利用>
修復方向：<方向>

通過項目：<已確認的安全控制>
```
