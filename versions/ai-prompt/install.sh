#!/usr/bin/env bash
# ai-prompt installer. Verifies the ai-prompt sha256 before touching
# anything, backs an existing ~/.local/bin/ai-prompt up to .old (one
# generation), verifies the installed copy, and fails loudly.
# Starts, loads, switches, or plays nothing.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
bin="$HOME/.local/bin"
expect="1a360ba2a5dd12dada0547fc1f1169dc057123ea94ceedf8a215b4930acc3ccc"
mkdir -p "$bin"

echo "$expect  $here/ai-prompt" | sha256sum -c - || {
  echo "FAIL: $here/ai-prompt sha256 mismatch - nothing installed." >&2
  exit 1
}
python3 -c 'import sys; compile(open(sys.argv[1]).read(), sys.argv[1], "exec")' \
  "$here/ai-prompt"

if [ -e "$bin/ai-prompt" ]; then
  cp "$bin/ai-prompt" "$bin/ai-prompt.old"
  echo "Backed up existing ai-prompt to $bin/ai-prompt.old"
fi

install -m 0755 "$here/ai-prompt" "$bin/ai-prompt"
echo "$expect  $bin/ai-prompt" | sha256sum -c - || {
  echo "FAIL: installed $bin/ai-prompt sha256 mismatch." >&2
  exit 1
}
"$bin/ai-prompt" --help >/dev/null
echo "Installed $bin/ai-prompt"
echo "Nothing was started, loaded, switched, or played."
