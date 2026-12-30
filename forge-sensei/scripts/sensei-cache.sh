#!/usr/bin/env bash
# sensei-cache.sh — Manage forge-sensei caches and knowledge store
set -euo pipefail

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
SENSEI_STATE="${SENSEI_DIR:-$HOME/.forge/sensei}"
KNOWLEDGE_FILE="$SENSEI_STATE/knowledge.json"
MANIFEST_FILE="$SENSEI_STATE/pretrain-manifest.sha256"
HOOK_CACHE="${TMPDIR:-/tmp}/forge-sensei-cache"
HASH_FILE="$SENSEI_ROOT/bin/.sensei-build-hash"

case "${1:-help}" in
  clean)
    echo "Cleaning caches..."
    rm -rf -- "${HOOK_CACHE:?}"
    rm -f -- "${HASH_FILE:?}" "${MANIFEST_FILE:?}"
    echo "Done. Hook cache, build hash, and pretrain manifest cleared."
    ;;
  reset)
    echo "Resetting knowledge store..."
    rm -rf -- "${HOOK_CACHE:?}" "${SENSEI_STATE:?}/specialist"
    rm -f -- "${KNOWLEDGE_FILE:?}" "${HASH_FILE:?}" "${MANIFEST_FILE:?}"
    echo "Done. Knowledge store and all caches cleared."
    echo "Run: bash \"$SENSEI_ROOT/scripts/pretrain-sensei.sh\" --force to re-initialize."
    ;;
  stats)
    echo "=== forge-sensei Cache Stats ==="
    if [ -f "$KNOWLEDGE_FILE" ]; then
      ENTRIES=$(grep -o '"id":' "$KNOWLEDGE_FILE" 2>/dev/null | wc -l | tr -d ' ')
      SIZE=$(du -sh "$KNOWLEDGE_FILE" 2>/dev/null | cut -f1)
      echo "Knowledge store: $ENTRIES entries ($SIZE) at $KNOWLEDGE_FILE"
    else
      echo "Knowledge store: empty (no $KNOWLEDGE_FILE)"
    fi
    if [ -d "$HOOK_CACHE" ]; then
      CACHE_COUNT=$(find "$HOOK_CACHE" -maxdepth 1 -type f 2>/dev/null | wc -l | tr -d ' ')
      echo "Hook cache: $CACHE_COUNT entries"
    else
      echo "Hook cache: empty"
    fi
    if [ -f "$HASH_FILE" ]; then
      echo "Build hash: $(cat "$HASH_FILE")"
    else
      echo "Build hash: none recorded"
    fi
    if [ -f "$MANIFEST_FILE" ]; then
      echo "Pretrain manifest: present"
    else
      echo "Pretrain manifest: none recorded"
    fi
    ;;
  help|*)
    echo "Usage: bash scripts/sensei-cache.sh <command>"
    echo ""
    echo "Commands:"
    echo "  clean   Remove hook cache, build hash, pretrain manifest"
    echo "  reset   Full wipe: knowledge store + all caches"
    echo "  stats   Show knowledge store size, cache entries, build hash"
    ;;
esac
