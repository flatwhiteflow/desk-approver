#!/bin/bash
# Installs deskd as a launchd user agent. Re-run after moving the repo.
set -euo pipefail
HOST_DIR="$(cd "$(dirname "$0")/.." && pwd)"
LABEL=com.desk-approver.deskd
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
if [ ! -x "$HOST_DIR/.venv/bin/python" ]; then
  python3 -m venv "$HOST_DIR/.venv"
  "$HOST_DIR/.venv/bin/pip" -q install pyserial pillow numpy
fi
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<PL
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array>
    <string>$HOST_DIR/.venv/bin/python</string><string>-m</string><string>deskapprover.deskd</string>
  </array>
  <key>WorkingDirectory</key><string>$HOST_DIR</string>
  <key>EnvironmentVariables</key><dict>
    <key>DESK_DAILY_MANIFEST</key><string>${DESK_DAILY_MANIFEST:-}</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardErrorPath</key><string>$HOME/Library/Logs/deskd.log</string>
  <key>StandardOutPath</key><string>$HOME/Library/Logs/deskd.log</string>
</dict></plist>
PL
launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
for i in 1 2 3 4 5; do  # bootout finishes asynchronously; retry until launchd lets go
  launchctl bootstrap "gui/$UID" "$PLIST" 2>/dev/null && break
  sleep 1
done
echo "deskd installed; logs: ~/Library/Logs/deskd.log"
