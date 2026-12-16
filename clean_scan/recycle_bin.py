"""Windows Recycle Bin, UAC elevation, and Explorer helpers."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
import subprocess
import sys
from typing import Tuple

FO_DELETE = 0x0003
FOF_SILENT = 0x0004
FOF_NOCONFIRMATION = 0x0010
FOF_ALLOWUNDO = 0x0040
FOF_NOERRORUI = 0x0400

SAFE_RECYCLE_FLAGS = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("wFunc", wintypes.UINT),
        ("pFrom", wintypes.LPCWSTR),
        ("pTo", wintypes.LPCWSTR),
        ("fFlags", ctypes.c_uint16),
        ("fAnyOperationsAborted", wintypes.BOOL),
        ("hNameMappings", wintypes.LPVOID),
        ("lpszProgressTitle", wintypes.LPCWSTR),
    ]


def is_admin() -> bool:
    """Return True if the current process has Administrator privileges."""
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def relaunch_as_admin(script_path: str) -> bool:
    """Relaunch the application with Administrator elevation via UAC prompt."""
    if getattr(sys, "frozen", False):
        executable = sys.executable
        params = ""
        work_dir = os.path.dirname(os.path.abspath(executable))
    else:
        executable = sys.executable
        if executable.lower().endswith("python.exe"):
            pythonw = os.path.join(os.path.dirname(executable), "pythonw.exe")
            if os.path.exists(pythonw):
                executable = pythonw
        params = f'"{os.path.abspath(script_path)}"'
        work_dir = os.path.dirname(os.path.abspath(script_path))

    ret = ctypes.windll.shell32.ShellExecuteW(
        None,
        "runas",
        executable,
        params,
        work_dir,
        1,
    )
    return int(ret) > 32


def open_in_explorer(path: str) -> None:
    """Open the given file or folder in Windows Explorer."""
    norm = os.path.normpath(path)
    if os.path.isfile(norm):
        subprocess.Popen(["explorer", f"/select,{norm}"])
    elif os.path.isdir(norm):
        subprocess.Popen(["explorer", norm])
    else:
        parent = os.path.dirname(norm)
        if os.path.isdir(parent):
            subprocess.Popen(["explorer", parent])


def _sh_recycle_single(target_path: str) -> Tuple[bool, int]:
    """Send a single path to the Windows Recycle Bin without UI popups."""
    norm = os.path.normpath(target_path)
    if not os.path.lexists(norm):
        return True, 0

    op = _SHFILEOPSTRUCTW()
    op.hwnd = None
    op.wFunc = FO_DELETE
    op.pFrom = norm + "\0\0"
    op.pTo = None
    op.fFlags = SAFE_RECYCLE_FLAGS
    op.fAnyOperationsAborted = False
    op.hNameMappings = None
    op.lpszProgressTitle = None

    result_code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    exists_after = os.path.lexists(norm)
    ok = (result_code == 0) and (not exists_after) and (not op.fAnyOperationsAborted)
    return ok, int(result_code)


def get_dir_size(path: str) -> Tuple[int, int]:
    """Return (total_bytes, file_count) for a directory or single file."""
    if not os.path.lexists(path):
        return 0, 0
    if os.path.islink(path):
        return 0, 0
    if os.path.isfile(path):
        try:
            return os.path.getsize(path), 1
        except OSError:
            return 0, 1

    total = 0
    count = 0
    stack = [path]
    while stack:
        current = stack.pop()
        try:
            with os.scandir(current) as it:
                for entry in it:
                    try:
                        if entry.is_symlink():
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            stack.append(entry.path)
                        elif entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                            count += 1
                    except OSError:
                        continue
        except OSError:
            continue
    return total, count


def send_path_to_recycle_bin(path: str, children_only: bool = False) -> dict:
    """Move a path (or its direct children) to the Recycle Bin.

    Returns a summary dict with keys:
    recycled_bytes, recycled_count, skipped_count, skipped_bytes, error_codes.
    """
    summary = {
        "recycled_bytes": 0,
        "recycled_count": 0,
        "skipped_count": 0,
        "skipped_bytes": 0,
        "error_codes": [],
    }
    if not os.path.lexists(path):
        return summary

    if not children_only:
        size, _ = get_dir_size(path)
        ok, code = _sh_recycle_single(path)
        if ok:
            summary["recycled_bytes"] += size
            summary["recycled_count"] += 1
        else:
            summary["skipped_count"] += 1
            summary["skipped_bytes"] += size
            if code:
                summary["error_codes"].append(code)
        return summary

    try:
        entries = list(os.scandir(path))
    except OSError as exc:
        summary["skipped_count"] += 1
        summary["error_codes"].append(exc.errno or -1)
        return summary

    for entry in entries:
        size, _ = get_dir_size(entry.path)
        ok, code = _sh_recycle_single(entry.path)
        if ok:
            summary["recycled_bytes"] += size
            summary["recycled_count"] += 1
        else:
            summary["skipped_count"] += 1
            summary["skipped_bytes"] += size
            if code and code not in summary["error_codes"]:
                summary["error_codes"].append(code)
    return summary
