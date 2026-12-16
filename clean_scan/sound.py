"""Non-blocking Hello Kitty sound playback helper using Windows MCI + winsound fallback."""

from __future__ import annotations

import ctypes
import os
import threading
from typing import Optional

try:
    import winsound
except ImportError:  # pragma: no cover
    winsound = None

from . import resource_path


class SoundPlayer:
    """Plays bundled WAV sounds asynchronously without blocking the UI."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._lock = threading.Lock()
        self._play_seq = 0
        self._active_alias: Optional[str] = None

    def _mci_play_sync(self, full_path: str, alias: str) -> bool:
        try:
            winmm = ctypes.windll.winmm
            buf = ctypes.create_unicode_buffer(256)
            rc_open = winmm.mciSendStringW(f'open "{full_path}" type waveaudio alias {alias}', buf, 255, 0)
            if rc_open != 0:
                return False
            try:
                rc_play = winmm.mciSendStringW(f"play {alias} wait", buf, 255, 0)
                return rc_play == 0
            finally:
                winmm.mciSendStringW(f"close {alias}", buf, 255, 0)
        except Exception:
            return False

    def _winsound_fallback(self, full_path: str) -> None:
        if winsound is None:
            return
        try:
            flags = winsound.SND_FILENAME | winsound.SND_ASYNC | getattr(winsound, "SND_NODEFAULT", 0)
            winsound.PlaySound(full_path, flags)
        except Exception:
            pass

    def play(self, filename: str) -> bool:
        """Play an asset WAV file asynchronously. Returns True if playback was dispatched."""
        if not self.enabled:
            return False
        full_path = resource_path(os.path.join("assets", filename))
        if not os.path.isfile(full_path):
            return False

        self.stop()
        with self._lock:
            self._play_seq += 1
            alias = f"hk_sound_{self._play_seq}"
            self._active_alias = alias

        def worker() -> None:
            if not self._mci_play_sync(full_path, alias):
                self._winsound_fallback(full_path)

        threading.Thread(target=worker, daemon=True).start()
        return True

    def stop(self) -> None:
        with self._lock:
            alias = self._active_alias
            self._active_alias = None
        if alias:
            try:
                winmm = ctypes.windll.winmm
                buf = ctypes.create_unicode_buffer(64)
                winmm.mciSendStringW(f"stop {alias}", buf, 63, 0)
                winmm.mciSendStringW(f"close {alias}", buf, 63, 0)
            except Exception:
                pass
        if winsound is not None:
            try:
                winsound.PlaySound(None, winsound.SND_PURGE)
            except Exception:
                pass
