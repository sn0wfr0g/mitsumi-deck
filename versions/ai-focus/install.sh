#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
bin="$HOME/.local/bin"
mkdir -p "$bin"

if [ -e "$bin/ai-focus" ]; then
  cp "$bin/ai-focus" "$bin/ai-focus.old"
  echo "Backed up existing ai-focus to $bin/ai-focus.old"
fi

install -m 0755 "$here/ai-focus" "$bin/ai-focus"
"$bin/ai-focus" --help >/dev/null
echo "Installed $bin/ai-focus"
echo "Nothing was started, recorded, or played."
echo "Next: ai-focus --check   (Kokoro / player / Whisper / mic report)"
