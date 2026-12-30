#!/usr/bin/env bash
# ai-lights installer for selekta (Bazzite): venv in home, wrapper in ~/.local/bin.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SHARE="$HOME/.local/share/ai-lights"
BIN="$HOME/.local/bin"
mkdir -p "$SHARE" "$BIN"

if [ ! -x "$SHARE/venv/bin/python" ]; then
  echo "creating venv..."
  python3 -m venv "$SHARE/venv"
fi
echo "installing python-aidot into venv..."
"$SHARE/venv/bin/pip" install --quiet --upgrade "python-aidot==0.3.59"
"$SHARE/venv/bin/python" -c "from aidot.client import AidotClient; print('python-aidot import ok')"

[ -f "$SHARE/ai_lights.py" ] && cp "$SHARE/ai_lights.py" "$SHARE/ai_lights.py.old"
cp "$HERE/ai_lights.py" "$SHARE/ai_lights.py"

[ -f "$BIN/ai-lights" ] && cp "$BIN/ai-lights" "$BIN/ai-lights.old"
cat > "$BIN/ai-lights" <<EOF
#!/usr/bin/env bash
exec "$SHARE/venv/bin/python" "$SHARE/ai_lights.py" "\$@"
EOF
chmod +x "$BIN/ai-lights"

echo "installed: $BIN/ai-lights"
echo "next: ai-lights setup   (type the AiDot password there, on selekta only)"
