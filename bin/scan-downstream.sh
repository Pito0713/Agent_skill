#!/usr/bin/env bash
# scan-downstream.sh — 唯讀掃描下游專案：dangling symlink、擋不住載入的「# @路徑」、
# 指向不存在檔案的 hook、Claude 開場實際載入量（後三項在 downstream_checks.py）。
#
# 用法：bash bin/scan-downstream.sh [專案目錄 ...]
# 未提供參數時掃描下方已知專案與使用者層 hook；不存在的目錄會提示並略過。
# 每個問題一行，沒有問題只印「✅ 下游無異常」。

set -euo pipefail

# 只列仍在維護的下游。棄用專案不留在此——留著只會讓每次掃描都跳出永不會處理的項目。
KNOWN_DOWNSTREAMS=(
  "$HOME/WakaWaka"
  "$HOME/AG_knowledge"
  "$HOME/shopee"
)

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CONTENT_ARGS=()
if [[ $# -gt 0 ]]; then
  PROJECTS=("$@")
else
  PROJECTS=("${KNOWN_DOWNSTREAMS[@]}")
  CONTENT_ARGS+=(--user-level)
fi

issue_count=0

scan_farm() {
  local project_dir="$1"
  local harness="$2"
  local farm_root="$project_dir/.$harness/skills"
  local entry target project_name

  [[ -d "$farm_root" ]] || return 0
  project_name="$(basename "$project_dir")"
  for entry in "$farm_root"/*; do
    [[ -L "$entry" && ! -e "$entry" ]] || continue
    target="$(readlink "$entry")"
    printf '%s:%s:%s -> %s\n' "$project_name" "$harness" "$(basename "$entry")" "$target"
    issue_count=$((issue_count + 1))
  done
}

for project_dir in "${PROJECTS[@]}"; do
  if [[ ! -d "$project_dir" ]]; then
    echo "⚠️  略過不存在的下游目錄：$project_dir" >&2
    continue
  fi
  scan_farm "$project_dir" claude
  scan_farm "$project_dir" codex
  CONTENT_ARGS+=("$project_dir")
done

content_issues="$(python3 "$SCRIPT_DIR/downstream_checks.py" ${CONTENT_ARGS[@]+"${CONTENT_ARGS[@]}"})"
if [[ -n "$content_issues" ]]; then
  printf '%s\n' "$content_issues"
  issue_count=$((issue_count + 1))
fi

if [[ "$issue_count" -eq 0 ]]; then
  echo "✅ 下游無異常"
fi
