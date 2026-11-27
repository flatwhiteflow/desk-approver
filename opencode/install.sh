#!/bin/bash
# Links the Desk Approver plugin into opencode's global plugin dir. --uninstall removes it.
set -euo pipefail
DEST="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/plugins/desk-approver.js"
if [ "${1:-}" = "--uninstall" ]; then rm -f "$DEST"; echo "removed $DEST"; exit 0; fi
SRC="$(cd "$(dirname "$0")" && pwd)/desk-approver.js"
mkdir -p "$(dirname "$DEST")"
ln -sf "$SRC" "$DEST"
echo "linked $DEST → $SRC (restart opencode)"
