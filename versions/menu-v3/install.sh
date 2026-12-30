#!/bin/bash
# MiTSUMi deck v3 installer. Verifies the ai-menu sha256 before touching
# anything, backs up a replaced ai-menu to ai-menu.old first (one
# generation), verifies the installed copy, and fails loudly.
# tags.json and MODEL-GUIDE.md install only when missing.
set -euo pipefail
SRC="$(cd "$(dirname "$0")" && pwd)"
BIN="$HOME/.local/bin"
CFG="$HOME/.config/ai-model"
EXPECT="d2fccf53248b5eb27878e0d2933c49265735c5c22136079d3337e61aeacf758b"
mkdir -p "$BIN" "$CFG"
echo "$EXPECT  $SRC/ai-menu" | sha256sum -c - || {
  echo "FAIL: $SRC/ai-menu sha256 mismatch - nothing installed." >&2
  exit 1
}
python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' \
  "$SRC/ai-menu"
if [ -e "$BIN/ai-menu" ]; then
  cp "$BIN/ai-menu" "$BIN/ai-menu.old"
  echo "backed up old menu -> $BIN/ai-menu.old"
fi
install -m 0755 "$SRC/ai-menu" "$BIN/ai-menu"
echo "$EXPECT  $BIN/ai-menu" | sha256sum -c - || {
  echo "FAIL: installed $BIN/ai-menu sha256 mismatch." >&2
  exit 1
}
echo "installed $BIN/ai-menu"
for f in tags.json MODEL-GUIDE.md; do
  if [ -e "$CFG/$f" ]; then
    echo "kept your existing $CFG/$f (not overwritten)"
  else
    cp "$SRC/$f" "$CFG/$f"
    echo "installed $CFG/$f"
  fi
done
echo "Done. Run: ai-menu"
