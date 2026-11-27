#!/usr/bin/env bash
# ==============================================================================
# Battery Watchdog - Installation & Deployment Script
# Installs daemon, CLI, macOS app, and LaunchAgent for Apple Silicon Macs.
# Prefers Homebrew bin if available, falling back to ~/.local/bin.
# ==============================================================================

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DRY_RUN=false
FORCE_CONFIG=false
NO_DESKTOP=false

# Target Paths
DAEMON_DIR="$HOME/Library/Application Support/BatteryWatchdog"
DAEMON_TARGET="$DAEMON_DIR/watchdog.py"
LOCAL_BIN_DIR="$HOME/.local/bin"
LOCAL_BIN_TARGET="$LOCAL_BIN_DIR/battery-watchdog"
PLIST_DIR="$HOME/Library/LaunchAgents"
PLIST_TARGET="$PLIST_DIR/com.user.batterywatchdog.plist"
PLIST_TEMPLATE="$SCRIPT_DIR/com.user.batterywatchdog.plist.template"
CONFIG_DIR="$HOME/.config/battery-watchdog"
CONFIG_TARGET="$CONFIG_DIR/config.json"
DESKTOP_TARGET="$HOME/Desktop/Battery Watchdog.command"
APP_TARGET="$HOME/Applications/BatteryWatchdog.app"
LOGS_DIR="$HOME/Library/Logs/BatteryWatchdog"

# Parse CLI arguments
for arg in "$@"; do
    case "$arg" in
        --dry-run)
            DRY_RUN=true
            ;;
        --force-config)
            FORCE_CONFIG=true
            ;;
        --no-desktop)
            NO_DESKTOP=true
            ;;
        -h|--help)
            echo "Usage: ./install.sh [OPTIONS]"
            echo ""
            echo "Options:"
            echo "  --dry-run        Print actions without modifying your system"
            echo "  --force-config   Overwrite ~/.config/battery-watchdog/config.json with repo default"
            echo "  --no-desktop     Skip creating the Desktop 'Battery Watchdog.command' shortcut"
            echo "  -h, --help       Show this help message"
            exit 0
            ;;
        *)
            echo "Unknown option: $arg"
            echo "Run './install.sh --help' for usage."
            exit 1
            ;;
    esac
done

echo "====================================================="
echo "       🔋 Battery Watchdog Deploy / Install          "
echo "====================================================="
if [ "$DRY_RUN" = true ]; then
    echo "🔍 [DRY RUN MODE] No changes will be written."
fi

# 0a. Architecture Check (Apple Silicon target)
ARCH="$(uname -m)"
if [ "$ARCH" != "arm64" ]; then
    echo ""
    echo "⚠️  Warning: Battery Watchdog is designed for Apple Silicon Macs (arm64)."
    echo "   Detected architecture: $ARCH. Per-process GPU metrics require Apple Silicon."
fi

# 0b. Detect Working Python 3.8+ (safe against macOS /usr/bin/python3 CLT stub)
find_python3() {
    local candidates=()
    if command -v brew >/dev/null 2>&1; then
        local brew_py
        brew_py="$(brew --prefix 2>/dev/null)/bin/python3"
        candidates+=("$brew_py")
    fi
    candidates+=(
        "/opt/homebrew/bin/python3"
        "/usr/local/bin/python3"
        "/Library/Frameworks/Python.framework/Versions/Current/bin/python3"
    )
    if command -v python3 >/dev/null 2>&1; then
        local path_py
        path_py="$(command -v python3)"
        if [ "$path_py" != "/usr/bin/python3" ]; then
            candidates+=("$path_py")
        fi
    fi
    # Only probe /usr/bin/python3 if Xcode Command Line Tools are installed
    if xcode-select -p >/dev/null 2>&1; then
        candidates+=("/usr/bin/python3")
    fi

    local cand
    for cand in "${candidates[@]}"; do
        if [ -x "$cand" ] && "$cand" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 8) else 1)' 2>/dev/null; then
            echo "$cand"
            return 0
        fi
    done
    return 1
}

