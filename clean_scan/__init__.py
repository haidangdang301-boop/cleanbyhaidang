"""clean by haidang - Trình quét file rác và tàn dư ứng dụng cũ chủ đề Hello Kitty."""

import os
import sys

APP_NAME = "clean by haidang"
__version__ = "1.0.0"


def resource_path(relative_path: str) -> str:
    """Resolve asset paths for both source execution and PyInstaller bundles."""
    base_dir = getattr(sys, "_MEIPASS", os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
    return os.path.join(base_dir, relative_path)
