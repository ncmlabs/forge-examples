#!/usr/bin/env bash
# sensei-smoke-test.sh — Quick client smoke test against a running server
# Usage: FORGE=/path/to/forge FORGE_SENSEI_SERVER=http://127.0.0.1:3000 \
#          bash forge-sensei/scripts/sensei-smoke-test.sh
set -euo pipefail

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORGE="${FORGE:-forge}"
SENSEI_BIN="${SENSEI_BIN:-$SENSEI_ROOT/bin/forge-sensei}"
SERVER="${FORGE_SENSEI_SERVER:-http://127.0.0.1:3000}"
export FORGE_SENSEI_SERVER="$SERVER"
PASSED=0
TOTAL=0

check() {
  TOTAL=$((TOTAL + 1))
  local name="$1"
  shift
  if output=$("$@" 2>&1); then
    PASSED=$((PASSED + 1))
    echo "  PASS: $name"
  else
    echo "  FAIL: $name"
    echo "    $output"
  fi
}

echo "=== forge-sensei Smoke Test (server: $SERVER) ==="
echo ""

if [ ! -x "$SENSEI_BIN" ]; then
  if ! command -v "$FORGE" &>/dev/null; then
    echo "Error: forge binary not found: $FORGE"
    exit 1
  fi
  echo "Building forge-sensei client..."
  mkdir -p "$SENSEI_ROOT/bin"
  "$FORGE" build "$SENSEI_ROOT/client" -o "$SENSEI_BIN"
fi

check "status" "$SENSEI_BIN" status
check "ingest" "$SENSEI_BIN" ingest "$SENSEI_ROOT/../README.md"
check "query" "$SENSEI_BIN" query "What is FORGE?"
check "review" "$SENSEI_BIN" review "pure bad
  do
    give 42"
check "ingest-fact" "$SENSEI_BIN" ingest-fact "TEST" "This is a smoke test fact"

echo ""
echo "=== Results: $PASSED/$TOTAL passed ==="
[ "$PASSED" -eq "$TOTAL" ] && exit 0 || exit 1
