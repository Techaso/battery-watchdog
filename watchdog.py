#!/usr/bin/env python3
"""
BatteryWatchdog Daemon
Monitors macOS process CPU and GPU utilization.
Triggers native macOS alerts with rich process diagnostics when CPU or GPU >= threshold
sustained for >= duration.
"""

from __future__ import annotations

import os
import sys
import time
import json
import signal
import logging
import subprocess
import re
from pathlib import Path
from datetime import datetime

# --- Paths & Constants ---
CONFIG_DIR = Path.home() / ".config" / "battery-watchdog"
CONFIG_FILE = CONFIG_DIR / "config.json"
PAUSE_FILE = CONFIG_DIR / "pause_state.json"
STATE_FILE = CONFIG_DIR / "runtime_state.json"
IGNORED_FILE = CONFIG_DIR / "ignored_state.json"
LOG_DIR = Path.home() / "Library" / "Logs" / "BatteryWatchdog"
LOG_FILE = LOG_DIR / "watchdog.log"

DEFAULT_CONFIG = {
    "cpu_threshold_percent": 30.0,
    "gpu_threshold_percent": 30.0,
    "sustained_duration_seconds": 180,
    "sample_interval_seconds": 20,
    "ignore_duration_seconds": 3600,
    "only_on_battery": False,
    "play_sound": True,
    "sound_file": "/System/Library/Sounds/Ping.aiff",
    "whitelisted_names": [
        "kernel_task",
        "launchd",
        "WindowServer",
        "loginwindow",
        "diskarbitrationd",
        "powerd",
        "logd",
        "watchdog.py",
        "battery-watchdog",
        "mediaanalysisd"
    ]
}

# Ensure directories exist
CONFIG_DIR.mkdir(parents=True, exist_ok=True)
LOG_DIR.mkdir(parents=True, exist_ok=True)

# Configure logging
logging.basicConfig(
    filename=str(LOG_FILE),
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S"
)
logger = logging.getLogger("BatteryWatchdog")

# Also echo to stdout for debugging/LaunchAgent logs
console_handler = logging.StreamHandler(sys.stdout)
console_handler.setLevel(logging.INFO)
console_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s"))
logger.addHandler(console_handler)


def load_config() -> dict:
    if CONFIG_FILE.exists():
        try:
            with open(CONFIG_FILE, "r") as f:
                data = json.load(f)
                merged = DEFAULT_CONFIG.copy()
                merged.update(data)
                return merged
        except Exception as e:
            logger.warning(f"Error reading config: {e}. Using defaults.")
    return DEFAULT_CONFIG.copy()


def load_ignored_state() -> tuple[dict[int, float], dict[str, float]]:
    """Loads active temporary ignores from disk: (ignored_pids {pid: exp}, ignored_names {name: exp})."""
    now = time.time()
    ignored_pids: dict[int, float] = {}
    ignored_names: dict[str, float] = {}
    if IGNORED_FILE.exists():
        try:
            with open(IGNORED_FILE, "r") as f:
                data = json.load(f)
            for p_str, exp in data.get("pids", {}).items():
                if exp > now:
                    try:
                        ignored_pids[int(p_str)] = float(exp)
                    except ValueError:
                        pass
            for name, exp in data.get("names", {}).items():
                if exp > now:
                    ignored_names[name.lower()] = float(exp)
        except Exception as e:
            logger.debug(f"Error reading ignored state: {e}")
    return ignored_pids, ignored_names


def save_ignored_state(ignored_pids: dict[int, float], ignored_names: dict[str, float]):
    """Saves active non-expired temporary ignores to disk."""
    now = time.time()
    clean_pids = {str(p): exp for p, exp in ignored_pids.items() if exp > now}
    clean_names = {name: exp for name, exp in ignored_names.items() if exp > now}
    try:
        with open(IGNORED_FILE, "w") as f:
            json.dump({"pids": clean_pids, "names": clean_names}, f, indent=2)
    except Exception as e:
        logger.debug(f"Error saving ignored state: {e}")


def is_whitelisted(comm: str, base_comm: str, app_name: str, whitelist: list[str] | set[str]) -> bool:
    """Case-insensitive, robust check whether a process is whitelisted."""
    if not whitelist:
        return False
    lower_whitelist = {w.strip().lower() for w in whitelist if w and w.strip()}

    base_lower = base_comm.lower()
    app_lower = app_name.lower() if app_name else ""

    if base_lower in lower_whitelist or (app_lower and app_lower in lower_whitelist):
        return True

    # Strip .app suffixes if present
    clean_base = base_lower[:-4] if base_lower.endswith(".app") else base_lower
    if clean_base in lower_whitelist:
        return True
    if app_lower:
        clean_app = app_lower[:-4] if app_lower.endswith(".app") else app_lower
        if clean_app in lower_whitelist:
            return True

    # Check whitelist items without .app against base / app_name
    for w in lower_whitelist:
        w_clean = w[:-4] if w.endswith(".app") else w
        if w_clean == base_lower or (app_lower and w_clean == app_lower):
            return True
        # Check path component match
        if f"/{w}/" in comm.lower() or comm.lower().endswith(f"/{w}"):
            return True

    return False


