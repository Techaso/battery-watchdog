#!/bin/bash
# Battery Watchdog Interactive Control Panel

resolve_cli() {
    for candidate in \
        "/opt/homebrew/bin/battery-watchdog" \
        "/usr/local/bin/battery-watchdog" \
        "$HOME/.local/bin/battery-watchdog"; do
        if [ -x "$candidate" ]; then
            echo "$candidate"
            return 0
        fi
    done
    command -v battery-watchdog 2>/dev/null || return 1
}

CLI_BIN="$(resolve_cli)" || {
    echo "❌ Could not find battery-watchdog CLI."
    echo "Please run ./install.sh from the Battery Watchdog repository first."
    read -p "Press Enter to exit..."
    exit 1
}

clear
while true; do
    echo "====================================================="
    echo "            🔋 Battery Watchdog Control Panel        "
    echo "====================================================="
    "$CLI_BIN" status
    echo "-----------------------------------------------------"
    echo "  [1] 📊 Refresh Status"
    echo "  [2] 🛑 Force Quit High-Consumption Process"
    echo "  [3] ⚪ Manage Whitelist (View / Add / Remove)"
    echo "  [4] 🧪 Test Pop-up Alert Now (5s simulation)"
    echo "  [5] 📜 View Recent Logs"
    echo "  [6] ⏸️  Pause Monitoring..."
    echo "  [7] ▶️  Resume Monitoring"
    echo "  [8] ⏹️  STOP Watchdog (halt background monitoring)"
    echo "  [9] ▶️  START Watchdog (resume background service)"
    echo "  [10] 🔄 Restart Watchdog"
    echo "  [11] 🗑️ Completely Uninstall Watchdog"
    echo "  [0] 🚪 Exit"
    echo "-----------------------------------------------------"
    read -p "Select an option [0-11]: " choice
    echo ""

    case "$choice" in
        1)
            # Will loop and refresh
            ;;
        2)
            "$CLI_BIN" kill
            read -p "Press Enter to return to menu..."
            ;;
        3)
            clear
            echo "====================================================="
            echo "            ⚪ Whitelist Management                  "
            echo "====================================================="
            "$CLI_BIN" whitelist
            echo "-----------------------------------------------------"
            echo "  [1] ➕ Add process to Whitelist"
            echo "  [2] 🗑️ Remove process from Whitelist"
            echo "  [0] ⬅️ Back to Main Menu"
            echo "-----------------------------------------------------"
            read -p "Select option [0-2]: " wl_choice
            case "$wl_choice" in
                1)
                    read -p "Enter process or app name to whitelist: " add_target
                    if [ -n "$add_target" ]; then
                        "$CLI_BIN" whitelist add "$add_target"
                    fi
                    ;;
                2)
                    read -p "Enter process name to remove: " rm_target
                    if [ -n "$rm_target" ]; then
                        "$CLI_BIN" whitelist remove "$rm_target"
                    fi
                    ;;
                *)
                    ;;
            esac
            read -p "Press Enter to return to menu..."
            ;;
        4)
            echo "Running test simulation..."
            "$CLI_BIN" test
            read -p "Press Enter to return to menu..."
            ;;
        5)
            "$CLI_BIN" logs 20
            read -p "Press Enter to return to menu..."
            ;;
        6)
            echo "Choose pause duration:"
            echo "  [1] 1 Hour"
            echo "  [2] 2 Hours"
            echo "  [3] 4 Hours"
            echo "  [4] Until Tomorrow (12 Hours)"
            echo "  [5] Until Manually Resumed"
            read -p "Choice [1-5]: " p_choice
            case "$p_choice" in
                1) "$CLI_BIN" pause 1h ;;
                2) "$CLI_BIN" pause 2h ;;
                3) "$CLI_BIN" pause 4h ;;
                4) "$CLI_BIN" pause 12h ;;
                5) "$CLI_BIN" pause manual ;;
                *) echo "Invalid choice." ;;
            esac
            read -p "Press Enter to continue..."
            ;;
        7)
            "$CLI_BIN" resume
            read -p "Press Enter to continue..."
            ;;
        8)
            "$CLI_BIN" stop
            read -p "Press Enter to continue..."
            ;;
        9)
            "$CLI_BIN" start
            read -p "Press Enter to continue..."
            ;;
        10)
            "$CLI_BIN" restart
            read -p "Press Enter to continue..."
            ;;
        11)
            read -p "Are you sure you want to completely uninstall Battery Watchdog? (y/N): " confirm
            if [[ "$confirm" =~ ^[Yy]$ ]]; then
                "$CLI_BIN" uninstall
                echo "Exiting..."
                exit 0
            fi
            ;;
        0)
            echo "Goodbye!"
            exit 0
            ;;
        *)
            echo "Invalid selection. Please choose 0-11."
            sleep 1
            ;;
    esac
    clear
done
