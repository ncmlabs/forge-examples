#!/usr/bin/env bash
# build-sensei.sh — Build the forge-sensei server and CLI binaries
# Usage: FORGE=/path/to/forge bash forge-sensei/scripts/build-sensei.sh
set -euo pipefail

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORGE="${FORGE:-forge}"
SENSEI_BIN="$SENSEI_ROOT/bin/forge-sensei"
SENSEI_SERVER_BIN="$SENSEI_ROOT/bin/forge-sensei-server"
HASH_FILE="$SENSEI_ROOT/bin/.sensei-build-hash"

if ! command -v "$FORGE" &>/dev/null; then
  echo "Error: forge binary not found: $FORGE"
  echo "Set FORGE to the forge executable or add forge to PATH."
  exit 1
fi

if command -v sha256sum &>/dev/null; then
  HASH_TOOL=(sha256sum)
else
  HASH_TOOL=(shasum -a 256)
fi

# ── Skip-if-unchanged ────────────────────────────────────────
CURRENT_HASH=$(find "$SENSEI_ROOT" -path "$SENSEI_ROOT/bin" -prune -o \
  \( -name '*.forge' -o -name '*.toml' \) -type f -print | sort | xargs cat | \
  "${HASH_TOOL[@]}" | cut -d' ' -f1)
if [ -f "$HASH_FILE" ] && [ -x "$SENSEI_BIN" ] && [ -x "$SENSEI_SERVER_BIN" ]; then
  if [ "$CURRENT_HASH" = "$(cat "$HASH_FILE")" ]; then
    echo "Binaries up to date (source unchanged)."
    exit 0
  fi
fi

# ── Build ─────────────────────────────────────────────────────
mkdir -p "$SENSEI_ROOT/bin"
echo "Building forge-sensei server and client with $FORGE..."
START=$SECONDS

"$FORGE" build "$SENSEI_ROOT/server" -o "$SENSEI_SERVER_BIN"
"$FORGE" build "$SENSEI_ROOT/client" -o "$SENSEI_BIN"

ELAPSED=$((SECONDS - START))
echo "$CURRENT_HASH" > "$HASH_FILE"
echo "Binaries ready: $SENSEI_BIN, $SENSEI_SERVER_BIN (${ELAPSED}s)"