def add_to_whitelist(name: str) -> bool:
    """Adds a process/app name to whitelisted_names in config.json."""
    if not name or not name.strip():
        return False
    clean_name = name.strip()
    try:
        config = load_config()
        wl = config.get("whitelisted_names", [])
        if any(w.lower() == clean_name.lower() for w in wl):
            return True
        wl.append(clean_name)
        config["whitelisted_names"] = wl
        with open(CONFIG_FILE, "w") as f:
            json.dump(config, f, indent=2)
        logger.info(f"Added '{clean_name}' to whitelisted_names in {CONFIG_FILE}")
        return True
    except Exception as e:
        logger.error(f"Failed to add '{clean_name}' to whitelist: {e}")
        return False


def is_paused() -> tuple[bool, str]:
    if not PAUSE_FILE.exists():
        return False, ""
    try:
        with open(PAUSE_FILE, "r") as f:
            data = json.load(f)
        paused_until = data.get("paused_until", 0)
        if paused_until == -1:
            return True, "Paused indefinitely until manual resume"
        if paused_until > time.time():
            rem_min = int((paused_until - time.time()) / 60)
            return True, f"Paused for {rem_min} more minute(s)"
        else:
            # Expired
            PAUSE_FILE.unlink(missing_ok=True)
            return False, ""
    except Exception:
        return False, ""


def get_power_status() -> dict:
    """Returns power information: source (Battery/AC), percentage, charging state."""
    status = {"source": "AC Power", "percent": None, "state": "Connected", "display": "AC Power"}
    try:
        res = subprocess.run(["pmset", "-g", "batt"], capture_output=True, text=True)
        lines = res.stdout.strip().splitlines()
        if not lines:
            return status

        is_battery = "Battery Power" in lines[0]
        status["source"] = "Battery" if is_battery else "AC Power"

        for line in lines[1:]:
            if "%" in line:
                pct_match = re.search(r"(\d+)%", line)
                if pct_match:
                    status["percent"] = int(pct_match.group(1))
                if "discharging" in line:
                    status["state"] = "discharging"
                elif "charging" in line:
                    status["state"] = "charging"
                elif "charged" in line:
                    status["state"] = "charged"
                break

        if is_battery and status["percent"] is not None:
            status["display"] = f"Battery ({status['percent']}% - {status['state']})"
        elif not is_battery and status["percent"] is not None:
            status["display"] = f"AC Power ({status['percent']}% - {status['state']})"
        else:
            status["display"] = status["source"]
    except Exception as e:
        logger.debug(f"Error checking power status: {e}")
    return status


def format_etime(etime_str: str) -> str:
    """Formats ps etime ([[dd-]hh:]mm:ss) into a human-friendly string (e.g. 1d 8h 39m or 39m 15s)."""
    etime_str = etime_str.strip()
    days = 0
    if "-" in etime_str:
        day_part, time_part = etime_str.split("-", 1)
        try:
            days = int(day_part)
        except ValueError:
            pass
    else:
        time_part = etime_str

    parts = time_part.split(":")
    try:
        if len(parts) == 3:
            h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
        elif len(parts) == 2:
            h, m, s = 0, int(parts[0]), int(parts[1])
        elif len(parts) == 1:
            h, m, s = 0, 0, int(parts[0])
        else:
            return etime_str
    except ValueError:
        return etime_str

    out = []
    if days > 0:
        out.append(f"{days}d")
    if h > 0:
        out.append(f"{h}h")
    if m > 0 or (days == 0 and h == 0):
        out.append(f"{m}m")
    if days == 0 and h == 0 and s > 0:
        out.append(f"{s}s")
    return " ".join(out) if out else etime_str


def format_duration(seconds: int, min_interval: int = 0) -> str:
    """Formats high-usage duration in seconds to a human-readable string (e.g. < 20s, 40s or 2m 15s)."""
    seconds = max(0, int(seconds))
    if min_interval > 0 and seconds < min_interval:
        return f"< {min_interval}s"
    if seconds == 0:
        return "< 20s"
    if seconds < 60:
        return f"{seconds}s"
    m = seconds // 60
    s = seconds % 60
    if s == 0:
        return f"{m}m"
    return f"{m}m {s}s"


