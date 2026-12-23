# 前端安全掃描

審查瀏覽器端程式碼。**只回報，不改程式碼**。後端 API 邏輯改用 `backend.md`；效能與風格不在範圍內。
正確寫法見 `rules/frontend-security.md`，這裡只列怎麼找問題。

## Step 1：快速掃描

```bash
grep -rn "dangerouslySetInnerHTML\|innerHTML\|eval(" src/
grep -rn "localStorage.setItem.*[Tt]oken\|localStorage.setItem.*[Aa]uth" src/
grep -rn "Access-Control-Allow-Origin.*\*" src/
grep -rn "__proto__\|\[\"prototype\"\]" src/
grep -rn "<script src=" public/ --include="*.html"   # 外部 script 有沒有 SRI
npm audit
```

## Step 2：逐一讀

1. 所有接受使用者輸入並渲染到 DOM 的位置
2. 所有 fetch / axios 呼叫，以及 CORS 是否 wildcard 又帶 credentials
3. token 的存取與傳遞路徑
4. CSP 是否設定、有沒有 unsafe-inline / unsafe-eval、frame-ancestors
5. PII 有沒有進 log、analytics、localStorage
6. WebSocket 是否用 wss:// 並驗證訊息
7. package.json 的第三方套件與動態載入的 script

## Step 3：輸出

```
[CRITICAL/HIGH/MEDIUM/LOW] 檔案:行號
問題描述
攻擊情境：攻擊者可以...
建議方向：（方向，不含完整程式碼）
```

沒有問題時輸出「未發現安全問題」。
