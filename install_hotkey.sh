#!/usr/bin/env bash
# Makes F5 (or another key) start/stop listening from ANY window, on GNOME (Ubuntu), Wayland or X11.
# Usage: ./install_hotkey.sh [KEY]     e.g. ./install_hotkey.sh F5   or   ./install_hotkey.sh '<Super>space'
set -e
KEY="${1:-F5}"
DIR="$(cd "$(dirname "$0")" && pwd)"
SCHEMA=org.gnome.settings-daemon.plugins.media-keys
P="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/local-ai-chat/"
CUR="$(gsettings get $SCHEMA custom-keybindings)"
NEW="$(python3 - "$CUR" "$P" <<'PY'
import ast, sys
cur = sys.argv[1]
cur = [] if cur.strip() in ("@as []", "[]") else ast.literal_eval(cur)
if sys.argv[2] not in cur:
    cur.append(sys.argv[2])
print(cur)
PY
)"
gsettings set $SCHEMA custom-keybindings "$NEW"
K="$SCHEMA.custom-keybinding:$P"
gsettings set "$K" name 'Local AI Chat voice'
gsettings set "$K" command "/usr/bin/python3 $DIR/toggle.py"
gsettings set "$K" binding "$KEY"
echo "Done: $KEY now starts/stops listening everywhere (it also starts the assistant if it is closed)."
echo "Note: $KEY no longer reaches other apps. To change it, run this script again with another key."
