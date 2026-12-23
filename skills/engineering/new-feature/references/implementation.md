# 實作要點

各語言的基本規範在 `rules/`（typescript、react、nextjs、python、testing）。這裡只放那邊沒寫、
實作新功能時容易漏的決定。既有專案的選型與慣例優先。

## 選型（新專案才適用）

- 優先用成熟無聊的技術：PostgreSQL、Redis；ORM 用 Prisma（Node）或 SQLAlchemy（Python）
- 先正確，再優化

## 後端

分層：`Router → Handler → Service → Repository → DB`。Handler 只做 HTTP 轉換與輸入驗證，業務邏輯在
Service，資料存取在 Repository。

```
[ ] Input validation（Zod / Pydantic）
[ ] 認證與授權都檢查
[ ] 具體的錯誤型別
[ ] list endpoint 有分頁
[ ] 公開 endpoint 有 rate limit
[ ] structured log，含 request id
[ ] 多表寫入包在 transaction
[ ] 沒有 N+1：迴圈內不查 DB，改 JOIN 或 eager load（SQLAlchemy 用 selectinload）
```

DB schema：snake_case、複數表名；主鍵 UUID；`created_at` / `updated_at` 用 `TIMESTAMPTZ NOT NULL`；
需要保留紀錄才加 `deleted_at`；FK 加 index，其他 index 看 query pattern 再決定。

FastAPI：DB session 與目前使用者用 `Depends` 注入，不跨 request 共用 session；啟動與關閉用 `lifespan`，
不用已淘汰的 `on_event`；測試用 `app.dependency_overrides` 換掉 DB，每個測試結束 rollback。

## 前端

```
[ ] 每個非同步畫面都有 loading / error / empty 三種狀態
[ ] 用語意化標籤（button、nav），鍵盤可操作，focus 看得到
[ ] 對比度：正文 ≥ 4.5:1、大字 ≥ 3:1；不只靠顏色傳達資訊
[ ] 表單欄位有 label；錯誤用 role="alert" 並設 aria-invalid；送出中停用按鈕
[ ] 表單用 react-hook-form + zodResolver，型別由 schema 推導
[ ] 可分享、可返回的狀態（分頁、篩選）放 URL，不放 useState
[ ] 圖片用 next/image 並給尺寸；大型元件用 dynamic import
[ ] Tailwind 條件 class 用專案的 cn()（clsx + tailwind-merge）
```

## TypeScript 型別問題

1. 讀完整的錯誤訊息，找出 `Type X is not assignable to type Y` 真正不合的那一層
2. 用中間變數 `type Diagnostic = <expression>` 逐步縮小
3. 狀態互斥用 discriminated union，不要用一堆 optional 欄位
4. 說明根本原因，不要只用 `as` 蓋過去
