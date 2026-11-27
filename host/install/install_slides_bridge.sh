#!/bin/bash
# Registers the Slides presenter bridge (Chrome native messaging) for Chrome-family browsers.
# Only the extension in ../chrome (fixed ID) is allowed to start it. --uninstall removes it.
set -euo pipefail
HOST_DIR="$(cd "$(dirname "$0")/.." && pwd)"
REPO="$(cd "$HOST_DIR/.." && pwd)"
NAME=com.desk_approver.slides
EXT_ID="$(cat "$REPO/chrome/EXTENSION_ID")"
# Chrome-started processes may not read ~/Downloads, ~/Documents or ~/Desktop (macOS privacy),
# so the bridge (stdlib only) is copied to an unprotected place and run with the system Python.
APP_DIR="$HOME/Library/Application Support/desk-approver"
LAUNCHER="$APP_DIR/slides_host_launcher.sh"
DIRS=(
  "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
  "$HOME/Library/Application Support/BraveSoftware/Brave-Browser/NativeMessagingHosts"
  "$HOME/Library/Application Support/Microsoft Edge/NativeMessagingHosts"
  "$HOME/Library/Application Support/Arc/User Data/NativeMessagingHosts"
  "$HOME/Library/Application Support/Chromium/NativeMessagingHosts"
)
if [ "${1:-}" = "--uninstall" ]; then
  for d in "${DIRS[@]}"; do rm -f "$d/$NAME.json"; done
  rm -rf "$APP_DIR"; echo "Slides bridge removed"; exit 0
fi
PY="$(command -v python3)"
mkdir -p "$APP_DIR"
cp "$HOST_DIR/hooks/slides_host.py" "$APP_DIR/slides_host.py"
cat > "$LAUNCHER" <<SH
#!/bin/sh
exec "$PY" "$APP_DIR/slides_host.py" "\$@"
SH
chmod +x "$LAUNCHER"
for d in "${DIRS[@]}"; do
  parent="$(dirname "$d")"
  [ -d "$parent" ] || continue
  mkdir -p "$d"
  cat > "$d/$NAME.json" <<JSON
{
  "name": "$NAME",
  "description": "Desk Approver Slides presenter bridge",
  "path": "$LAUNCHER",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://$EXT_ID/"]
}
JSON
  echo "registered for: $parent"
done
echo "Now load the extension: chrome://extensions → Developer mode → Load unpacked → $REPO/chrome"
