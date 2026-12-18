#!/usr/bin/env bash
# cli-delegate Step 1。只要求 PATH 的 CLI 可用；App Server 是獨立的診斷資訊。
set -u -o pipefail

read_version() {
  local output
  output=$("$1" --version </dev/null) || return 1
  [[ "$output" =~ ^codex-cli[[:space:]]+([0-9]+[.][0-9]+[.][0-9]+[-.+a-zA-Z0-9]*)$ ]] || return 1
  printf '%s\n' "${BASH_REMATCH[1]}"
}

report_server() {
  local binary="$1" label="$2" version
  if ! version=$(read_version "$binary"); then
    echo "⚠️ 無法核對 App Server（${label}）：$binary" >&2
    return
  fi
  echo "App Server（${label}）：$version ($binary)"
  if [[ "$version" != "$cli_version" ]]; then
    echo "⚠️ 版本不同：CLI ${cli_version}，App Server $version" >&2
  fi
}

# 只接受本機 daemon 的標準 release 名稱，不執行程序列表提供的任意路徑。
running_releases() {
  ps -axww -o args= 2>/dev/null |
    awk -v prefix="$daemon/releases/" 'index($0, prefix) == 1 {
      rest = substr($0, length(prefix) + 1)
      if (rest ~ /^[0-9][A-Za-z0-9.+_-]*\/bin\/codex[[:space:]]+app-server([[:space:]]|$)/) {
        split(rest, parts, "/")
        print parts[1]
      }
    }' | sort -u
}

cli=$(command -v codex) || { echo "找不到 codex" >&2; exit 127; }
cli_version=$(read_version "$cli") || { echo "無法讀取 CLI 版本：$cli" >&2; exit 1; }
echo "CLI：$cli_version ($cli)"
daemon="${CODEX_HOME:-$HOME/.codex}/packages/app-server-daemon"
if releases=$(running_releases) && [[ -n "$releases" ]]; then
  while IFS= read -r release; do
    report_server "$daemon/releases/$release/bin/codex" "執行中"
  done <<<"$releases"
else
  echo "⚠️ 未確認執行中的 App Server（未偵測到標準路徑或無法讀取程序）" >&2
  if [[ -x "$daemon/current/bin/codex" ]]; then
    report_server "$daemon/current/bin/codex" "僅安裝版本"
  fi
fi
