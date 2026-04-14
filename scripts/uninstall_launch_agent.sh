#!/usr/bin/env bash
set -euo pipefail
TARGET_PLIST="$HOME/Library/LaunchAgents/com.ajinkya.posturemonitor.cli.plist"
launchctl unload "$TARGET_PLIST" >/dev/null 2>&1 || true
rm -f "$TARGET_PLIST"
echo "Removed $TARGET_PLIST"
