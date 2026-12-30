#!/usr/bin/env bash
# install-sensei.sh — Install forge-sensei CLI + server to ~/.forge/sensei/
#
# Usage: FORGE=/path/to/forge bash scripts/install-sensei.sh [--skip-pretrain] [--force-config] [--uninstall]
set -euo pipefail

SENSEI_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
FORGE="${FORGE:-forge}"
INSTALL_DIR="$HOME/.forge/sensei"
BIN_DIR="$HOME/.forge/bin"
SKIP_PRETRAIN=false
FORCE_CONFIG=false
UNINSTALL=false

for arg in "$@"; do
  case "$arg" in
    --skip-pretrain) SKIP_PRETRAIN=true ;;
    --force-config) FORCE_CONFIG=true ;;
    --uninstall) UNINSTALL=true ;;
    --force)
      echo "Note: --force no longer overwrites config; use --force-config for that."
      ;;
  esac
done

if [ "$UNINSTALL" = true ]; then
  echo "=== Uninstalling forge-sensei service ==="
  if [ -x "$HOME/.forge/bin/forge-sensei-server" ]; then
    bash "$SENSEI_ROOT/scripts/install-sensei-server.sh" uninstall && \
      echo "Service removed." || \
      echo "Warning: service removal failed (may not have been installed)."
  else
    echo "No server binary found at ~/.forge/bin/forge-sensei-server; skipping service teardown."
  fi
  echo ""
  echo "Binaries, config, and knowledge data preserved at ~/.forge/sensei/"
  echo "To remove everything: rm -rf ~/.forge/sensei ~/.forge/bin/forge-sensei*"
  exit 0
fi

if ! command -v "$FORGE" &>/dev/null; then
  echo "Error: forge binary not found: $FORGE"
  echo "Set FORGE to the forge executable or add forge to PATH."
  exit 1
fi

echo "=== Installing forge-sensei ==="
echo "  CLI:      $BIN_DIR/forge-sensei"
echo "  Server:   $BIN_DIR/forge-sensei-server"
echo "  Runtime:  $INSTALL_DIR/"
echo ""

mkdir -p "$INSTALL_DIR" "$BIN_DIR"

echo "Building forge-sensei CLI..."
"$FORGE" build "$SENSEI_ROOT/client" -o "$INSTALL_DIR/forge-sensei-bin"

echo "Building forge-sensei server..."
"$FORGE" build "$SENSEI_ROOT/server" -o "$INSTALL_DIR/forge-sensei-server-bin"

cat > "$BIN_DIR/forge-sensei" <<'WRAPPER'
#!/bin/sh
# forge-sensei wrapper — routes CLI requests to the running server.
SENSEI_DIR="$HOME/.forge/sensei"
FORGE_SENSEI_SERVER="${FORGE_SENSEI_SERVER:-http://127.0.0.1:3000}" \
  FORGE_CONFIG="${FORGE_CONFIG:-$SENSEI_DIR/config.toml}" \
  exec "$SENSEI_DIR/forge-sensei-bin" "$@"
WRAPPER
chmod +x "$BIN_DIR/forge-sensei"

cat > "$BIN_DIR/forge-sensei-server" <<'WRAPPER'
#!/bin/sh
# forge-sensei-server wrapper — runs the long-lived HTTP daemon from its data dir.
SENSEI_DIR="$HOME/.forge/sensei"
cd "$SENSEI_DIR"
FORGE_CONFIG="${FORGE_CONFIG:-$SENSEI_DIR/config.toml}" \
  exec "$SENSEI_DIR/forge-sensei-server-bin" "$@"
WRAPPER
chmod +x "$BIN_DIR/forge-sensei-server"

if [ ! -f "$INSTALL_DIR/config.toml" ] || [ "$FORCE_CONFIG" = true ]; then
  cp "$SENSEI_ROOT/server/forge.config.toml" "$INSTALL_DIR/config.toml"
  echo "  Config: $INSTALL_DIR/config.toml (mock default; real provider block commented)"
else
  echo "  Config: $INSTALL_DIR/config.toml (kept existing)"
fi

if [ "$SKIP_PRETRAIN" = false ]; then
  echo ""
  if "$BIN_DIR/forge-sensei" check >/dev/null 2>&1; then
    SENSEI_BIN="$BIN_DIR/forge-sensei" bash "$SENSEI_ROOT/scripts/pretrain-sensei.sh" --force || \
      echo "Warning: pre-training reported failures; see output above."
  else
    echo "Skipping pre-training: server not reachable at ${FORGE_SENSEI_SERVER:-http://127.0.0.1:3000}."
    echo "Start forge-sensei-server, then run: bash \"$SENSEI_ROOT/scripts/pretrain-sensei.sh\" --force"
  fi
else
  echo ""
  echo "Skipping pre-training"
fi

SHELL_RC=""
for rc in "$HOME/.zshrc" "$HOME/.bashrc" "$HOME/.profile"; do
  if [ -f "$rc" ]; then SHELL_RC="$rc"; break; fi
done
if [ -n "$SHELL_RC" ] && ! grep -q '\.forge/bin' "$SHELL_RC" 2>/dev/null; then
  printf '\n# FORGE tools\nexport PATH="$HOME/.forge/bin:$PATH"\n' >> "$SHELL_RC"
  echo "Added ~/.forge/bin to PATH in $SHELL_RC"
fi

if [ "$(uname -s)" = "Linux" ] && [ -r /proc/version ] && grep -qi microsoft /proc/version 2>/dev/null; then
  echo "Detected WSL environment (using Linux service path)."
fi

echo ""
echo "=== Installation complete ==="
echo "  CLI:       ~/.forge/bin/forge-sensei"
echo "  Server:    ~/.forge/bin/forge-sensei-server"
echo "  Config:    ~/.forge/sensei/config.toml"
echo "  Knowledge: ~/.forge/sensei/knowledge.json"
echo ""
echo "Server mode:"
echo "  forge-sensei-server --host 127.0.0.1 --port 3000"
echo "  FORGE_SENSEI_SERVER=http://127.0.0.1:3000 forge-sensei status"
