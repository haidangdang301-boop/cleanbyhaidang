"""Collect installed applications, portable shortcuts, CLI tools, and running processes."""

from __future__ import annotations

from dataclasses import dataclass, field
import ctypes
import os
import re
import subprocess
from typing import Dict, List, Set
import winreg


def get_fixed_drives() -> List[str]:
    """Return sorted list of local fixed drive roots on Windows (e.g., ['C:\\\\', 'D:\\\\'])."""
    drives: List[str] = []
    try:
        bitmask = ctypes.windll.kernel32.GetLogicalDrives()
        for idx in range(26):
            if bitmask & (1 << idx):
                root = f"{chr(65 + idx)}:\\"
                # 3 == DRIVE_FIXED
                if ctypes.windll.kernel32.GetDriveTypeW(root) == 3:
                    drives.append(root)
    except Exception:
        pass
    if not drives:
        sys_drive = os.environ.get("SystemDrive", "C:").rstrip("\\/") + "\\"
        drives.append(sys_drive)
    return drives


APP_ALIAS_MAP: Dict[str, Set[str]] = {
    "coccoc": {"coc coc", "cốc cốc"},
    "bluestacks": {"hd-player", "bluestacks_nxt", "bst_boost_interprocess"},
    "zalo": {"zalodata", "zalocallcrashdumps"},
    "apple": {"apple computer", "apple inc", "itunes", "bonjour", "sideloadly"},
    "sideloadly": {"sideloadly", "apple"},
    "cockpit tools": {"cockpit-tools", "com.jlcodes.cockpit-tools", ".cockpit_tools"},
    "freellmapi": {"freellmapi-desktop"},
    "deepseek harness": {"@deepseek-ai", "@deepseek-aidsh-desktop-updater"},
    "antigravity": {"agy", "antigravity-updater", ".gemini"},
    "yub-x": {"yubx", "com.yub-x.ui", "yubx-ui"},
    "iobit": {"driver booster", "driver booster 14"},
    "visual studio": {"vs_setup", "visualstudio", "microsoft visual studio"},
    "python": {"python313", "launcher", "pip"},
    "node.js": {"nodejs", "npm", "npm-cache"},
    "adobe": {"acrobat", "com.adobe.dunamis", "com.adobe.crashreporter"},
    "cloudflare": {"com.cloudflare", "cloudflare one client"},
}


def normalize_token(text: str) -> str:
    """Normalize an app/folder name for fuzzy matching."""
    cleaned = re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()
    return cleaned


@dataclass
class SystemInventory:
    """Snapshot of installed apps, shortcuts, CLI tools, and running processes."""

    display_names: Set[str] = field(default_factory=set)
    normalized_tokens: Set[str] = field(default_factory=set)
    install_locations: Set[str] = field(default_factory=set)
    appx_names: Set[str] = field(default_factory=set)
    running_processes: Set[str] = field(default_factory=set)
    services: Set[str] = field(default_factory=set)

    def add_name(self, name: str) -> None:
        if not name:
            return
        low = name.strip().lower()
        if not low:
            return
        self.display_names.add(low)
        norm = normalize_token(low)
        if norm:
            self.normalized_tokens.add(norm)
            for part in norm.split():
                if len(part) >= 3:
                    self.normalized_tokens.add(part)

    def is_installed(self, candidate: str) -> bool:
        """Return True if candidate matches an installed app, shortcut, or alias."""
        low = (candidate or "").strip().lower()
        norm = normalize_token(low)
        if not norm:
            return False

        if low in self.display_names or norm in self.normalized_tokens:
            return True

        for canonical, aliases in APP_ALIAS_MAP.items():
            group = {normalize_token(canonical)} | {normalize_token(a) for a in aliases}
            if norm in group:
                for token in group:
                    if token in self.normalized_tokens:
                        return True
                    if any(token in d for d in self.display_names):
                        return True

        # Substring match on longer tokens (>= 4 chars) to reduce false positives
        if len(norm) >= 4:
            for d in self.display_names:
                d_norm = normalize_token(d)
                if len(d_norm) >= 4 and (norm in d_norm or d_norm in norm):
                    return True
        return False

    def is_process_running(self, proc_name: str) -> bool:
        target = proc_name.lower().removesuffix(".exe")
        return any(p.lower().removesuffix(".exe") == target for p in self.running_processes)


