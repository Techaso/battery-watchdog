# Battery Watchdog 🔋

> Continuous background monitoring daemon, native macOS app, Desktop control panel, and CLI to safeguard **Apple Silicon MacBook** battery health and prevent runaway CPU/GPU drain.

---

## 📖 About

Background helpers, stuck browser renderers, runaway build tasks, and rogue daemons can silently peg your MacBook's CPU or GPU for hours, draining your battery, heating up your Mac, and slowing down everything else without any built-in macOS warning.

**Battery Watchdog** solves this by running an ultra-lightweight background daemon (`LaunchAgent`, using `< 0.1%` CPU and ~15 MB RAM) tailored for **Apple Silicon Macs**:

1. **Monitors continuously**: Samples per-process CPU and Apple Silicon GPU utilization every **20 seconds**.
2. **Ignores brief spikes**: Normal activity (opening an app, compiling briefly, loading a heavy page) drops back down quickly and is never interrupted.
3. **Catches sustained drain**: When any non-whitelisted process stays at **≥ 30% CPU or ≥ 30% GPU continuously for 3 minutes (180s)**, Battery Watchdog plays an optional chime, posts a fullscreen-visible notification banner, and pops up a native macOS alert with full diagnostics (PID, parent process, RAM, runtime, power state, and command path).
4. **Gives you instant control**: From the alert (or anytime via the **BatteryWatchdog.app** GUI, **Desktop Control Panel**, or **`battery-watchdog` CLI**), you can cleanly **Quit / Kill** the process tree, **Whitelist** trusted apps permanently, **Ignore** for 1 hour, **Pause** monitoring, or inspect detailed episode logs.

---

## ✨ Key Features

- **Continuous CPU & Apple Silicon GPU Monitoring**:
  - Samples all active processes every 20 seconds using native macOS `ps` and Apple Silicon `ioreg` (`IOAccelerator` / `AGXDeviceUserClient`) telemetry.
  - Monitors on both AC power and battery by default (configurable to battery-only via `only_on_battery`).
- **Smart Sustained-Duration Detection**:
  - Triggers an alert only when **CPU ≥ 30% OR GPU ≥ 30%** persists continuously for **3 minutes (180 seconds)**.
  - Brief spikes automatically resolve and are logged without bothering you.
- **Zero-Permission Native macOS Alerts & Banners**:
  - Displays a native macOS critical alert dialog (`osascript`) directly via `current application` (no TCC AppleEvents `-1743` prompt required), plus a top-right notification banner across all Spaces and full-screen apps, with an optional chime (`Ping.aiff`).
  - Shows full process diagnostics inside every alert:
    - **Process Name & PID**
    - **User / Owner**
    - **Parent Process & PPID** (e.g., Chrome, Terminal, VS Code)
    - **Resource Usage** (CPU %, GPU %, and sustained high-usage duration)
    - **Resident Memory (RAM)** in MB/GB and percentage
    - **Total Process Runtime / Uptime**
    - **Power State** (Battery % / charging status or AC power)
    - **Executable Path / Command Line**
  - Three direct actions:
    - **`Quit / Kill`** _(Default)_: Sends `SIGTERM` for up to 2 seconds for clean shutdown, then escalates to `SIGKILL` and cleans up child subprocesses.
    - **`Whitelist`**: Permanently adds the app/process to `whitelisted_names` in `~/.config/battery-watchdog/config.json`.
    - **`Ignore 1h`**: Temporarily silences alerts for that process/PID for 60 minutes (persisted across restarts).
- **Detailed Uptime & Episode Logging**:
  - Logs initial detection (`[Total Uptime: ...]`), 60-second ongoing high-usage updates, and episode completion (`Returned to normal usage` or `Process exited` with peak CPU/GPU).
- **Zero Third-Party Dependencies**:
  - Built purely with Python 3 standard library, Bash, AppleScript, and built-in macOS utilities (`ps`, `ioreg`, `pmset`, `osascript`, `osacompile`, `afplay`, `launchctl`). **Homebrew is not required.**

---

## 📋 Requirements

