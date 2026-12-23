#!/usr/bin/env bash
# install-skill-health-schedule.sh — 安裝／移除 skill 體檢的 launchd 排程（每週二、五 10:00，只跑 A 層）。
# B 層會花 token，改由使用者手動執行：/skill-health，或 bash bin/skill-health.sh --with-review（ADR-040）。
# 規格：plans/skill-health-check.md §4 T4。plist 屬於每台機器自己的設定，不進 repo。
#
# 用法：
#   bash bin/install-skill-health-schedule.sh --dry-run    只印 plist，不寫檔、不 load
#   bash bin/install-skill-health-schedule.sh              寫 plist 並 launchctl load
#   bash bin/install-skill-health-schedule.sh --uninstall  launchctl unload 並刪 plist
#
# 環境變數（皆可選，主要給測試用）：
#   SKILL_HEALTH_LAUNCH_AGENTS_DIR  plist 目錄（預設 $HOME/Library/LaunchAgents）
#   SKILL_HEALTH_LAUNCHCTL          launchctl 指令（預設 launchctl）

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
HEALTH_SCRIPT="$SCRIPT_DIR/skill-health.sh"
LABEL="local.agent-skill.health"
AGENTS_DIR="${SKILL_HEALTH_LAUNCH_AGENTS_DIR:-$HOME/Library/LaunchAgents}"
LAUNCHCTL="${SKILL_HEALTH_LAUNCHCTL:-launchctl}"
PLIST_PATH="$AGENTS_DIR/$LABEL.plist"
LOG_DIR="$HOME/.agent-reports/skill-health"
# launchd 的 PATH 極簡，A 層需要 git、python3 與 bash
PATH_VALUE="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"

log_message() { printf 'install-skill-health-schedule: %s\n' "$*" >&2; }

xml_escape() { printf '%s' "$1" | sed -e 's/&/\&amp;/g' -e 's/</\&lt;/g' -e 's/>/\&gt;/g'; }

print_plist() {
  local script log_path
  script=$(xml_escape "$HEALTH_SCRIPT"); log_path=$(xml_escape "$LOG_DIR/launchd.log")
  cat <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/bash</string>
    <string>$script</string>
  </array>
  <key>StartCalendarInterval</key>
  <array>
    <dict>
      <key>Weekday</key>
      <integer>2</integer>
      <key>Hour</key>
      <integer>10</integer>
      <key>Minute</key>
      <integer>0</integer>
    </dict>
    <dict>
      <key>Weekday</key>
      <integer>5</integer>
      <key>Hour</key>
      <integer>10</integer>
      <key>Minute</key>
      <integer>0</integer>
    </dict>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key>
    <string>$PATH_VALUE</string>
    <key>PYTHONDONTWRITEBYTECODE</key>
    <string>1</string>
  </dict>
  <key>StandardOutPath</key>
  <string>$log_path</string>
  <key>StandardErrorPath</key>
  <string>$log_path</string>
</dict>
</plist>
EOF
}

do_install() {
  local dry_run="$1"
  [[ -f "$HEALTH_SCRIPT" ]] || { log_message "找不到 $HEALTH_SCRIPT"; return 1; }
  if [[ $dry_run -eq 1 ]]; then print_plist; return 0; fi
  # launchd 在腳本執行前就開 log 檔，目錄須先存在
  mkdir -p "$AGENTS_DIR" "$LOG_DIR" || { log_message "無法建立目錄"; return 1; }
  # 重新安裝：先卸載舊的（沒載入過會失敗，忽略）
  [[ ! -f "$PLIST_PATH" ]] || "$LAUNCHCTL" unload "$PLIST_PATH" >/dev/null 2>&1 || true
  print_plist >"$PLIST_PATH" || { log_message "寫入 $PLIST_PATH 失敗"; return 1; }
  "$LAUNCHCTL" load "$PLIST_PATH" || { log_message "launchctl load 失敗：$PLIST_PATH"; return 1; }
  echo "已安裝並載入：${PLIST_PATH}（驗證：launchctl list | grep agent-skill.health）"
}

do_uninstall() {
  if [[ $1 -eq 1 ]]; then echo "[dry-run] 會執行：launchctl unload $PLIST_PATH 並刪除該檔"; return 0; fi
  if [[ ! -f "$PLIST_PATH" ]]; then echo "未安裝（找不到 ${PLIST_PATH}），無需移除"; return 0; fi
  "$LAUNCHCTL" unload "$PLIST_PATH" || log_message "launchctl unload 失敗（可能未載入），仍會刪除 plist"
  rm -f "$PLIST_PATH" || { log_message "刪除 $PLIST_PATH 失敗"; return 1; }
  echo "已移除：$PLIST_PATH"
}

main() {
  local dry_run=0 uninstall=0
  while [[ $# -gt 0 ]]; do
    case "$1" in
      --dry-run) dry_run=1 ;;
      --uninstall) uninstall=1 ;;
      *) log_message "未知參數：$1（支援：--dry-run、--uninstall）"; return 64 ;;
    esac
    shift
  done
  if [[ $uninstall -eq 1 ]]; then do_uninstall "$dry_run"; else do_install "$dry_run"; fi
}

main "$@"