def _read_uninstall_registry(inv: SystemInventory) -> None:
    roots = [
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_READ | winreg.KEY_WOW64_64KEY),
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_READ | winreg.KEY_WOW64_32KEY),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall", winreg.KEY_READ),
    ]
    for hive, subkey, access in roots:
        try:
            with winreg.OpenKey(hive, subkey, 0, access) as key:
                count = winreg.QueryInfoKey(key)[0]
                for idx in range(count):
                    try:
                        child_name = winreg.EnumKey(key, idx)
                        with winreg.OpenKey(key, child_name, 0, access) as item:
                            try:
                                disp, _ = winreg.QueryValueEx(item, "DisplayName")
                                inv.add_name(str(disp))
                            except OSError:
                                pass
                            try:
                                pub, _ = winreg.QueryValueEx(item, "Publisher")
                                if pub and len(str(pub).strip()) >= 3:
                                    inv.add_name(str(pub))
                            except OSError:
                                pass
                            try:
                                loc, _ = winreg.QueryValueEx(item, "InstallLocation")
                                if loc:
                                    cleaned_loc = str(loc).strip('" ').lower()
                                    inv.install_locations.add(cleaned_loc)
                                    base = os.path.basename(cleaned_loc.rstrip("\\/"))
                                    if base:
                                        inv.add_name(base)
                            except OSError:
                                pass
                    except OSError:
                        continue
        except OSError:
            continue

    # Also check Run startup entries (captures portable apps like Sideloadly / UniKey)
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_READ) as run_key:
            val_count = winreg.QueryInfoKey(run_key)[1]
            for idx in range(val_count):
                try:
                    name, val, _ = winreg.EnumValue(run_key, idx)
                    inv.add_name(str(name))
                    if val:
                        exe = os.path.basename(str(val).strip('"').split('"')[0].split(" --")[0])
                        inv.add_name(os.path.splitext(exe)[0])
                except OSError:
                    continue
    except OSError:
        pass


def _scan_installed_dirs(inv: SystemInventory, user_profile: str) -> None:
    dirs_to_scan = [
        os.path.join(user_profile, "AppData", "Local", "Programs"),
        os.path.join(user_profile, "scoop", "apps"),
        r"C:\ProgramData\chocolatey\lib",
    ]
    for drv in get_fixed_drives():
        dirs_to_scan.append(os.path.join(drv, "Program Files"))
        dirs_to_scan.append(os.path.join(drv, "Program Files (x86)"))
    for d in dirs_to_scan:
        if not os.path.isdir(d):
            continue
        try:
            with os.scandir(d) as it:
                for entry in it:
                    if entry.is_dir(follow_symlinks=False):
                        inv.add_name(entry.name)
        except OSError:
            continue

    # Desktop & Start Menu shortcuts + Desktop portable folders
    shortcut_roots = [
        os.path.join(user_profile, "Desktop"),
        os.path.join(user_profile, "AppData", "Roaming", "Microsoft", "Windows", "Start Menu", "Programs"),
        r"C:\ProgramData\Microsoft\Windows\Start Menu\Programs",
    ]
    for root in shortcut_roots:
        if not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            for dn in dirnames:
                inv.add_name(dn)
            for fn in filenames:
                low = fn.lower()
                if low.endswith((".lnk", ".exe")):
                    inv.add_name(os.path.splitext(fn)[0])

    # Local CLI binaries and global npm packages
    local_bin = os.path.join(user_profile, ".local", "bin")
    if os.path.isdir(local_bin):
        try:
            for entry in os.scandir(local_bin):
                if entry.name.lower().endswith(".exe"):
                    inv.add_name(os.path.splitext(entry.name)[0])
        except OSError:
            pass

    npm_modules = os.path.join(user_profile, "AppData", "Roaming", "npm", "node_modules")
    if os.path.isdir(npm_modules):
        try:
            for entry in os.scandir(npm_modules):
                if entry.is_dir(follow_symlinks=False):
                    inv.add_name(entry.name)
        except OSError:
            pass


def _read_running_processes(inv: SystemInventory) -> None:
    try:
        out = subprocess.check_output(
            ["tasklist", "/FO", "CSV", "/NH"],
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=5,
        )
        for line in out.splitlines():
            line = line.strip()
            if not line.startswith('"'):
                continue
            proc = line.split('","', 1)[0].strip('"')
            if proc:
                inv.running_processes.add(proc)
    except Exception:
        pass


def _read_appx_packages(inv: SystemInventory) -> None:
    try:
        out = subprocess.check_output(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                "Get-AppxPackage | Select-Object -ExpandProperty Name",
            ],
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=8,
        )
        for line in out.splitlines():
            name = line.strip()
            if name:
                inv.appx_names.add(name.lower())
                inv.add_name(name)
    except Exception:
        pass


def collect_installed_apps(user_profile: str | None = None) -> SystemInventory:
    """Build a SystemInventory of installed software on this Windows machine."""
    profile = user_profile or os.path.expanduser("~")
    inv = SystemInventory()
    _read_uninstall_registry(inv)
    _scan_installed_dirs(inv, profile)
    _read_running_processes(inv)
    _read_appx_packages(inv)
    return inv