def to_unicode_bold(text: str) -> str:
    """Converts ASCII alphanumeric characters to Unicode Mathematical Sans-Serif Bold."""
    res = []
    for ch in text:
        if 'A' <= ch <= 'Z':
            res.append(chr(0x1D5D4 + ord(ch) - ord('A')))
        elif 'a' <= ch <= 'z':
            res.append(chr(0x1D5EE + ord(ch) - ord('a')))
        elif '0' <= ch <= '9':
            res.append(chr(0x1D7EC + ord(ch) - ord('0')))
        else:
            res.append(ch)
    return ''.join(res)


def sample_cpu_processes() -> dict:
    """Returns {pid: {'cpu': float, 'comm': str, 'raw_etime': str, 'runtime_str': str}} for all running processes."""
    results = {}
    try:
        res = subprocess.run(["ps", "-A", "-o", "pid=,%cpu=,etime=,comm="], capture_output=True, text=True)
        for line in res.stdout.strip().splitlines():
            parts = line.split(None, 3)
            if len(parts) == 4:
                try:
                    pid = int(parts[0])
                    cpu = float(parts[1])
                    raw_etime = parts[2].strip()
                    comm = parts[3].strip()
                    results[pid] = {
                        "cpu": cpu,
                        "comm": comm,
                        "raw_etime": raw_etime,
                        "runtime_str": format_etime(raw_etime)
                    }
                except ValueError:
                    continue
    except Exception as e:
        logger.error(f"Error sampling CPU processes: {e}")
    return results


def sample_gpu_metrics() -> tuple[int, dict]:
    """
    Returns (overall_gpu_percent, {pid: accumulated_gpu_ns}).
    """
    overall_gpu = 0
    client_gpu_ns = {}
    try:
        # Overall GPU Device Utilization
        accel_res = subprocess.run(
            ["ioreg", "-r", "-d", "1", "-c", "IOAccelerator", "-l"],
            capture_output=True, text=True
        )
        match = re.search(r"\"Device Utilization %\"\s*=\s*(\d+)", accel_res.stdout)
        if match:
            overall_gpu = int(match.group(1))

        # Per-PID GPU accumulated time
        user_res = subprocess.run(
            ["ioreg", "-r", "-c", "AGXDeviceUserClient", "-l"],
            capture_output=True, text=True
        )
        blocks = user_res.stdout.split("+-o AGXDeviceUserClient")
        for b in blocks:
            creator_match = re.search(r"\"IOUserClientCreator\"\s*=\s*\"pid (\d+)", b)
            if not creator_match:
                continue
            pid = int(creator_match.group(1))
            gpu_times = [int(x) for x in re.findall(r"\"accumulatedGPUTime\"=(\d+)", b)]
            if gpu_times:
                client_gpu_ns[pid] = client_gpu_ns.get(pid, 0) + sum(gpu_times)
    except Exception as e:
        logger.debug(f"Error sampling GPU metrics: {e}")

    return overall_gpu, client_gpu_ns


def get_process_details(pid: int) -> dict:
    """Gathers full process metadata for the alert popup."""
    details = {
        "pid": pid,
        "ppid": None,
        "parent_name": "Unknown",
        "user": "Unknown",
        "cpu_percent": 0.0,
        "mem_percent": 0.0,
        "rss_ram_str": "Unknown",
        "elapsed": "Unknown",
        "comm": "Unknown",
        "app_name": "Unknown",
        "command_path": "Unknown"
    }
    try:
        cmd = ["ps", "-p", str(pid), "-o", "pid=,ppid=,user=,%cpu=,%mem=,rss=,etime=,comm=,args="]
        res = subprocess.run(cmd, capture_output=True, text=True)
        parts = res.stdout.strip().split(None, 8)
        if len(parts) >= 8:
            pid_val, ppid_val, user, cpu, mem, rss_kb, etime, comm = parts[:8]
            args = parts[8] if len(parts) > 8 else comm

            ppid = int(ppid_val)
            parent_name = "Unknown"
            if ppid > 0:
                p_res = subprocess.run(["ps", "-p", str(ppid), "-o", "comm="], capture_output=True, text=True)
                if p_res.returncode == 0 and p_res.stdout.strip():
                    parent_name = os.path.basename(p_res.stdout.strip())

            # Convert RSS KB to human-readable
            rss_val = int(rss_kb)
            if rss_val >= 1024 * 1024:
                rss_str = f"{rss_val / (1024 * 1024):.2f} GB"
            else:
                rss_str = f"{rss_val / 1024:.1f} MB"

            clean_app_name = os.path.basename(comm)
            # Check if inside an .app bundle
            if ".app" in comm:
                match = re.search(r"/([^/]+\.app)", comm)
                if match:
                    clean_app_name = match.group(1).replace(".app", "")

            details.update({
                "pid": pid,
                "ppid": ppid,
                "parent_name": parent_name,
                "user": user,
                "cpu_percent": float(cpu),
                "mem_percent": float(mem),
                "rss_ram_str": rss_str,
                "elapsed": format_etime(etime),
                "comm": comm,
                "app_name": clean_app_name,
                "command_path": args.strip()
            })
    except Exception as e:
        logger.error(f"Error getting details for PID {pid}: {e}")
    return details


