#!/usr/bin/env bash
# ==============================================================================
# Battery Watchdog - Complete Uninstallation Script
# Removes daemon, LaunchAgent, CLI, shortcuts, and application from macOS.
# ==============================================================================

set -euo pipefail

PURGE=false
FORCE=false

for arg in "$@"; do
    case "$arg" in
        --purge)
            PURGE=true
            ;;
        -f|--force)
            FORCE=true
            ;;
        -h|--help)
            echo "Usage: ./uninstall.sh [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  -f, --force   Skip interactive confirmation prompt"
            echo "  --purge       Also remove ~/.config/battery-watchdog and ~/Library/Logs/BatteryWatchdog"
            echo "  -h, --help    Show this help message"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg"
            exit 1
            ;;
    esac
done

if [ "$FORCE" = false ]; then
    echo "====================================================="
    echo "        🗑️  Battery Watchdog Uninstaller            "
    echo "====================================================="
    read -p "Are you sure you want to completely uninstall Battery Watchdog? (y/N): " confirm
    if [[ ! "$confirm" =~ ^[Yy]$ ]]; then
        echo "Cancelled."
        exit 0
    fi
fi

echo ""
echo "▶ 1. Unloading and removing LaunchAgent..."
PLIST_FILE="$HOME/Library/LaunchAgents/com.user.batterywatchdog.plist"
if [ -f "$PLIST_FILE" ]; then
    launchctl unload "$PLIST_FILE" 2>/dev/null || true
    rm -f "$PLIST_FILE"
    echo "  ✓ Unloaded and removed $PLIST_FILE"
fi

echo "▶ 2. Terminating any running daemon processes..."
pkill -f "BatteryWatchdog/watchdog.py" 2>/dev/null || true
echo "  ✓ Stopped daemon process"

echo "▶ 3. Removing system binaries and application support..."
rm -rf "$HOME/Library/Application Support/BatteryWatchdog"
for cli_path in \
    "$HOME/.local/bin/battery-watchdog" \
    "/opt/homebrew/bin/battery-watchdog" \
    "/usr/local/bin/battery-watchdog"; do
    if [ -e "$cli_path" ] || [ -L "$cli_path" ]; then
        if rm -f "$cli_path" 2>/dev/null; then
            echo "  ✓ Removed $cli_path"
        else
            echo "  ⚠️  Could not remove $cli_path (try: sudo rm -f \"$cli_path\")"
        fi
    fi
done
echo "  ✓ Removed daemon core and CLI binaries"

echo "▶ 4. Removing Desktop shortcut & macOS App..."
rm -f "$HOME/Desktop/Battery Watchdog.command"
rm -rf "$HOME/Applications/BatteryWatchdog.app"
rm -rf "$HOME/Desktop/BatteryWatchdog.app" 2>/dev/null || true
echo "  ✓ Removed Desktop controller and BatteryWatchdog.app"

if [ "$PURGE" = true ]; then
    echo "▶ 5. Purging configuration and logs..."
    rm -rf "$HOME/.config/battery-watchdog"
    rm -rf "$HOME/Library/Logs/BatteryWatchdog"
    echo "  ✓ Removed config and logs"
else
    echo "ℹ Configuration (~/.config/battery-watchdog) and logs (~/Library/Logs/BatteryWatchdog) were preserved. (Run with --purge to remove them)."
fi

echo ""
echo "====================================================="
echo "✅ Battery Watchdog uninstalled successfully."
echo "====================================================="