PYTHON_BIN="$(find_python3 || true)"
if [ -z "$PYTHON_BIN" ]; then
    echo ""
    echo "❌ Python 3.8+ is required but no working Python 3 interpreter was found."
    echo ""
    echo "You can install Python 3 without Homebrew using either option:"
    echo "  1. Apple Command Line Tools:  xcode-select --install"
    echo "  2. Official macOS installer:  https://www.python.org/downloads/macos/"
    exit 1
fi

# 0c. Resolve CLI Install Location (Prefer Homebrew bin if available, else ~/.local/bin)
BREW_BIN=""
if command -v brew >/dev/null 2>&1; then
    BREW_PREFIX="$(brew --prefix 2>/dev/null || true)"
    if [ -n "$BREW_PREFIX" ] && [ -d "$BREW_PREFIX/bin" ] && [ -w "$BREW_PREFIX/bin" ]; then
        BREW_BIN="$BREW_PREFIX/bin"
    fi
elif [ -d "/opt/homebrew/bin" ] && [ -w "/opt/homebrew/bin" ]; then
    BREW_BIN="/opt/homebrew/bin"
fi

if [ -n "$BREW_BIN" ]; then
    CLI_TARGET="$BREW_BIN/battery-watchdog"
    USE_LOCAL_SYMLINK=true
else
    CLI_TARGET="$LOCAL_BIN_TARGET"
    USE_LOCAL_SYMLINK=false
fi

echo ""
echo "▶ Environment detected:"
echo "  • Architecture: $ARCH"
echo "  • Python 3:     $PYTHON_BIN ($("$PYTHON_BIN" --version 2>&1))"
echo "  • CLI target:   $CLI_TARGET"

# 1. Pre-deployment Syntax Validation
echo ""
echo "▶ 1. Validating syntax of workspace files..."

"$PYTHON_BIN" -m py_compile "$SCRIPT_DIR/watchdog.py"
echo "  ✓ watchdog.py: Python syntax OK"

"$PYTHON_BIN" -m py_compile "$SCRIPT_DIR/battery-watchdog"
echo "  ✓ battery-watchdog: Python syntax OK"

bash -n "$SCRIPT_DIR/Battery Watchdog.command"
echo "  ✓ Battery Watchdog.command: Bash syntax OK"

if [ -f "$SCRIPT_DIR/BatteryWatchdog.applescript" ]; then
    osacompile -o /tmp/bw_syntax_check.scpt "$SCRIPT_DIR/BatteryWatchdog.applescript"
    rm -f /tmp/bw_syntax_check.scpt
    echo "  ✓ BatteryWatchdog.applescript: AppleScript syntax OK"
fi

if [ "$DRY_RUN" = true ]; then
    echo ""
    echo "▶ Dry Run Summary (Files that would be deployed):"
    echo "  • $SCRIPT_DIR/watchdog.py -> $DAEMON_TARGET"
    echo "  • $SCRIPT_DIR/battery-watchdog -> $CLI_TARGET"
    if [ "$USE_LOCAL_SYMLINK" = true ]; then
        echo "  • $CLI_TARGET -> $LOCAL_BIN_TARGET (symlink)"
    fi
    if [ "$NO_DESKTOP" = false ]; then
        echo "  • $SCRIPT_DIR/Battery Watchdog.command -> $DESKTOP_TARGET"
    else
        echo "  • Desktop shortcut skipped (--no-desktop)"
    fi
    echo "  • $PLIST_TEMPLATE -> $PLIST_TARGET (rendered for $USER)"
    echo "  • $SCRIPT_DIR/config.json -> $CONFIG_TARGET (force=$FORCE_CONFIG)"
    echo "  • $SCRIPT_DIR/BatteryWatchdog.applescript -> $APP_TARGET (compiled locally)"
    echo "  • launchctl reload $PLIST_TARGET"
    echo ""
    echo "✅ Dry run completed successfully."
    exit 0
fi

# 2. Ensure Required Directories Exist
echo ""
echo "▶ 2. Ensuring system directories exist..."
mkdir -p "$DAEMON_DIR"
mkdir -p "$LOCAL_BIN_DIR"
mkdir -p "$PLIST_DIR"
mkdir -p "$CONFIG_DIR"
mkdir -p "$LOGS_DIR"
mkdir -p "$HOME/Applications"

