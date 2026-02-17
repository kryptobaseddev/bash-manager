#!/usr/bin/env bash
# Install Bash Manager desktop integration
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")" && pwd)"
DESKTOP_DIR="$HOME/.local/share/applications"
STATE_DIR="$HOME/.local/state/bash-manager"

echo "Installing Bash Manager..."

# Create state directory
mkdir -p "$STATE_DIR"

# Make scripts executable
chmod +x "$APP_DIR/launcher.sh" "$APP_DIR/stop.sh"

# Install desktop file with correct launcher path
mkdir -p "$DESKTOP_DIR"
sed "s|LAUNCHER_PATH|$APP_DIR/launcher.sh|g" "$APP_DIR/bash-manager.desktop" \
    > "$DESKTOP_DIR/bash-manager.desktop"
chmod +x "$DESKTOP_DIR/bash-manager.desktop"

# Install Python dependencies if not present
if ! python3 -c "import flask" 2>/dev/null; then
    echo "Installing Flask..."
    pip3 install --user flask
fi

# Update desktop database
update-desktop-database "$DESKTOP_DIR" 2>/dev/null || true

echo "Installation complete."
echo ""
echo "Launch from:"
echo "  - Application menu: search 'Bash Manager'"
echo "  - Terminal: $APP_DIR/launcher.sh"
echo "  - Stop: $APP_DIR/stop.sh"
