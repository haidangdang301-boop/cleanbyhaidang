"""Entry point for clean by haidang GUI and CLI scan mode."""

from __future__ import annotations

import argparse
import sys

from clean_scan import APP_NAME
from clean_scan.models import format_size
from clean_scan.recycle_bin import is_admin
from clean_scan.scanner import CleanScanner


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} — Quét file rác & app cũ toàn máy")
    parser.add_argument(
        "--scan-only",
        action="store_true",
        help="Quét và in kết quả ra terminal (không mở GUI, không xóa file).",
    )
    parser.add_argument(
        "--drive",
        action="append",
        help="Chỉ định ổ đĩa cần quét (ví dụ: --drive C:\\). Mặc định quét tất cả ổ đĩa.",
    )
    parser.add_argument(
        "--no-splash",
        action="store_true",
        help="Bỏ qua màn hình animation khi khởi động.",
    )
    args = parser.parse_args(argv)

    if args.scan_only:
        scanner = CleanScanner(drives=args.drive)
        items = scanner.scan()
        print(f"{APP_NAME} | Drives: {scanner.drives} | Admin: {is_admin()} | Found: {len(items)} items")
        for it in items:
            flag = "[SAFE]" if it.checked else "[REVIEW]"
            adm = "[ADMIN]" if it.needs_admin else "[USER]"
            print(f"{flag} {adm} {it.size_display:>10} | {it.category} | {it.path}")
        total = sum(it.size_bytes for it in items)
        safe_total = sum(it.size_bytes for it in items if it.checked)
        print(f"Total: {format_size(total)} | Auto-selected safe: {format_size(safe_total)}")
        return 0

    from clean_scan.ui import CleanScanApp

    app = CleanScanApp(entry_script=__file__, show_splash=not args.no_splash)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
