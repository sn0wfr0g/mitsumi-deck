#!/bin/bash
# ai-kbd installer: home-folder only, no OS changes.
set -e
DEST="$HOME/.local/share/ai-kbd"
BIN="$HOME/.local/bin"
mkdir -p "$DEST" "$BIN"
[ -f "$DEST/ai_kbd.py" ] && cp "$DEST/ai_kbd.py" "$DEST/ai_kbd.py.old"
cp "$(dirname "$0")/ai_kbd.py" "$DEST/ai_kbd.py"
[ -f "$BIN/ai-kbd" ] && cp "$BIN/ai-kbd" "$BIN/ai-kbd.old"
cat > "$BIN/ai-kbd" <<EOF
#!/bin/bash
exec python3 "$DEST/ai_kbd.py" "\$@"
EOF
chmod +x "$BIN/ai-kbd"
echo "installed: $BIN/ai-kbd"
echo
echo "One-time permission rule (needs sudo, then replug keyboard):"
echo '  echo '\''KERNEL=="hidraw*", ATTRS{idVendor}=="258a", ATTRS{idProduct}=="010c", TAG+="uaccess"'\'' | sudo tee /etc/udev/rules.d/99-k740.rules'
echo "  sudo udevadm control --reload-rules"