def play_chime(sound_file: str):
    """Plays subtle alert chime asynchronously."""
    try:
        if os.path.exists(sound_file):
            subprocess.Popen(["afplay", sound_file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            subprocess.Popen(["afplay", "/System/Library/Sounds/Ping.aiff"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:
        logger.debug(f"Failed to play chime: {e}")


def escape_applescript_str(text: str) -> str:
    """Escapes backslashes and double quotes for AppleScript string literals."""
    return text.replace("\\", "\\\\").replace('"', '\\"')


def send_notification(title: str, message: str, sound_name: str = "Glass"):
    """Displays a non-blocking macOS notification banner."""
    safe_title = escape_applescript_str(title)
    safe_msg = escape_applescript_str(message)
    safe_sound = escape_applescript_str(sound_name)
    script = f'display notification "{safe_msg}" with title "{safe_title}" sound name "{safe_sound}"'
    subprocess.Popen(["osascript", "-e", script], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def show_alert_dialog(proc: dict, duration_seconds: int, gpu_percent: float, power_display: str) -> str:
    """
    Displays rich macOS native alert dialog with formatted bullets.
    Returns: 'quit', 'whitelist', 'ignore', or 'timeout'.
    """
    app_name = proc.get("app_name", "Unknown Process")
    pid = proc.get("pid", 0)
    title = f"⚠️ High Resource Alert: {app_name}"

    dur_min = duration_seconds // 60
    dur_sec = duration_seconds % 60
    dur_str = f"{dur_min}m {dur_sec}s" if dur_min > 0 else f"{dur_sec}s"

    cpu_val = proc.get("cpu_percent", 0.0)
    gpu_val = gpu_percent

    # Format resource string
    if gpu_val > 0.5:
        resource_str = f"CPU {cpu_val:.1f}% · GPU {gpu_val:.1f}% (> {dur_str})"
    else:
        resource_str = f"CPU {cpu_val:.1f}% (> {dur_str})"

    # Truncate command path if overly long
    raw_path = proc.get("command_path") or proc.get("comm") or "Unknown"
    if len(raw_path) > 90:
        cmd_path = raw_path[:42] + " ... " + raw_path[-40:]
    else:
        cmd_path = raw_path

    lines = [
        "High system resource usage detected:\n",
        f"{to_unicode_bold('Process:')} {app_name}",
        f"{to_unicode_bold('PID:')} {pid}",
        f"{to_unicode_bold('User:')} {proc.get('user', 'Unknown')}",
        f"{to_unicode_bold('Parent:')} {proc.get('parent_name', 'Unknown')} (PID {proc.get('ppid', 'N/A')})\n",
        f"{to_unicode_bold('Resources:')} {resource_str}",
        f"{to_unicode_bold('Memory:')} {proc.get('rss_ram_str', 'N/A')} ({proc.get('mem_percent', 0.0)}% RAM)",
        f"{to_unicode_bold('Runtime:')} {proc.get('elapsed', 'N/A')}",
        f"{to_unicode_bold('Power:')} {power_display}",
        f"{to_unicode_bold('Path:')} {cmd_path}\n",
        "Choose an action to protect battery:"
    ]
    message = "\\n".join(lines)

    escaped_title = title.replace('\\', '\\\\').replace('"', '\\"')
    escaped_msg = message.replace('"', '\\"')

    # Also post a native notification banner so it is immediately visible across all Spaces and fullscreen apps
    notif_text = f"{app_name} (PID {pid}) high usage > {dur_str} (CPU: {cpu_val:.1f}%)"
    send_notification("⚠️ High Resource Alert", notif_text, sound_name="Sosumi")

    # Use current application (standard additions) so no TCC/System Events authorization (-1743) is needed
    # Protected with try/on error -128 so cancel button clicks (or Escape) never throw unhandled error code 1
    script = f'''
try
    tell current application
        activate
        display alert "{escaped_title}" message "{escaped_msg}" as critical buttons {{"Ignore 1h", "Whitelist", "Quit / Kill"}} default button "Quit / Kill" cancel button "Ignore 1h" giving up after 60
    end tell
on error number -128
    return "button returned:Ignore 1h"
end try
'''
    try:
        res = subprocess.run(["osascript", "-e", script], capture_output=True, text=True)
        if res.returncode != 0:
            if "-128" in res.stderr or "User cancelled" in res.stderr:
                return "ignore"
            logger.error(f"Error displaying alert dialog (code {res.returncode}): {res.stderr.strip()}")
            return "error"
        out = res.stdout.strip()
        if "button returned:Quit / Kill" in out or "button returned:Force Quit" in out or "button returned:Quit Gracefully" in out:
            return "quit"
        elif "button returned:Whitelist" in out:
            return "whitelist"
        elif "button returned:Ignore 1h" in out or "button returned:Ignore for 1 Hour" in out:
            return "ignore"
        elif "gave up:true" in out:
            return "timeout"
        else:
            return "ignore"
    except Exception as e:
        logger.error(f"Error displaying alert: {e}")
        return "error"


def smart_terminate_process(pid: int, app_name: str, freed_ram: str, sustained_seconds: int = 0, runtime_str: str = "") -> bool:
    """Intelligently terminates process: attempts SIGTERM, gives 2s for clean exit, then escalates to SIGKILL."""
    dur_tag = f" [{to_unicode_bold(f'High Usage: {format_duration(sustained_seconds)}')}]" if sustained_seconds > 0 else ""
    rt_tag = f" [Total Uptime: {runtime_str}]" if runtime_str else ""
    logger.info(f"Terminating PID {pid} ({app_name}){dur_tag}{rt_tag} (SIGTERM with SIGKILL fallback)...")

    # Collect child PIDs before signalling parent
    child_pids = []
    try:
        c_res = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True)
        child_pids = [int(p) for p in c_res.stdout.strip().splitlines() if p.isdigit()]
    except Exception:
        pass

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        logger.info(f"PID {pid} already exited.")
        return True
    except Exception as e:
        logger.debug(f"SIGTERM error for PID {pid}: {e}")

    # Wait up to 2 seconds for clean exit
    still_alive = True
    for _ in range(4):
        time.sleep(0.5)
        try:
            os.kill(pid, 0)
        except OSError:
            still_alive = False
            break

    # If still alive, escalate to SIGKILL
    if still_alive:
        try:
            os.kill(pid, signal.SIGKILL)
            logger.info(f"PID {pid} escalated to SIGKILL.")
        except OSError:
            pass

    # Ensure child processes are also terminated
    for cpid in child_pids:
        try:
            os.kill(cpid, signal.SIGKILL)
        except OSError:
            pass

    notif_msg = f"⚡ Closed {app_name} (PID {pid}, freed {freed_ram})" if freed_ram else f"⚡ Closed {app_name} (PID {pid})"
    send_notification("🔋 Battery Watchdog", notif_msg, sound_name="Sosumi")
    logger.info(f"Successfully closed {app_name} (PID {pid}){dur_tag}.")
    return True


def force_kill_process_tree(pid: int, app_name: str = "", freed_ram: str = "", sustained_seconds: int = 0, runtime_str: str = "") -> bool:
    """Immediately force terminates process and any child subprocesses (SIGKILL)."""
    if not app_name:
        details = get_process_details(pid)
        app_name = details.get("app_name", f"PID {pid}")
        freed_ram = details.get("rss_ram_str", "")
        if not runtime_str:
            runtime_str = details.get("elapsed", "")

    dur_tag = f" [{to_unicode_bold(f'High Usage: {format_duration(sustained_seconds)}')}]" if sustained_seconds > 0 else ""
    rt_tag = f" [Total Uptime: {runtime_str}]" if runtime_str else ""
    logger.info(f"Force quitting PID {pid} ({app_name}){dur_tag}{rt_tag} and child processes...")
    try:
        # Find child PIDs before killing parent
        c_res = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True)
        child_pids = [int(p) for p in c_res.stdout.strip().splitlines() if p.isdigit()]
    except Exception:
        child_pids = []

    # Send SIGKILL to target
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    except Exception as e:
        logger.error(f"Error force killing PID {pid}: {e}")

    # Send SIGKILL to child processes
    for cpid in child_pids:
        try:
            os.kill(cpid, signal.SIGKILL)
        except OSError:
            pass

    notif_msg = f"⚡ Force Quit {app_name} (PID {pid}, freed {freed_ram})" if freed_ram else f"⚡ Force Quit {app_name} (PID {pid})"
    send_notification("🔋 Battery Watchdog", notif_msg, sound_name="Sosumi")
    logger.info(f"Force killed PID {pid} and {len(child_pids)} child process(es){dur_tag}.")
    return True


def run_watchdog():
    logger.info("BatteryWatchdog daemon starting up...")
    tracking = {}       # pid -> {'first_seen': timestamp, 'last_seen': timestamp, 'max_cpu': float, 'max_gpu': float}
    ignored_pids, ignored_names = load_ignored_state()
    prev_gpu_clients = {}
    prev_gpu_time = time.time()
    my_pid = os.getpid()

    # Initial GPU sample
    _, prev_gpu_clients = sample_gpu_metrics()

    while True:
        try:
            config = load_config()
            interval = config.get("sample_interval_seconds", 20)

            # Check if paused
            paused, pause_reason = is_paused()
            if paused:
                logger.debug(f"Watchdog is {pause_reason}. Sleeping {interval}s...")
                # Write state for CLI status
                with open(STATE_FILE, "w") as f:
                    json.dump({
                        "daemon_pid": my_pid,
                        "status": "PAUSED",
                        "pause_reason": pause_reason,
                        "timestamp": time.time(),
                        "tracked_count": 0
                    }, f)
                time.sleep(interval)
                continue

            # Check power filter
            power_info = get_power_status()
            if config.get("only_on_battery", False) and power_info["source"] != "Battery":
                time.sleep(interval)
                continue

            now = time.time()
            # Clean up expired ignores (both PID-based and name-based)
            ignored_pids = {p: exp for p, exp in ignored_pids.items() if exp > now}
            ignored_names = {n: exp for n, exp in ignored_names.items() if exp > now}

            # Sample CPU & GPU
            cpu_procs = sample_cpu_processes()
            dt_gpu = max(0.1, now - prev_gpu_time)
            overall_gpu, current_gpu_clients = sample_gpu_metrics()

            # Calculate per-PID GPU percentage
            pid_gpu_percent = {}
            for pid, cur_ns in current_gpu_clients.items():
                prev_ns = prev_gpu_clients.get(pid, cur_ns)
                delta_ns = max(0, cur_ns - prev_ns)
                # Percent = (delta_ns / (dt_sec * 1e9)) * 100
                pct = (delta_ns / (dt_gpu * 1e9)) * 100.0
                pid_gpu_percent[pid] = pct

            prev_gpu_clients = current_gpu_clients
            prev_gpu_time = now

            cpu_thresh = config.get("cpu_threshold_percent", 30.0)
            gpu_thresh = config.get("gpu_threshold_percent", 30.0)
            sustained_sec = config.get("sustained_duration_seconds", 180)
            whitelist = config.get("whitelisted_names", [])

            # Combine all active PIDs
            all_candidate_pids = set(cpu_procs.keys()).union(pid_gpu_percent.keys())
            current_cycle_violators = set()

            for pid in all_candidate_pids:
                if pid <= 1 or pid == my_pid:
                    continue

                proc_info = cpu_procs.get(pid, {})
                cpu_val = proc_info.get("cpu", 0.0)
                gpu_val = pid_gpu_percent.get(pid, 0.0)
                comm = proc_info.get("comm", "")
                runtime_str = proc_info.get("runtime_str", "")
                app_name = ""
                if not comm and pid in pid_gpu_percent:
                    p_det = get_process_details(pid)
                    comm = p_det.get("comm", "")
                    runtime_str = p_det.get("elapsed", "")
                    app_name = p_det.get("app_name", "")
                else:
                    base_candidate = os.path.basename(comm)
                    if ".app" in comm:
                        m_app = re.search(r"/([^/]+\.app)", comm)
                        if m_app:
                            app_name = m_app.group(1).replace(".app", "")
                    if not app_name:
                        app_name = base_candidate

                base_comm = os.path.basename(comm)

                # Check whitelist (robust case-insensitive check against comm, base_comm, and app_name)
                if is_whitelisted(comm, base_comm, app_name, whitelist):
                    continue

                # Check temporary ignores (both PID-specific and process/app name)
                if pid in ignored_pids:
                    continue
                if base_comm.lower() in ignored_names or (app_name and app_name.lower() in ignored_names):
                    continue

                # Check violation condition (CPU >= thresh OR GPU >= thresh)
                if cpu_val >= cpu_thresh or gpu_val >= gpu_thresh:
                    current_cycle_violators.add(pid)
                    rt_tag = f" [Total Uptime: {runtime_str}]" if runtime_str else ""
                    if pid not in tracking:
                        tracking[pid] = {
                            "first_seen": now,
                            "last_seen": now,
                            "comm": comm,
                            "base_comm": base_comm,
                            "app_name": app_name,
                            "max_cpu": cpu_val,
                            "max_gpu": gpu_val,
                            "runtime_str": runtime_str,
                            "last_logged_dur": 0
                        }
                        bold_dur = to_unicode_bold("High Usage: < 20s")
                        logger.info(f"High usage detected: PID {pid} ({base_comm}) [{bold_dur}]{rt_tag} - CPU: {cpu_val:.1f}%, GPU: {gpu_val:.1f}%")
                    else:
                        tracking[pid]["last_seen"] = now
                        tracking[pid]["max_cpu"] = max(tracking[pid]["max_cpu"], cpu_val)
                        tracking[pid]["max_gpu"] = max(tracking[pid]["max_gpu"], gpu_val)
                        if runtime_str:
                            tracking[pid]["runtime_str"] = runtime_str

                        # Periodic ongoing log for sustained high usage (every 60 seconds)
                        dur = int(now - tracking[pid]["first_seen"])
                        if dur - tracking[pid].get("last_logged_dur", 0) >= 60 and dur < sustained_sec:
                            tracking[pid]["last_logged_dur"] = dur
                            dur_fmt = format_duration(dur)
                            bold_dur = to_unicode_bold(f"High Usage: {dur_fmt}")
                            logger.info(
                                f"High usage ongoing: PID {pid} ({base_comm}) - [{bold_dur}] "
                                f"(CPU: {cpu_val:.1f}%, GPU: {gpu_val:.1f}% , Peak CPU: {tracking[pid]['max_cpu']:.1f}%){rt_tag}"
                            )

                    # Check sustained duration
                    elapsed = now - tracking[pid]["first_seen"]
                    if elapsed >= sustained_sec:
                        dur_fmt = format_duration(int(elapsed))
                        bold_dur = to_unicode_bold(f"High Usage: {dur_fmt}")
                        logger.warning(
                            f"Sustained violation reached: PID {pid} ({base_comm}) - [{bold_dur}] "
                            f"(Peak CPU: {tracking[pid]['max_cpu']:.1f}%, GPU: {tracking[pid]['max_gpu']:.1f}%){rt_tag}! Prompting user action."
                        )

                        # Collect full diagnostic details
                        details = get_process_details(pid)
                        if not details.get("comm") or details.get("comm") == "Unknown":
                            details["comm"] = comm
                            details["app_name"] = app_name or base_comm
                        details["cpu_percent"] = cpu_val

                        # Play chime
                        if config.get("play_sound", True):
                            play_chime(config.get("sound_file", "/System/Library/Sounds/Ping.aiff"))

                        # Display popup
                        action = show_alert_dialog(
                            proc=details,
                            duration_seconds=int(elapsed),
                            gpu_percent=gpu_val,
                            power_display=power_info["display"]
                        )

                        if action == "quit":
                            smart_terminate_process(
                                pid, details["app_name"], details["rss_ram_str"],
                                sustained_seconds=int(elapsed), runtime_str=details.get("elapsed", "")
                            )
                            tracking.pop(pid, None)
                        elif action == "whitelist":
                            target_name = details.get("app_name") or base_comm
                            logger.info(f"User chose to whitelist {target_name} (PID {pid}, {base_comm}).")
                            add_to_whitelist(target_name)
                            if base_comm and base_comm.lower() != target_name.lower():
                                add_to_whitelist(base_comm)
                            tracking.pop(pid, None)
                            notif_msg = f'Process "{target_name}" added to whitelist. It will not trigger alerts.'
                            send_notification("⚪ Battery Watchdog Whitelist", notif_msg, sound_name="Glass")
                        elif action == "ignore":
                            exp = now + config.get("ignore_duration_seconds", 3600)
                            logger.info(f"User chose to ignore PID {pid} ({base_comm}) for 1 hour ([{bold_dur}]).")
                            ignored_pids[pid] = exp
                            ignored_names[base_comm.lower()] = exp
                            if details.get("app_name"):
                                ignored_names[details["app_name"].lower()] = exp
                            save_ignored_state(ignored_pids, ignored_names)
                            tracking.pop(pid, None)
                        elif action == "timeout":
                            exp = now + 900
                            logger.info(f"Alert timed out for PID {pid} ({base_comm}). Silencing for 15 minutes ([{bold_dur}]).")
                            ignored_pids[pid] = exp
                            ignored_names[base_comm.lower()] = exp
                            save_ignored_state(ignored_pids, ignored_names)
                            tracking.pop(pid, None)
                        else:
                            # Error displaying dialog
                            logger.warning(f"Alert dialog failed for PID {pid} ({base_comm}). Silencing for 5 minutes ([{bold_dur}]).")
                            ignored_pids[pid] = now + 300
                            tracking.pop(pid, None)

            # Prune processes that dropped below threshold or died
            stale_pids = [p for p in list(tracking.keys()) if p not in current_cycle_violators and (now - tracking[p]["last_seen"] > interval * 2)]
            for p in stale_pids:
                info = tracking.pop(p, None)
                if not info:
                    continue
                high_usage_duration = int(info["last_seen"] - info["first_seen"])
                base_comm = info.get("base_comm") or os.path.basename(info.get("comm", f"PID {p}"))
                max_c = info.get("max_cpu", 0.0)
                max_g = info.get("max_gpu", 0.0)
                dur_fmt = format_duration(high_usage_duration, min_interval=interval)
                bold_dur = to_unicode_bold(f"High Usage: {dur_fmt}")

                # Check if process is still alive
                is_alive = False
                try:
                    os.kill(p, 0)
                    is_alive = True
                except OSError:
                    is_alive = False

                if is_alive:
                    curr_rt = cpu_procs.get(p, {}).get("runtime_str", info.get("runtime_str", ""))
                    rt_part = f" [Total Uptime: {curr_rt}]" if curr_rt else ""
                    logger.info(
                        f"High usage ended: PID {p} ({base_comm}) - [{bold_dur}] "
                        f"(Peak CPU: {max_c:.1f}%, GPU: {max_g:.1f}%){rt_part}. Returned to normal usage."
                    )
                else:
                    logger.info(
                        f"High usage ended: PID {p} ({base_comm}) - [{bold_dur}] "
                        f"(Peak CPU: {max_c:.1f}%, GPU: {max_g:.1f}%). Process exited."
                    )

            # Write runtime state for status tool
            try:
                state_data = {
                    "daemon_pid": my_pid,
                    "status": "RUNNING",
                    "power": power_info["display"],
                    "timestamp": now,
                    "tracked_processes": [
                        {
                            "pid": p,
                            "comm": tracking[p]["comm"],
                            "sustained_seconds": int(now - tracking[p]["first_seen"]),
                            "max_cpu": tracking[p]["max_cpu"],
                            "max_gpu": tracking[p]["max_gpu"],
                            "runtime": tracking[p].get("runtime_str", "N/A")
                        }
                        for p in tracking
                    ],
                    "ignored_count": len(ignored_pids) + len(ignored_names),
                    "whitelisted_count": len(whitelist)
                }
                with open(STATE_FILE, "w") as f:
                    json.dump(state_data, f)
            except Exception:
                pass

        except Exception as e:
            logger.error(f"Unexpected error in monitor loop: {e}", exc_info=True)

        time.sleep(interval)


def run_test():
    """Triggers an immediate 5-second test with sound and rich popup."""
    print("🔋 Battery Watchdog: Starting test simulation...")
    # Spawn a safe 10-second CPU worker
    test_code = "import time; t=time.time()+10; [x*x for x in range(100000000) if time.time()<t]"
    proc = subprocess.Popen([sys.executable, "-c", test_code])
    test_pid = proc.pid
    print(f"Spawned test process (PID {test_pid}). Sampling details...")
    time.sleep(1.0)

    details = get_process_details(test_pid)
    details["app_name"] = "Python (Simulation Test)"
    details["cpu_percent"] = 96.5

    power_info = get_power_status()
    config = load_config()

    print("Playing alert chime...")
    if config.get("play_sound", True):
        play_chime(config.get("sound_file", "/System/Library/Sounds/Ping.aiff"))

    print("Displaying native alert dialog...")
    action = show_alert_dialog(
        proc=details,
        duration_seconds=180,
        gpu_percent=32.4,
        power_display=power_info["display"]
    )
    print(f"User Action: {action}")

    if action == "quit":
        smart_terminate_process(test_pid, details["app_name"], details["rss_ram_str"])
        print("⚡ Test process closed successfully!")
    elif action == "whitelist":
        print("⚪ Whitelist selected in test simulation!")
        proc.kill()
    elif action == "ignore":
        print("✅ Ignored for 1 hour selected. Terminating test process cleanly...")
        proc.kill()
    else:
        print("Alert timed out or was dismissed. Terminating test process cleanly...")
        proc.kill()


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--test":
        run_test()
    elif len(sys.argv) > 2 and sys.argv[1] == "--force-quit":
        try:
            target = int(sys.argv[2])
            force_kill_process_tree(target)
        except ValueError:
            print(f"Invalid PID: {sys.argv[2]}")
    else:
        run_watchdog()
