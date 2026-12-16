"""Core scanning engine for orphaned apps, updaters, temp/logs, and optional large caches."""

from __future__ import annotations

import os
import re
import threading
import time
from typing import Callable, List, Optional, Set

from .installed_apps import SystemInventory, collect_installed_apps, get_fixed_drives
from .models import (
    CATEGORY_OPTIONAL,
    CATEGORY_ORPHAN,
    CATEGORY_TEMP,
    CATEGORY_UPDATER,
    RISK_REVIEW,
    RISK_SAFE,
    ScanItem,
)
from .recycle_bin import get_dir_size, is_admin


# Folders that belong to Windows, hardware vendors, active tooling, or personal user data
# and must NEVER be flagged as orphaned uninstalled apps.
PROTECTED_FOLDER_NAMES: Set[str] = {
    "microsoft",
    "microsoft sdks",
    "microsoft visual studio",
    "windows",
    "windowsapps",
    "windows defender",
    "windows app certification kit",
    "packages",
    "package cache",
    "packagemanagement",
    "application data",
    "history",
    "temporary internet files",
    "virtualstore",
    "comms",
    "connecteddevicesplatform",
    "peerdistrepub",
    "publishers",
    "toastnotificationmanagercompat",
    "identitynexusintegration",
    ".identityservice",
    "asp.net",
    "d3dscache",
    "fontconfig",
    "crashdumps",
    "temp",
    "intel",
    "amd",
    "nvidia",
    "common files",
    "modifiablewindowsapps",
    "usoprivate",
    "usoshared",
    "setupproducts",
    "productdata",
    "productdata3",
    "chocolatey",
    "chocolateyhttpcache",
    "dbg",
    "nuget",
    "java",
    "cache",
    "programs",
    "npm",
    "npm-cache",
    "pip",
    "antigravity",
    "antigravity-updater",
    "agy",
    ".gemini",
    ".claude",
    "zalodata",
    "zalocallcrashdumps",
    "telegram desktop",
    "google",
    "adobe",
    "apple",
    "apple computer",
    "apple inc",
    "bluestacks_nxt",
    "bluestacks",
    "hd-player",
    "bst_boost_interprocess",
    "roblox",
    "winrar",
    "inkscape",
    "cloudflare",
    "com.cloudflare",
    "3utools",
    "shooterspool",
    "hibit uninstaller",
    "sentry",
    "node-addon-native-custom-loader",
    "freellmapi",
    "cockpit tools",
    "cockpit-tools",
    "com.jlcodes.cockpit-tools",
    "9router",
    "yub-x",
    "yubx",
    "com.yub-x.ui",
    "sideloadly",
    "iobit",
}


ProgressCallback = Callable[[int, str], None]