- **Hardware**: **Apple Silicon Mac** (`arm64`: M1, M2, M3, M4 series) for full CPU + per-process GPU telemetry.
- **OS**: macOS (with built-in `osacompile`, `launchctl`, `pmset`, `ioreg`).
- **Python**: Python 3.8+
  - Works with Xcode Command Line Tools (`xcode-select --install`), Homebrew Python, or the official [python.org macOS installer](https://www.python.org/downloads/macos/).
  - **Homebrew is optional**: if Homebrew is installed, the CLI installs into Homebrew's `bin` directory (with a symlink in `~/.local/bin`); otherwise, it installs directly to `~/.local/bin` with zero `sudo` required.

---

## 🚀 Quick Installation

```bash
git clone https://github.com/Techaso/battery-watchdog.git
cd battery-watchdog
./install.sh
```

### Installer Options

```bash
./install.sh --dry-run        # Validate syntax and preview target paths without making changes
./install.sh --no-desktop     # Skip creating ~/Desktop/Battery Watchdog.command
./install.sh --force-config   # Overwrite ~/.config/battery-watchdog/config.json with repo defaults
./install.sh --help           # Show all options
```

> **Note for non-Homebrew users**: If `~/.local/bin` is not already in your `PATH`, add it once to `~/.zshrc`:
>
> ```bash
> echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
> ```

### What Gets Installed

| Component          | Destination on Your Mac                                                                                                                                 | Purpose                                                          |
| ------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------- |
| Core Daemon        | `~/Library/Application Support/BatteryWatchdog/watchdog.py`                                                                                             | Background CPU/GPU monitor and alert presenter                   |
| Management CLI     | `/opt/homebrew/bin/battery-watchdog` _(if Homebrew is present)_<br/>or `~/.local/bin/battery-watchdog` _(fallback; also symlinked when using Homebrew)_ | Global `battery-watchdog` terminal command                       |
| macOS App          | `~/Applications/BatteryWatchdog.app` _(compiled locally via `osacompile`)_                                                                              | Launch from Spotlight (`Cmd + Space`), Finder, or Dock           |
| Desktop Controller | `~/Desktop/Battery Watchdog.command` _(unless `--no-desktop`)_                                                                                          | Double-click interactive Terminal control menu                   |
| LaunchAgent        | `~/Library/LaunchAgents/com.user.batterywatchdog.plist`                                                                                                 | Auto-starts daemon at login and keeps it alive                   |
| User Config        | `~/.config/battery-watchdog/config.json`                                                                                                                | Thresholds, intervals, sound, and process whitelist              |
| Logs & State       | `~/Library/Logs/BatteryWatchdog/` & `~/.config/battery-watchdog/`                                                                                       | Operational logs (`watchdog.log`) and runtime/pause/ignore state |

---

## 🎮 Three Ways to Control Battery Watchdog

### 1. Native macOS App (`BatteryWatchdog.app`)

Open from **Spotlight** (`Cmd + Space` → `BatteryWatchdog`) or `~/Applications/BatteryWatchdog.app` for native GUI dialogs:

- Pause / Resume Monitoring (1h, 2h, 4h, 12h, or manual)
- Force Quit High-Usage Processes (interactive list or manual PID)
- Manage Whitelist (view, add, multi-select remove)
- Check Status Details & View Recent Logs
- Run 5s Test Alert / Start & Stop Daemon

### 2. Desktop Control Panel (`Battery Watchdog.command`)

Double-click `~/Desktop/Battery Watchdog.command` for a numbered Terminal menu covering status, force quit, whitelist management, test alert, logs, pause/resume, start/stop/restart, and uninstall.

### 3. Global CLI (`battery-watchdog`)

```bash
# Service status, active power state, and tracked violations
battery-watchdog status

# List processes currently exceeding thresholds
battery-watchdog violators
battery-watchdog violators --lines
battery-watchdog violators --json

# Force quit a high-consumption process and its child subprocess tree
battery-watchdog kill              # Interactive selection menu
battery-watchdog kill <PID>        # Kill a specific PID
battery-watchdog kill all          # Kill all current violators

# Manage Whitelist (processes exempt from alerts)
battery-watchdog whitelist                 # List whitelisted patterns
battery-watchdog whitelist add <name>      # Add process/app to whitelist
battery-watchdog whitelist remove <name>   # Remove from whitelist (track again)

# Pause & resume monitoring
battery-watchdog pause 1h          # Pause for 30m, 1h, 2h, 4h, 12h, or manual
battery-watchdog resume            # Resume immediately

# Service lifecycle
battery-watchdog start             # Start background service
battery-watchdog stop              # Stop background service
battery-watchdog restart           # Reload config and restart daemon

# Testing & Logs
battery-watchdog test              # Spawn safe simulated alert with chime
battery-watchdog logs [lines]      # View recent operational logs (default: 25)
battery-watchdog uninstall         # Uninstall daemon, LaunchAgent, CLI, and app
```

---

## ⚙️ Configuration (`~/.config/battery-watchdog/config.json`)

| Key                          | Default                              | Description                                                                                                                                                                                                |
| ---------------------------- | ------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `cpu_threshold_percent`      | `30.0`                               | Minimum CPU % to count as high usage                                                                                                                                                                       |
| `gpu_threshold_percent`      | `30.0`                               | Minimum GPU % to count as high usage                                                                                                                                                                       |
| `sustained_duration_seconds` | `180`                                | Continuous seconds above threshold before alerting (3 minutes)                                                                                                                                             |
| `sample_interval_seconds`    | `20`                                 | Seconds between monitoring samples                                                                                                                                                                         |
| `ignore_duration_seconds`    | `3600`                               | Seconds to silence alerts when clicking **Ignore 1h**                                                                                                                                                      |
| `only_on_battery`            | `false`                              | Set `true` to monitor only when unplugged from AC power                                                                                                                                                    |
| `play_sound`                 | `true`                               | Play alert chime (`afplay`) when threshold is breached                                                                                                                                                     |
| `sound_file`                 | `"/System/Library/Sounds/Ping.aiff"` | Path to macOS alert sound file                                                                                                                                                                             |
| `whitelisted_names`          | System defaults + `mediaanalysisd`   | Case-insensitive process/app names exempt from alerts (`kernel_task`, `launchd`, `WindowServer`, `loginwindow`, `diskarbitrationd`, `powerd`, `logd`, `watchdog.py`, `battery-watchdog`, `mediaanalysisd`) |

---

## 🗑️ Uninstalling

From the repository folder:

```bash
./uninstall.sh           # Remove daemon, LaunchAgent, CLI, app, and Desktop shortcut (preserves config & logs)
./uninstall.sh --purge   # Remove everything including ~/.config/battery-watchdog and ~/Library/Logs/BatteryWatchdog
```

Or run `battery-watchdog uninstall` from anywhere (or option `[11]` in `Battery Watchdog.command`).

---

## 🔍 FAQ & Troubleshooting

### Why didn't I get a pop-up when an app's `[Total Uptime]` was over 3 minutes?

- **Total Process Uptime** (`[Total Uptime: 2d 24m]`) is how long the application has been open since launch (e.g., Safari open for 2 days). Battery Watchdog does **not** alert just because an app has been open for 3 minutes.
- **Sustained High Usage** (`[High Usage: ...]`) is how long CPU or GPU stays continuously $\ge 30\%$. An alert pop-up only triggers when high resource consumption persists uninterrupted for **180 seconds (3 minutes)**. Brief spikes under 20–180 seconds are logged cleanly as resolved episodes without interrupting you.

### `command not found: battery-watchdog`

If you installed without Homebrew, ensure `~/.local/bin` is in your `PATH`:

```bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc && source ~/.zshrc
```

### "Background Items Added" notification on macOS

When `install.sh` loads `com.user.batterywatchdog.plist`, macOS Ventura and newer show a standard _Background Items Added_ notice. You can verify or toggle it anytime in **System Settings → General → Login Items**.

### Notification banners don't appear

Alert dialogs (`display alert`) appear automatically without extra permissions. If top-right notification banners (`display notification`) are suppressed, check **System Settings → Notifications → Script Editor**.

### Log & Runtime State Locations

- Main Activity Log: `~/Library/Logs/BatteryWatchdog/watchdog.log`
- Standard Output / Error: `~/Library/Logs/BatteryWatchdog/stdout.log` & `stderr.log`
- Runtime / Pause / Ignore State: `~/.config/battery-watchdog/runtime_state.json`, `pause_state.json`, `ignored_state.json`

---

## 📄 License

Licensed under the [MIT License](./LICENSE).
