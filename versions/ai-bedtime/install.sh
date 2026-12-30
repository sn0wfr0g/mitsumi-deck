#!/usr/bin/env bash
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
bin="$HOME/.local/bin"
mkdir -p "$bin"

if [ -e "$bin/ai-bedtime" ]; then
  cp "$bin/ai-bedtime" "$bin/ai-bedtime.old"
  echo "Backed up existing ai-bedtime to $bin/ai-bedtime.old"
fi

install -m 0755 "$here/ai-bedtime" "$bin/ai-bedtime"
"$bin/ai-bedtime" --help >/dev/null
echo "Installed $bin/ai-bedtime"
echo "Nothing was started, loaded, switched, or played."
