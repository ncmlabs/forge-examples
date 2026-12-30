#!/usr/bin/env bash
# pretrain-sensei.sh — Bulk pre-training pipeline for forge-sensei
# Ingests this repository's FORGE sources and Markdown docs through the CLI.
# Requires a running forge-sensei server (FORGE_SENSEI_SERVER, default
# http://127.0.0.1:3000).
#
# Usage: bash scripts/pretrain-sensei.sh [--force] [--dry-run]
set -euo pipefail
shopt -s globstar nullglob

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
REPO_ROOT="$(cd "$SENSEI_ROOT/.." && pwd)"
SENSEI_BIN="${SENSEI_BIN:-$HOME/.forge/bin/forge-sensei}"
if [ ! -x "$SENSEI_BIN" ]; then
  SENSEI_BIN="$SENSEI_ROOT/bin/forge-sensei"
fi
STATE_DIR="${SENSEI_DIR:-$HOME/.forge/sensei}"
MANIFEST_FILE="$STATE_DIR/pretrain-manifest.sha256"
FORCE=false
DRY_RUN=false

for arg in "$@"; do
  case "$arg" in
    --force) FORCE=true ;;
    --dry-run) DRY_RUN=true ;;
  esac
done

if [ ! -x "$SENSEI_BIN" ] && [ "$DRY_RUN" = false ]; then
  echo "Error: forge-sensei binary not found at $SENSEI_BIN"
  echo "Run: FORGE=/path/to/forge bash $SENSEI_ROOT/scripts/build-sensei.sh"
  exit 1
fi

if command -v sha256sum &>/dev/null; then
  HASH_TOOL=(sha256sum)
else
  HASH_TOOL=(shasum -a 256)
fi

# ── Collect this repository's FORGE sources and Markdown docs ──
FILES=()
while IFS= read -r file; do
  FILES+=("$file")
done < <(find "$REPO_ROOT" \
  \( -path "$REPO_ROOT/.cache" -o -path "$REPO_ROOT/.git" \
     -o -path "$REPO_ROOT/.forge-data" -o -path "$SENSEI_ROOT/bin" \) -prune -o \
  -type f \( -name '*.forge' -o -name '*.md' \) -print | sort)
TOTAL=${#FILES[@]}

if [ "$TOTAL" -eq 0 ]; then
  echo "Error: no corpus files found under $REPO_ROOT"
  exit 1
fi

if [ "$DRY_RUN" = true ]; then
  echo "=== Dry Run: $TOTAL items would be ingested ==="
  printf '  %s\n' "${FILES[@]}"
  exit 0
fi

# ── Idempotency check ────────────────────────────────────────
CURRENT_MANIFEST=$(printf '%s\n' "${FILES[@]}" | \
  xargs "${HASH_TOOL[@]}" | "${HASH_TOOL[@]}" | cut -d' ' -f1)
if [ "$FORCE" = false ] && [ -f "$MANIFEST_FILE" ]; then
  if [ "$CURRENT_MANIFEST" = "$(cat "$MANIFEST_FILE")" ]; then
    echo "Knowledge base up to date (no changes since last pretrain)."
    echo "Use --force to re-ingest."
    exit 0
  fi
fi

# ── Ingest ────────────────────────────────────────────────────
COUNT=0
FAILED=0
FAIL_LOG=()

echo "=== forge-sensei Pre-Training Pipeline ==="
echo "Corpus: $TOTAL files under $REPO_ROOT"
echo ""

for path in "${FILES[@]}"; do
  COUNT=$((COUNT + 1))
  if output=$("$SENSEI_BIN" ingest "$path" 2>&1); then
    printf "  [%d/%d] accepted: %s\n" "$COUNT" "$TOTAL" "${path#"$REPO_ROOT"/}"
  else
    FAILED=$((FAILED + 1))
    FAIL_LOG+=("$path -- $output")
    printf "  [%d/%d] FAILED: %s\n" "$COUNT" "$TOTAL" "${path#"$REPO_ROOT"/}"
  fi
done

SUCCEEDED=$((COUNT - FAILED))
echo ""
echo "=== Pre-training requests: $SUCCEEDED/$COUNT accepted ==="
if [ "$FAILED" -gt 0 ]; then
  echo "Failures ($FAILED):"
  for entry in "${FAIL_LOG[@]}"; do
    echo "  $entry"
  done
  echo "Manifest not saved because some requests failed."
  exit 1
fi

mkdir -p "$STATE_DIR"
printf '%s\n' "$CURRENT_MANIFEST" > "$MANIFEST_FILE"
echo "Manifest saved: $MANIFEST_FILE"
echo "Knowledge is stored asynchronously at $STATE_DIR/knowledge.json."
