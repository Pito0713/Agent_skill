# App 驗證

只執行本次工作涉及的檢查。比對失敗時停止依賴該結果的操作，回報差異與尚未驗證的部分。

## 常駐 App

先確認建置包含本次修改，從專案的安裝腳本確認實際安裝位置。以 FloatingAgenda 為例，在專案根目錄執行以下唯讀比對。

```bash
python3 ~/Agent_skill/bin/verify-app.py binary \
  build/FloatingAgenda.app/Contents/MacOS/FloatingAgenda \
  "$HOME/Applications/FloatingAgenda.app/Contents/MacOS/FloatingAgenda"
```

內容相同只證明這兩份執行檔一致。若變更涉及資源，另比對相關檔案。確認執行中的 App 已載入新版，例如核對程序路徑和新版特有行為。若未安裝或未重啟，明說狀態，附上專案的生效指令（FloatingAgenda 為 `bash scripts/build.sh && bash scripts/install.sh`）。檢查本身不應關閉使用者正在用的 App。

## macOS 原生控制項

檢查 snapshot 是否顯示預期文字、按鈕與選項，排除佔位符。FloatingAgenda 的 `menu-light` 應顯示「顯示懸浮窗」，`menu-quicklaunch-dark` 還要有「快速啟動」。模擬鍵盤操作前確認 App 已啟用、目標視窗的 `isKeyWindow` 為真，必要時核對 first responder。操作後斷言目標狀態。

## 第三方 App 設定

透過 Accessibility（AX）寫入後，切換設定再重新載入，從 App 獨立匯出持久化結果。Draw Things 在下一步生成或批次套用前執行以下檢查。

```bash
python3 ~/Agent_skill/bin/verify-app.py draw-things target.json reloaded.json
```

兩份 JSON 必須各為單一物件，含 `width`、`height`、`steps`、`guidanceScale`（或 `guidance_scale`）和 `loras`。其他修改欄位另驗。兩種模式皆以 exit 0 表示內容一致，1 表示有差異，2 表示無法驗證。
