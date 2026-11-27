#!/bin/bash
LABEL=com.desk-approver.deskd
launchctl bootout "gui/$UID/$LABEL" 2>/dev/null || true
rm -f "$HOME/Library/LaunchAgents/$LABEL.plist" "$HOME/.desk-approver.sock"
echo "deskd removed"
