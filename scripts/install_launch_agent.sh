#!/usr/bin/env bash
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PLIST_TEMPLATE="$PROJECT_DIR/launchd/com.ajinkya.posturemonitor.cli.plist"
TARGET_DIR="$HOME/Library/LaunchAgents"
TARGET_PLIST="$TARGET_DIR/com.ajinkya.posturemonitor.cli.plist"
mkdir -p "$TARGET_DIR" "$PROJECT_DIR/logs"
if [[ -x "$PROJECT_DIR/.venv/bin/python" ]]; then
  PYTHON_BIN="$PROJECT_DIR/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="$(command -v python3)"
else
  echo "python3 not found"
  exit 1
fi
sed -e "s|__PYTHON_BIN__|$PYTHON_BIN|g" -e "s|__PROJECT_DIR__|$PROJECT_DIR|g" "$PLIST_TEMPLATE" > "$TARGET_PLIST"
launchctl unload "$TARGET_PLIST" >/dev/null 2>&1 || true
launchctl load "$TARGET_PLIST"
launchctl start com.ajinkya.posturemonitor.cli || true
echo "Installed $TARGET_PLIST"
