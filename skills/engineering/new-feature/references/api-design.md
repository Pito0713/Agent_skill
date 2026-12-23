# API 設計

設計新 endpoint 或改動既有 API 時讀。先問清楚誰會呼叫、什麼場景，再列資源、關係與操作。

## 約定

- 資源用複數名詞；嵌套最多一層（`/users/:id/posts` 可以，再往下就拆成獨立資源）
- PUT 是全量更新、PATCH 是部分更新
- 容易混用的狀態碼：400 輸入驗證失敗、401 未認證、403 無權限、409 資源衝突、422 業務邏輯驗證失敗
- list endpoint 一律分頁
- 既有專案已有回應格式就沿用；沒有才用下面這組

```ts
{ "data": { ... }, "meta": { "page": 1, "perPage": 20, "total": 150, "totalPages": 8 } }  // meta 分頁時必填

{ "error": {
    "code": "VALIDATION_ERROR",      // 給程式判斷
    "message": "Email is invalid",   // 給人看
    "details": [{ "field": "email", "message": "Invalid format" }]  // 選填
} }
```

## Breaking change

移除欄位、改欄位型別、改 HTTP method、改狀態碼語意都算，必須升版。版本放 URL（`/api/v1/users`）。

## 輸出

1. Endpoint 清單（表格）
2. 主要 request / response schema（TypeScript interface 或 Pydantic model）
3. 錯誤碼清單
4. Breaking change 風險
5. 對外公開的 API 另附 OpenAPI spec
