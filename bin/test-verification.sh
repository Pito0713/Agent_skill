#!/usr/bin/env bash
# Phase 4 與 cli-delegate 檢查。所有執行檔與程序資料都在暫存目錄模擬。
set -eu
tools=$(cd "$(dirname "$0")" && pwd)
world=$(mktemp -d)
trap 'rm -rf "$world"' EXIT
passed=0

expect_result() {
  local expected="$1" message="$2" rc=0 output
  shift 2
  output=$("$@" 2>&1) || rc=$?
  if [[ $rc != "$expected" || "$output" != *"$message"* ]]; then
    printf 'FAIL expected %s / %s, got %s / %s\n' "$expected" "$message" "$rc" "$output" >&2
    exit 1
  fi
  passed=$((passed+1))
}

verify_app() { python3 "$tools/verify-app.py" "$@"; }
cd "$world"
printf 'version A' >build
cp build installed
chmod +x build installed
expect_result 0 "執行檔內容一致" verify_app binary build installed
printf 'version B' >installed
touch -r build installed
expect_result 1 "執行檔與建置產物不同" verify_app binary build installed
expect_result 2 "找不到一般檔案" verify_app binary build absent
expect_result 2 "獨立檔案" verify_app binary build build
chmod -x installed
expect_result 2 "沒有執行權限" verify_app binary build installed

printf '%s\n' '{"width":512,"height":768,"steps":4,"guidanceScale":1,"loras":[]}' >expected
sed 's/guidanceScale/guidance_scale/;s/"steps"/"ignored":2,"steps"/' expected >actual
expect_result 0 "設定一致" verify_app draw-things expected actual
sed 's/512/1024/;s/768/512/;s/:4,/:8,/;s/:1,/:2,/;s/\[\]/[{"file":"fixture"}]/' expected >actual
expect_result 1 "width, height, steps, guidanceScale, loras" verify_app draw-things expected actual
echo '{}' >actual
cp actual empty
expect_result 2 "缺少" verify_app draw-things empty actual
echo 'not json' >actual
expect_result 2 "無法驗證" verify_app draw-things expected actual
sed 's/:1,/:true,/' expected >actual
expect_result 2 "有限數值" verify_app draw-things expected actual
sed 's/"width"/"width":512,"width"/' expected >actual
expect_result 2 "重複欄位" verify_app draw-things expected actual
sed 's/\[\]/null/' expected >actual
expect_result 2 "loras" verify_app draw-things expected actual
sed 's/\[\]/[{"weight":1}]/' expected >weighted
sed 's/"weight":1/"weight":true/' weighted >actual
expect_result 1 "loras" verify_app draw-things weighted actual
sed 's/"weight":1/"weight":1e999/' weighted >actual
expect_result 2 "無效的 JSON 數值" verify_app draw-things weighted actual
sed 's/"weight":1/"weight":1.0/' weighted >actual
expect_result 0 "設定一致" verify_app draw-things weighted actual

export CODEX_HOME="$world/fake home"
daemon="$CODEX_HOME/packages/app-server-daemon"
running="$daemon/releases/0.1.0-test/bin/codex"
mkdir -p bin "$daemon/current/bin" "$(dirname "$running")"
export PATH="$world/bin:$PATH"
make_codex() {
  printf '#!/bin/sh\n[ "$1" = --version ] || exit 1\necho "codex-cli %s"\n' "$2" >"$1"
  chmod +x "$1"
}
make_codex bin/codex 0.2.0
make_codex "$daemon/current/bin/codex" 0.2.0
make_codex "$running" 0.1.0
printf '#!/bin/sh\ncat processes\n' >bin/ps
chmod +x bin/ps
printf '%s app-server\n%s app-server --flag\n' "$running" "$running" >processes
check_version() { bash "$tools/codex-version-check.sh"; }
expect_result 0 "版本不同：CLI 0.2.0，App Server 0.1.0" check_version
[[ $(check_version 2>&1 | grep -c 'App Server（執行中）') == 1 ]]
make_codex "$running" 0.2.0
expect_result 0 "執行中）：0.2.0" check_version
printf '%s app-server\n' "$daemon/releases/../../untrusted/bin/codex" >processes
expect_result 0 "僅安裝版本" check_version
printf '#!/bin/sh\nexit 1\n' >bin/ps
expect_result 0 "未確認執行中" check_version
make_codex bin/codex garbage
expect_result 1 "無法讀取 CLI 版本" check_version
expect_result 127 "找不到 codex" env PATH="$world/empty" /bin/bash "$tools/codex-version-check.sh"
echo "結果：${passed} passed, 0 failed"
