#!/bin/bash
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"
mkdir -p "$BIN"
[ -f "$BIN/ai-menu2" ] && cp "$BIN/ai-menu2" "$BIN/ai-menu2.old"
cp "$SRC/ai-menu2" "$BIN/ai-menu2"
chmod +x "$BIN/ai-menu2"
echo "installed: $BIN/ai-menu2 (old deck untouched)"
