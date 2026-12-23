---
name: skill-health
description: |
  手動執行 Agent_skill 完整體檢（含會花 token 的 B 層模型審查），核對發現後請使用者裁決。 觸發：/skill-health、跑模型體檢、完整體檢
disable-model-invocation: true
metadata:
  trigger: 使用者輸入 /skill-health 時執行；模型不主動觸發
  version: "1.0"
  last_updated: "2026-12-23"
---

# Skill Health — 手動體檢

排程（週二、五 10:00）只跑不花 token 的 A 層。這裡是完整體檢的入口：A 層加上 B 層模型審查。
只由使用者啟動，因為 B 層會呼叫 `claude -p`，花 token、最長 10 分鐘。

## 1. 執行

用背景工作跑，不要輪詢，完成通知來了再繼續：

```bash
bash ~/Agent_skill/bin/skill-health.sh --with-review
```

使用者說「只跑 A 層」或「不要花 token」→ 拿掉 `--with-review`，直接前景執行。

## 2. 讀報告

報告在 `~/.agent-reports/skill-health/<今天日期>.md`，stdout 也會印同一份。

- 標 `💥` 代表檢查本身沒跑成功，要說明原因，不可當作通過
- B 層的發現是線索。列給使用者之前，先到引用的檔案核對證據，查不到就標「未證實」

## 3. 回報並請使用者裁決

```
A 層：<通過數與異常>
B 層：<已證實 N 條、未證實 N 條>

需要決定：
1. <發現>（證據：檔案:行號）→ 建議：<修 / 不修與理由>
```

- 只回報，**不自行修改**。使用者選了要修的項目才動手
- 使用者決定不修的，寫進 `~/Agent_skill/plans/skill-health-check.md` 的「體檢裁決紀錄」，下次才不會重複提出
