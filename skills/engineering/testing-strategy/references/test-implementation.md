# 測試實作

依 `testing-strategy` 產出的計畫寫測試時讀。命名、AAA、mock 規範與覆蓋率基準在 `rules/testing.md`。

1. 讀測試計畫；沒有計畫先回 `testing-strategy`，不要邊寫邊發明範圍
2. 看既有測試涵蓋了什麼，沿用既有的 framework、factory 與 helper
3. 依下面順序寫，每寫完一組就實跑
4. 確認 CI 會自動執行這些測試

## 優先順序

1. 出過 bug 的地方（先確認測試在修正前會失敗）
2. 業務核心：付款、認證、資料完整性
3. API contract
4. 複雜的計算邏輯
5. 其他

測試資料用 factory（`createUser(overrides)`），不要在每個測試重寫整份物件。

找缺口：`npx vitest run --coverage` 後看 `coverage/coverage-summary.json`，先補完全沒測到的核心檔案。

## E2E（Playwright）

- 只測關鍵 user journey（登入、結帳、核心功能），不取代 unit test
- **不穩定的測試比沒有測試更糟**：不用 `waitForTimeout`，改等具體狀態
  （`waitForURL`、`expect(locator).toBeVisible()`、`waitForResponse`）
- 用 `getByRole` / `getByLabel` 定位，不綁 CSS class
- 同一頁被多個測試使用時，抽成 page object
- 設定：CI 上 `forbidOnly`、`retries: 2`、`trace: 'on-first-retry'`；至少跑一個桌面與一個手機 viewport
- 每個 journey 至少一個成功案例與一個失敗案例