# 3. Deploy Daemon Core
echo ""
echo "▶ 3. Installing Watchdog Daemon Core..."
cp "$SCRIPT_DIR/watchdog.py" "$DAEMON_TARGET"
chmod +x "$DAEMON_TARGET"
echo "  ✓ Installed to: $DAEMON_TARGET"

# 4. Deploy Management CLI Tool
echo ""
echo "▶ 4. Installing Management CLI Tool..."
cp "$SCRIPT_DIR/battery-watchdog" "$CLI_TARGET"
chmod +x "$CLI_TARGET"
echo "  ✓ Installed to: $CLI_TARGET"

if [ "$USE_LOCAL_SYMLINK" = true ]; then
    ln -sf "$CLI_TARGET" "$LOCAL_BIN_TARGET"
    echo "  ✓ Symlinked to: $LOCAL_BIN_TARGET"
fi

# 5. Deploy Desktop Double-Click Controller
echo ""
if [ "$NO_DESKTOP" = false ]; then
    echo "▶ 5. Installing Desktop Controller..."
    cp "$SCRIPT_DIR/Battery Watchdog.command" "$DESKTOP_TARGET"
    chmod +x "$DESKTOP_TARGET"
    echo "  ✓ Installed to: $DESKTOP_TARGET"
else
    echo "▶ 5. Skipping Desktop Controller (--no-desktop)."
fi

# 6. Deploy Configuration
echo ""
echo "▶ 6. Checking User Configuration..."
if [ ! -f "$CONFIG_TARGET" ] || [ "$FORCE_CONFIG" = true ]; then
    cp "$SCRIPT_DIR/config.json" "$CONFIG_TARGET"
    echo "  ✓ Installed config to: $CONFIG_TARGET"
else
    echo "  ℹ Existing config found at $CONFIG_TARGET (preserved). Use --force-config to overwrite."
fi

# 7. Compile and Deploy macOS Applet Directly to ~/Applications
echo ""
echo "▶ 7. Compiling & Installing macOS Application..."
pkill -f "BatteryWatchdog.app/Contents/MacOS/applet" 2>/dev/null || true
rm -rf "$APP_TARGET"
osacompile -o "$APP_TARGET" "$SCRIPT_DIR/BatteryWatchdog.applescript"
echo "  ✓ Compiled & installed to: $APP_TARGET"

# 8. Generate LaunchAgent & Reload Daemon
echo ""
echo "▶ 8. Configuring and Reloading LaunchAgent Background Service..."
"$PYTHON_BIN" - "$PLIST_TEMPLATE" "$PLIST_TARGET" "$PYTHON_BIN" "$DAEMON_TARGET" "$LOGS_DIR" <<'PYEOF'
import sys
from pathlib import Path

tpl_path, out_path, py_bin, daemon_path, logs_dir = sys.argv[1:6]
content = Path(tpl_path).read_text(encoding="utf-8")
content = (
    content.replace("__PYTHON_BIN__", py_bin)
    .replace("__DAEMON_TARGET__", daemon_path)
    .replace("__LOGS_DIR__", logs_dir)
)
Path(out_path).write_text(content, encoding="utf-8")
PYEOF
chmod 644 "$PLIST_TARGET"

launchctl unload "$PLIST_TARGET" 2>/dev/null || true
launchctl load -w "$PLIST_TARGET"
echo "  ✓ LaunchAgent loaded: $PLIST_TARGET"

sleep 1

# 9. Verify Active Daemon Status
echo ""
echo "▶ 9. Verifying service status..."
if "$CLI_TARGET" status; then
    echo ""
    echo "====================================================="
    echo "  🎉 Battery Watchdog successfully installed & running!"
    echo "====================================================="
else
    echo "⚠️  Warning: Unable to verify status via $CLI_TARGET."
fi

if [ "$USE_LOCAL_SYMLINK" = false ] && [[ ":$PATH:" != *":$LOCAL_BIN_DIR:"* ]]; then
    echo ""
    echo "ℹ️  Note: $LOCAL_BIN_DIR is not currently in your PATH."
    echo "   Add it to your shell config to run 'battery-watchdog' from any terminal:"
    echo "     echo 'export PATH=\"\$HOME/.local/bin:\$PATH\"' >> ~/.zshrc && source ~/.zshrc"
fi
