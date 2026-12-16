"""Data models and formatting utilities for CleanScan."""

from dataclasses import dataclass, field


CATEGORY_ORPHAN = "App cũ đã gỡ"
CATEGORY_UPDATER = "Bản cập nhật & Bộ cài cũ"
CATEGORY_TEMP = "File tạm, Log & Crash Dump"
CATEGORY_OPTIONAL = "Mục lớn cần cân nhắc"

ALL_CATEGORIES = (
    CATEGORY_ORPHAN,
    CATEGORY_UPDATER,
    CATEGORY_TEMP,
    CATEGORY_OPTIONAL,
)

RISK_SAFE = "An toàn"
RISK_REVIEW = "Cân nhắc"


@dataclass
class ScanItem:
    """Represents a candidate file, folder, or wildcard-children entry found by scanning."""

    item_id: str
    category: str
    risk: str
    name: str
    path: str
    size_bytes: int
    reason: str
    checked: bool = True
    needs_admin: bool = False
    is_dir: bool = False
    children_only: bool = False
    file_count: int = 1
    skip_reason: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def size_display(self) -> str:
        return format_size(self.size_bytes)


def format_size(size_bytes: int) -> str:
    """Format a byte count as a human-readable string."""
    if size_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB")
    value = float(size_bytes)
    for unit in units:
        if value < 1024.0 or unit == units[-1]:
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.2f} {unit}"
        value /= 1024.0
    return f"{size_bytes} B"