class CleanScanner:
    """Scans all local drives and user profiles for safe junk and uninstalled app leftovers."""

    SKIP_WALK_DIRS: Set[str] = {
        "$recycle.bin",
        "system volume information",
        "windows",
        "windows.old",
        "program files",
        "program files (x86)",
        "programdata",
        "users",
        "appdata",
        "recovery",
        "perflogs",
        "msocache",
        "config.msi",
        "$windows.~bt",
        "$windows.~ws",
        ".git",
        "node_modules",
        ".venv",
        "venv",
        "scoop",
        ".gemini",
    }

    def __init__(
        self,
        user_profile: Optional[str] = None,
        system_drive: str = "C:\\",
        drives: Optional[List[str]] = None,
        inventory: Optional[SystemInventory] = None,
    ) -> None:
        self.user_profile = os.path.normpath(user_profile or os.path.expanduser("~"))
        self.system_drive = os.path.normpath(system_drive).rstrip("\\/") + "\\"
        if drives is not None:
            self.drives = [os.path.normpath(d).rstrip("\\/") + "\\" for d in drives]
        elif system_drive != "C:\\":
            self.drives = [self.system_drive]
        else:
            self.drives = get_fixed_drives()
        self.inventory = inventory
        self._running_as_admin = is_admin()
        self._id_counter = 0
        self._seen_paths: Set[str] = set()

    def _next_id(self) -> str:
        self._id_counter += 1
        return f"item-{self._id_counter}"

    def _needs_admin_for_path(self, path: str) -> bool:
        if self._running_as_admin:
            return False
        norm = os.path.normpath(path).lower()
        user_root = self.user_profile.lower()
        if norm.startswith(user_root + os.sep) or norm == user_root:
            return False
        if norm.startswith(os.path.join(self.system_drive, "windows", "temp").lower()):
            return False
        if norm.startswith(self.system_drive.lower()):
            return True
        # On secondary drives, only OS/Program system folders need Admin
        rel = norm[3:] if len(norm) > 3 else ""
        admin_prefixes = (
            "program files",
            "programdata",
            "msocache",
            "config.msi",
            "$windows.~bt",
            "$windows.~ws",
            "windows.old",
        )
        return any(rel == p or rel.startswith(p + os.sep) for p in admin_prefixes)

    def _add_item(
        self,
        items: List[ScanItem],
        *,
        category: str,
        risk: str,
        name: str,
        path: str,
        reason: str,
        checked: bool,
        children_only: bool = False,
        include_empty: bool = False,
        size_override: Optional[int] = None,
        file_count_override: Optional[int] = None,
    ) -> None:
        norm_path = os.path.normpath(path).lower()
        if norm_path in self._seen_paths:
            return
        if not os.path.lexists(path):
            return
        self._seen_paths.add(norm_path)
        is_dir = os.path.isdir(path)
        if size_override is not None:
            size_bytes = size_override
            file_count = file_count_override if file_count_override is not None else 1
        elif children_only and is_dir:
            size_bytes = 0
            file_count = 0
            try:
                with os.scandir(path) as it:
                    for entry in it:
                        s, c = get_dir_size(entry.path)
                        size_bytes += s
                        file_count += max(c, 1)
            except OSError:
                return
            if file_count == 0 and not include_empty:
                return
        else:
            size_bytes, file_count = get_dir_size(path)
            if not include_empty and is_dir and size_bytes == 0 and file_count == 0:
                return

        items.append(
            ScanItem(
                item_id=self._next_id(),
                category=category,
                risk=risk,
                name=name,
                path=path,
                size_bytes=size_bytes,
                reason=reason,
                checked=checked,
                needs_admin=self._needs_admin_for_path(path),
                is_dir=is_dir,
                children_only=children_only,
                file_count=file_count,
            )
        )

    def scan(
        self,
        progress_cb: Optional[ProgressCallback] = None,
        cancel_event: Optional[threading.Event] = None,
    ) -> List[ScanItem]:
        """Run all scan passes across selected drives and return sorted ScanItem objects."""
        items: List[ScanItem] = []
        self._seen_paths.clear()

        def report(pct: int, msg: str) -> bool:
            if cancel_event and cancel_event.is_set():
                return False
            if progress_cb:
                progress_cb(pct, msg)
            return True

        if not report(5, "Đang thu thập danh sách ứng dụng đang cài..."):
            return items

        if self.inventory is None:
            self.inventory = collect_installed_apps(self.user_profile)

        total_drives = max(1, len(self.drives))
        includes_sys_drive = any(d.upper() == self.system_drive.upper() for d in self.drives)

        if includes_sys_drive:
            if not report(16, f"Đang quét file tạm, log và crash dump trên {self.system_drive}..."):
                return items
            self._scan_temp_and_dumps(items)

            if not report(32, f"Đang quét bản cập nhật cũ & bộ cài trên {self.system_drive}..."):
                return items
            self._scan_updaters_and_installers(items)

            if not report(48, f"Đang đối chiếu thư mục app cũ trên {self.system_drive}..."):
                return items
            self._scan_orphaned_apps(items)

            if not report(62, f"Đang kiểm tra các mục lớn trên {self.system_drive}..."):
                return items
            self._scan_optional_large_items(items)

        base_pct = 65 if includes_sys_drive else 15
        span_pct = 95 - base_pct
        for idx, drive in enumerate(self.drives):
            pct = base_pct + int((idx / total_drives) * span_pct)
            if not report(pct, f"Đang quét toàn bộ thư mục & file rác trên ổ {drive}..."):
                return items
            self._scan_drive_wide(drive, items, cancel_event)

        report(100, f"Hoàn tất quét: tìm thấy {len(items)} mục.")
        items.sort(key=lambda x: (not x.checked, -x.size_bytes, x.name.lower()))
        return items

    def _scan_temp_and_dumps(self, items: List[ScanItem]) -> None:
        local = os.path.join(self.user_profile, "AppData", "Local")
        local_low = os.path.join(self.user_profile, "AppData", "LocalLow")

        temp_children_dirs = [
            (os.path.join(local, "Temp"), "User Temp", "Thư mục file tạm của Windows (bỏ qua file đang được ứng dụng mở)."),
            (os.path.join(local_low, "Temp"), "LocalLow Temp", "File log/tạm cũ trong AppData\\LocalLow\\Temp."),
            (os.path.join(self.system_drive, "Windows", "Temp"), "Windows Temp", "File tạm hệ thống trong C:\\Windows\\Temp."),
            (os.path.join(local, "D3DSCache"), "Direct3D Shader Cache", "Cache shader đồ họa Direct3D, Windows tự tạo lại khi cần."),
            (os.path.join(local, "npm-cache"), "npm debug logs", "Log debug và metadata tạm của npm."),
        ]
        for path, label, reason in temp_children_dirs:
            self._add_item(
                items,
                category=CATEGORY_TEMP,
                risk=RISK_SAFE,
                name=label,
                path=path,
                reason=reason,
                checked=True,
                children_only=True,
            )

        # Empty or dump folders that can be recycled cleanly as a folder
        dump_or_empty_dirs = [
            (os.path.join(local, "CrashDumps"), "CrashDumps", "File crash dump ứng dụng.", False),
            (os.path.join(local, "ZaloCallCrashDumps"), "ZaloCallCrashDumps", "Crash dump cuộc gọi Zalo.", False),
            (os.path.join(local, "pip"), "pip cache", "Cache cài đặt gói Python pip.", False),
            (os.path.join(local, "Google", "Chrome for Testing"), "Chrome for Testing (trống)", "Thư mục trống do công cụ test tạo ra.", True),
            (os.path.join(self.user_profile, "__pycache__"), "Root __pycache__", "Bytecode Python nằm ở thư mục gốc người dùng.", True),
            (os.path.join(self.user_profile, "bin"), "Root bin (trống)", "Thư mục trống ở thư mục gốc người dùng.", True),
            (os.path.join(self.system_drive, "ProgramData", "dbg"), "ProgramData\\dbg", "Thư mục debug logs.", False),
        ]
        for path, label, reason, allow_empty in dump_or_empty_dirs:
            self._add_item(
                items,
                category=CATEGORY_TEMP,
                risk=RISK_SAFE,
                name=label,
                path=path,
                reason=reason,
                checked=True,
                include_empty=allow_empty,
            )

        # Broken log files in C:\Users caused by unquoted spaces in username (e.g. C:\Users\SUC, C:\Users\SUC_*.log)
        user_folder_name = os.path.basename(self.user_profile)
        users_dir = os.path.dirname(self.user_profile)
        if " " in user_folder_name and os.path.isdir(users_dir):
            first_word = user_folder_name.split()[0]
            try:
                for entry in os.scandir(users_dir):
                    if entry.name == user_folder_name:
                        continue
                    if entry.is_file(follow_symlinks=False) and (
                        entry.name.lower() == first_word.lower()
                        or re.match(rf"^{re.escape(first_word)}_\d+.*\.log$", entry.name, re.IGNORECASE)
                    ):
                        self._add_item(
                            items,
                            category=CATEGORY_TEMP,
                            risk=RISK_SAFE,
                            name=f"Log lỗi tên user: {entry.name}",
                            path=entry.path,
                            reason=f"File log bị cắt tên do khoảng trắng trong '{user_folder_name}' khi cài VC++/Visual Studio.",
                            checked=True,
                        )
            except OSError:
                pass

        # Orphan Office ~$ lock files on Desktop / Downloads when Word/Excel isn't locking them
        office_running = self.inventory and (
            self.inventory.is_process_running("WINWORD.EXE")
            or self.inventory.is_process_running("EXCEL.EXE")
            or self.inventory.is_process_running("POWERPNT.EXE")
        )
        for folder_name in ("Desktop", "Downloads"):
            folder_path = os.path.join(self.user_profile, folder_name)
            if not os.path.isdir(folder_path):
                continue
            try:
                for entry in os.scandir(folder_path):
                    if entry.is_file(follow_symlinks=False) and entry.name.startswith("~$"):
                        self._add_item(
                            items,
                            category=CATEGORY_TEMP,
                            risk=RISK_REVIEW if office_running else RISK_SAFE,
                            name=f"File lock Office: {entry.name}",
                            path=entry.path,
                            reason="File khóa tạm (~$) của Word/Excel/RTF còn sót lại.",
                            checked=not office_running,
                        )
            except OSError:
                pass

    def _scan_updaters_and_installers(self, items: List[ScanItem]) -> None:
        local = os.path.join(self.user_profile, "AppData", "Local")

        # 1. *.old / *.old.* binaries alongside active CLI executables
        for bin_dir in (
            os.path.join(self.user_profile, ".local", "bin"),
            os.path.join(local, "agy", "bin"),
        ):
            if not os.path.isdir(bin_dir):
                continue
            try:
                for entry in os.scandir(bin_dir):
                    if entry.is_file(follow_symlinks=False) and (
                        ".exe.old" in entry.name.lower() or entry.name.lower().endswith(".old")
                    ):
                        self._add_item(
                            items,
                            category=CATEGORY_UPDATER,
                            risk=RISK_SAFE,
                            name=entry.name,
                            path=entry.path,
                            reason="File nhị phân cũ (.old) còn sót lại sau khi tự động cập nhật.",
                            checked=True,
                        )
            except OSError:
                pass

        # 2. Old Claude Code CLI versions (keep newest version folder)
        claude_versions = os.path.join(self.user_profile, ".local", "share", "claude", "versions")
        if os.path.isdir(claude_versions):
            try:
                dirs = [e for e in os.scandir(claude_versions) if e.is_dir(follow_symlinks=False)]
                if len(dirs) > 1:
                    dirs.sort(key=lambda e: e.stat(follow_symlinks=False).st_mtime, reverse=True)
                    newest = dirs[0].name
                    for old_dir in dirs[1:]:
                        self._add_item(
                            items,
                            category=CATEGORY_UPDATER,
                            risk=RISK_SAFE,
                            name=f"Claude CLI bản cũ ({old_dir.name})",
                            path=old_dir.path,
                            reason=f"Phiên bản cũ của Claude Code CLI (đang giữ lại bản mới nhất {newest}).",
                            checked=True,
                        )
            except OSError:
                pass

        # 3. DeepSeek Harness updater cache (when DeepSeek Harness is already installed)
        ds_updater = os.path.join(local, "@deepseek-aidsh-desktop-updater")
        if os.path.isdir(ds_updater) and self.inventory and self.inventory.is_installed("DeepSeek Harness"):
            self._add_item(
                items,
                category=CATEGORY_UPDATER,
                risk=RISK_SAFE,
                name="@deepseek-aidsh-desktop-updater",
                path=ds_updater,
                reason="File bộ cài (installer.exe) lưu cache sau khi DeepSeek Harness đã cài xong.",
                checked=True,
            )

        # 4. Scoop cache
        scoop_cache = os.path.join(self.user_profile, "scoop", "cache")
        self._add_item(
            items,
            category=CATEGORY_UPDATER,
            risk=RISK_SAFE,
            name="Scoop download cache",
            path=scoop_cache,
            reason="Các file nén (.zip/.7z/.msi) còn lại sau khi Scoop đã giải nén cài đặt.",
            checked=True,
            children_only=True,
        )

        # 5. Roblox Downloads & logs
        roblox_dir = os.path.join(local, "Roblox")
        if os.path.isdir(roblox_dir):
            self._add_item(
                items,
                category=CATEGORY_UPDATER,
                risk=RISK_SAFE,
                name="Roblox\\Downloads",
                path=os.path.join(roblox_dir, "Downloads"),
                reason="Gói tải cài đặt Roblox cũ (Roblox chạy bằng Versions và rbx-storage).",
                checked=True,
            )
            self._add_item(
                items,
                category=CATEGORY_UPDATER,
                risk=RISK_SAFE,
                name="Roblox\\logs",
                path=os.path.join(roblox_dir, "logs"),
                reason="File log cũ của Roblox Player/Studio.",
                checked=True,
            )

        # 6. ProgramData Chocolatey cache/logs & IObit Driver Booster Downloads
        self._add_item(
            items,
            category=CATEGORY_UPDATER,
            risk=RISK_SAFE,
            name="ChocolateyHttpCache",
            path=os.path.join(self.system_drive, "ProgramData", "ChocolateyHttpCache"),
            reason="Cache tải HTTP của Chocolatey.",
            checked=True,
        )
        self._add_item(
            items,
            category=CATEGORY_UPDATER,
            risk=RISK_SAFE,
            name="Chocolatey logs",
            path=os.path.join(self.system_drive, "ProgramData", "chocolatey", "logs"),
            reason="File log cài đặt cũ của Chocolatey.",
            checked=True,
            children_only=True,
        )
        self._add_item(
            items,
            category=CATEGORY_UPDATER,
            risk=RISK_SAFE,
            name="Driver Booster\\Download",
            path=os.path.join(self.system_drive, "ProgramData", "IObit", "Driver Booster", "Download"),
            reason="Gói driver tải tạm sau khi Driver Booster đã cài đặt (giữ nguyên thư mục Backups).",
            checked=True,
        )

        # 7. Office Deployment Tool temp folder in C:\Program Files\1 & msedge_installer.log
        odt_dir = os.path.join(self.system_drive, "Program Files", "1")
        if os.path.isdir(odt_dir):
            try:
                files = {f.lower() for f in os.listdir(odt_dir)}
                if any("officedeploymenttool" in f for f in files) and "setup.exe" in files:
                    self._add_item(
                        items,
                        category=CATEGORY_UPDATER,
                        risk=RISK_SAFE,
                        name="Office Deployment Tool (Program Files\\1)",
                        path=odt_dir,
                        reason="Thư mục tạm giải nén bộ cài Office Deployment Tool sau khi đã cài xong Office.",
                        checked=True,
                    )
            except OSError:
                pass

        edge_log = os.path.join(self.system_drive, "Program Files", "msedge_installer.log")
        self._add_item(
            items,
            category=CATEGORY_UPDATER,
            risk=RISK_SAFE,
            name="msedge_installer.log",
            path=edge_log,
            reason="File log cài đặt Microsoft Edge cũ trong Program Files.",
            checked=True,
        )

    def _scan_orphaned_apps(self, items: List[ScanItem]) -> None:
        local = os.path.join(self.user_profile, "AppData", "Local")
        roaming = os.path.join(self.user_profile, "AppData", "Roaming")
        local_low = os.path.join(self.user_profile, "AppData", "LocalLow")
        prog_data = os.path.join(self.system_drive, "ProgramData")

        inv = self.inventory or SystemInventory()

        # Known high-confidence uninstalled leftovers
        if not inv.is_installed("WPS Office") and not inv.is_installed("Kingsoft"):
            self._add_item(
                items,
                category=CATEGORY_ORPHAN,
                risk=RISK_SAFE,
                name="WPS Office Installers",
                path=os.path.join(prog_data, "WPS"),
                reason="Bộ cài WPS Office còn sót trong ProgramData (WPS Office không còn cài trên máy).",
                checked=True,
            )

        if not inv.is_installed("Avast") and not inv.is_installed("BreachGuard"):
            self._add_item(
                items,
                category=CATEGORY_ORPHAN,
                risk=RISK_SAFE,
                name="Avast Software",
                path=os.path.join(prog_data, "Avast Software"),
                reason="Thư mục log/cấu hình của Avast / BreachGuard đã gỡ khỏi máy.",
                checked=True,
            )

        # Claude Desktop (AppData\Roaming\Claude, Local\Claude-3p) vs Claude Code CLI (.local\bin\claude.exe)
        claude_desktop_installed = any(
            "claude" in name and "code" not in name
            for name in (inv.appx_names | inv.display_names)
        )
        if not claude_desktop_installed:
            for p, lbl in (
                (os.path.join(roaming, "Claude"), "Claude Desktop (Roaming)"),
                (os.path.join(local, "Claude-3p"), "Claude-3p (Local)"),
                (os.path.join(prog_data, "Claude"), "Claude Logs (ProgramData)"),
                (os.path.join(self.user_profile, ".claude-server-commander"), ".claude-server-commander"),
            ):
                self._add_item(
                    items,
                    category=CATEGORY_ORPHAN,
                    risk=RISK_SAFE,
                    name=lbl,
                    path=p,
                    reason="Dữ liệu/cache của Claude Desktop đã gỡ (Claude Code CLI trong .claude được giữ nguyên).",
                    checked=True,
                    include_empty=(lbl == ".claude-server-commander"),
                )

        if not inv.is_installed("LDPlayer") and not inv.is_installed("leidian"):
            self._add_item(
                items,
                category=CATEGORY_ORPHAN,
                risk=RISK_SAFE,
                name="changzhi_leidian.data (LDPlayer)",
                path=os.path.join(roaming, "changzhi_leidian.data"),
                reason="File sót lại của giả lập LDPlayer đã gỡ.",
                checked=True,
                include_empty=True,
            )

        if not inv.is_installed("SolidDocuments") and not inv.is_installed("Solid PDF"):
            self._add_item(
                items,
                category=CATEGORY_ORPHAN,
                risk=RISK_SAFE,
                name="SolidDocuments (trống)",
                path=os.path.join(local, "SolidDocuments"),
                reason="Thư mục trống của Solid Documents đã gỡ.",
                checked=True,
                include_empty=True,
            )

        if not inv.is_installed("Optimizer") and not inv.is_process_running("Optimizer"):
            self._add_item(
                items,
                category=CATEGORY_ORPHAN,
                risk=RISK_SAFE,
                name="Optimizer (ProgramData)",
                path=os.path.join(prog_data, "Optimizer"),
                reason="Thư mục tạm/script còn sót của tool Optimizer.",
                checked=True,
            )

        # IObit sub-products that aren't installed (Driver Booster IS installed, ASC/Uninstaller may not be)
        iobit_pd = os.path.join(prog_data, "IObit")
        if os.path.isdir(iobit_pd):
            if not inv.is_installed("Advanced SystemCare"):
                for sub_name, desc in (
                    ("Advanced SystemCare", "Thư mục sót của Advanced SystemCare."),
                    ("ASCCache.dat", "File cache của Advanced SystemCare."),
                ):
                    self._add_item(
                        items,
                        category=CATEGORY_ORPHAN,
                        risk=RISK_SAFE,
                        name=f"IObit\\{sub_name}",
                        path=os.path.join(iobit_pd, sub_name),
                        reason=desc,
                        checked=True,
                        include_empty=True,
                    )
            if not inv.is_installed("IObit Uninstaller"):
                self._add_item(
                    items,
                    category=CATEGORY_ORPHAN,
                    risk=RISK_SAFE,
                    name="IObit\\IObit Uninstaller",
                    path=os.path.join(iobit_pd, "IObit Uninstaller"),
                    reason="Thư mục sót của IObit Uninstaller.",
                    checked=True,
                    include_empty=True,
                )

        # Heuristic scan for unknown folders in AppData & ProgramData (always marked REVIEW & unchecked)
        already_flagged = {os.path.normpath(it.path).lower() for it in items}
        for root_dir, root_label in (
            (local, "AppData\\Local"),
            (roaming, "AppData\\Roaming"),
            (local_low, "AppData\\LocalLow"),
            (prog_data, "ProgramData"),
        ):
            if not os.path.isdir(root_dir):
                continue
            try:
                for entry in os.scandir(root_dir):
                    if not entry.is_dir(follow_symlinks=False):
                        continue
                    norm_path = os.path.normpath(entry.path).lower()
                    if norm_path in already_flagged:
                        continue
                    low_name = entry.name.lower()
                    if low_name in PROTECTED_FOLDER_NAMES or low_name.startswith("regid."):
                        continue
                    if inv.is_installed(entry.name):
                        continue
                    self._add_item(
                        items,
                        category=CATEGORY_ORPHAN,
                        risk=RISK_REVIEW,
                        name=f"{entry.name} ({root_label})",
                        path=entry.path,
                        reason="Không khớp với app đã cài trong Registry/Program Files (cần kiểm tra trước khi xóa vì có thể là app portable).",
                        checked=False,
                    )
            except OSError:
                continue

    def _scan_optional_large_items(self, items: List[ScanItem]) -> None:
        local = os.path.join(self.user_profile, "AppData", "Local")
        roaming = os.path.join(self.user_profile, "AppData", "Roaming")

        # 1. iOS .ipsw firmware files in iTunes iPhone Software Updates
        ipsw_dir = os.path.join(roaming, "Apple Computer", "iTunes", "iPhone Software Updates")
        if os.path.isdir(ipsw_dir):
            try:
                for entry in os.scandir(ipsw_dir):
                    if entry.is_file(follow_symlinks=False) and entry.name.lower().endswith(".ipsw"):
                        self._add_item(
                            items,
                            category=CATEGORY_OPTIONAL,
                            risk=RISK_REVIEW,
                            name=f"Firmware iOS: {entry.name}",
                            path=entry.path,
                            reason="File firmware iOS tải qua iTunes — chỉ xóa nếu bạn không còn nhu cầu restore bản iOS này.",
                            checked=False,
                        )
            except OSError:
                pass

        # 2. Sideloadly .ipa cache
        sideloadly_cache = os.path.join(local, "cache", "sideloadly")
        self._add_item(
            items,
            category=CATEGORY_OPTIONAL,
            risk=RISK_REVIEW,
            name="Sideloadly IPA cache",
            path=sideloadly_cache,
            reason="Cache file .ipa đã nạp qua Sideloadly — xóa sẽ giải phóng dung lượng nhưng cần nạp lại .ipa nếu re-sign.",
            checked=False,
            children_only=True,
        )

        # 3. Puppeteer browser cache
        puppeteer_cache = os.path.join(self.user_profile, ".cache", "puppeteer")
        self._add_item(
            items,
            category=CATEGORY_OPTIONAL,
            risk=RISK_REVIEW,
            name="Puppeteer Chrome cache",
            path=puppeteer_cache,
            reason="Trình duyệt Chrome headless do Puppeteer tải về — xóa nếu không dùng tool/script Puppeteer.",
            checked=False,
        )

        # 4. Chrome profile Cache / Code Cache / GPUCache (safe if Chrome closed)
        chrome_user_data = os.path.join(local, "Google", "Chrome", "User Data")
        if os.path.isdir(chrome_user_data):
            chrome_running = bool(self.inventory and self.inventory.is_process_running("chrome.exe"))
            cache_subdirs = ("Cache", "Code Cache", "GPUCache", "DawnGraphiteCache", "DawnWebGPUCache", "GrShaderCache")
            try:
                for profile_entry in os.scandir(chrome_user_data):
                    if not profile_entry.is_dir(follow_symlinks=False):
                        continue
                    if not (profile_entry.name == "Default" or profile_entry.name.startswith("Profile ")):
                        continue
                    total_cache = 0
                    total_files = 0
                    for sub in cache_subdirs:
                        sub_path = os.path.join(profile_entry.path, sub)
                        if os.path.isdir(sub_path):
                            s, c = get_dir_size(sub_path)
                            total_cache += s
                            total_files += c
                    if total_cache >= 25 * 1024 * 1024:
                        # Flag main Cache folder for review (not entire profile!)
                        main_cache = os.path.join(profile_entry.path, "Cache")
                        if os.path.isdir(main_cache):
                            note = " (tắt Chrome trước khi xóa)" if chrome_running else ""
                            self._add_item(
                                items,
                                category=CATEGORY_OPTIONAL,
                                risk=RISK_REVIEW,
                                name=f"Chrome {profile_entry.name} Cache",
                                path=main_cache,
                                reason=f"Cache web Chrome (không mất mật khẩu/cookie){note}.",
                                checked=False,
                                children_only=True,
                            )
            except OSError:
                pass

    def _scan_drive_wide(
        self,
        drive: str,
        items: List[ScanItem],
        cancel_event: Optional[threading.Event] = None,
    ) -> None:
        """Scan any fixed drive (C:, D:, E:...) with the same junk & orphan app rules."""
        if not os.path.isdir(drive):
            return

        inv = self.inventory or SystemInventory()
        is_sys = drive.upper() == self.system_drive.upper()

        # 1. Known drive-root Windows / installer leftover folders
        root_junk = (
            ("MSOCache", CATEGORY_UPDATER, RISK_SAFE, True, "Bộ nhớ đệm cài đặt Microsoft Office cũ."),
            ("Config.Msi", CATEGORY_TEMP, RISK_SAFE, True, "Thư mục rollback tạm của Windows Installer."),
            ("found.000", CATEGORY_TEMP, RISK_SAFE, True, "Mảnh file khôi phục CHKDSK cũ."),
            ("$Windows.~BT", CATEGORY_UPDATER, RISK_REVIEW, False, "Bộ cài nâng cấp Windows tạm (nếu đã nâng cấp xong có thể cân nhắc xóa)."),
            ("$Windows.~WS", CATEGORY_UPDATER, RISK_REVIEW, False, "Thư mục tạm Media Creation Tool / Windows Upgrade."),
            ("Windows.old", CATEGORY_ORPHAN, RISK_REVIEW, False, "Bản Windows cũ sau khi cập nhật (kiểm tra trước nếu cần rollback/lấy dữ liệu)."),
        )
        for folder_name, cat, risk, checked, reason in root_junk:
            p = os.path.join(drive, folder_name)
            self._add_item(
                items,
                category=cat,
                risk=risk,
                name=f"{drive}{folder_name}",
                path=p,
                reason=reason,
                checked=checked,
            )

        # 2. If secondary drive has relocated ProgramData / Program Files / Users profiles
        if not is_sys:
            for pf_name in ("Program Files", "Program Files (x86)", "ProgramData"):
                pf_dir = os.path.join(drive, pf_name)
                if not os.path.isdir(pf_dir):
                    continue
                try:
                    for entry in os.scandir(pf_dir):
                        if not entry.is_dir(follow_symlinks=False):
                            continue
                        low_name = entry.name.lower()
                        if low_name in PROTECTED_FOLDER_NAMES or low_name.startswith("regid."):
                            continue
                        if inv.is_installed(entry.name):
                            continue
                        self._add_item(
                            items,
                            category=CATEGORY_ORPHAN,
                            risk=RISK_REVIEW,
                            name=f"{entry.name} ({drive}{pf_name})",
                            path=entry.path,
                            reason=f"Thư mục app trên ổ {drive} không khớp Registry/Shortcut (cần kiểm tra trước khi xóa).",
                            checked=False,
                        )
                except OSError:
                    pass

            users_dir = os.path.join(drive, "Users")
            if os.path.isdir(users_dir):
                try:
                    for u_entry in os.scandir(users_dir):
                        if not u_entry.is_dir(follow_symlinks=False):
                            continue
                        if u_entry.name.lower() in {"public", "default", "default user", "all users"}:
                            continue
                        if os.path.normpath(u_entry.path).lower() == self.user_profile.lower():
                            continue
                        sub_local = os.path.join(u_entry.path, "AppData", "Local")
                        for sub_name, desc, children in (
                            ("Temp", f"File tạm user trên {drive}", True),
                            ("D3DSCache", f"Shader cache Direct3D trên {drive}", True),
                            ("CrashDumps", f"Crash dump ứng dụng trên {drive}", False),
                        ):
                            self._add_item(
                                items,
                                category=CATEGORY_TEMP,
                                risk=RISK_SAFE,
                                name=f"{u_entry.name}\\{sub_name} ({drive})",
                                path=os.path.join(sub_local, sub_name),
                                reason=desc,
                                checked=True,
                                children_only=children,
                            )
                except OSError:
                    pass

        # 3. Walk non-system folders across the drive (depth <= 5) for junk files & __pycache__
        office_running = inv.is_process_running("WINWORD.EXE") or inv.is_process_running("EXCEL.EXE") or inv.is_process_running("POWERPNT.EXE")
        now_ts = time.time()
        max_depth = 5
        stack = [(drive, 0)]

        while stack:
            if cancel_event and cancel_event.is_set():
                return
            current_dir, depth = stack.pop()
            try:
                with os.scandir(current_dir) as it:
                    entries = list(it)
            except OSError:
                continue

            for entry in entries:
                if cancel_event and cancel_event.is_set():
                    return
                try:
                    if entry.is_symlink():
                        continue
                    low_name = entry.name.lower()
                    if entry.is_dir(follow_symlinks=False):
                        if low_name == "__pycache__":
                            self._add_item(
                                items,
                                category=CATEGORY_TEMP,
                                risk=RISK_SAFE,
                                name=f"__pycache__ ({os.path.relpath(entry.path, drive)})",
                                path=entry.path,
                                reason=f"Thư mục bytecode Python trên ổ {drive}.",
                                checked=True,
                                include_empty=True,
                            )
                            continue
                        if low_name in self.SKIP_WALK_DIRS:
                            continue
                        if depth < max_depth:
                            stack.append((entry.path, depth + 1))
                    elif entry.is_file(follow_symlinks=False):
                        if entry.name.startswith("~$") and low_name.endswith((".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".rtf")):
                            self._add_item(
                                items,
                                category=CATEGORY_TEMP,
                                risk=RISK_REVIEW if office_running else RISK_SAFE,
                                name=f"File lock Office: {entry.name}",
                                path=entry.path,
                                reason=f"File khóa tạm (~$) của Office trên ổ {drive}.",
                                checked=not office_running,
                            )
                        elif low_name == "thumbs.db":
                            self._add_item(
                                items,
                                category=CATEGORY_TEMP,
                                risk=RISK_SAFE,
                                name=f"Thumbs.db ({os.path.basename(current_dir)})",
                                path=entry.path,
                                reason=f"File cache ảnh thu nhỏ của Windows Explorer trên ổ {drive}.",
                                checked=True,
                            )
                        elif low_name.endswith((".dmp", ".mdmp", ".hdmp")):
                            self._add_item(
                                items,
                                category=CATEGORY_TEMP,
                                risk=RISK_SAFE,
                                name=f"Crash dump: {entry.name}",
                                path=entry.path,
                                reason=f"File crash dump lỗi ứng dụng trên ổ {drive}.",
                                checked=True,
                            )
                        elif low_name.endswith(".tmp"):
                            st = entry.stat(follow_symlinks=False)
                            if (now_ts - st.st_mtime) >= 3600:
                                self._add_item(
                                    items,
                                    category=CATEGORY_TEMP,
                                    risk=RISK_SAFE,
                                    name=f"File tạm: {entry.name}",
                                    path=entry.path,
                                    reason=f"File tạm (.tmp) cũ hơn 1 giờ trên ổ {drive}.",
                                    checked=True,
                                )
                        elif ".exe.old" in low_name or low_name.endswith(".exe.old"):
                            self._add_item(
                                items,
                                category=CATEGORY_UPDATER,
                                risk=RISK_SAFE,
                                name=entry.name,
                                path=entry.path,
                                reason=f"File nhị phân cũ (.old) sau cập nhật trên ổ {drive}.",
                                checked=True,
                            )
                        elif low_name.endswith(".ipsw"):
                            st = entry.stat(follow_symlinks=False)
                            if st.st_size >= 100 * 1024 * 1024:
                                self._add_item(
                                    items,
                                    category=CATEGORY_OPTIONAL,
                                    risk=RISK_REVIEW,
                                    name=f"Firmware iOS: {entry.name}",
                                    path=entry.path,
                                    reason=f"File firmware iOS trên ổ {drive} — chỉ xóa nếu không còn dùng để restore.",
                                    checked=False,
                                )
                except OSError:
                    pass
