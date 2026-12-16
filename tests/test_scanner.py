"""Unit tests for CleanScan scanner, inventory matching, and Recycle Bin safety."""

from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch
import wave

from clean_scan import APP_NAME, resource_path
from clean_scan.installed_apps import SystemInventory
from clean_scan.models import (
    CATEGORY_OPTIONAL,
    CATEGORY_ORPHAN,
    CATEGORY_TEMP,
    CATEGORY_UPDATER,
    RISK_REVIEW,
    RISK_SAFE,
    format_size,
)
from clean_scan.recycle_bin import FOF_ALLOWUNDO, SAFE_RECYCLE_FLAGS, send_path_to_recycle_bin
from clean_scan.scanner import CleanScanner
from clean_scan.sound import SoundPlayer


class TestCleanScan(unittest.TestCase):
    def test_format_size(self) -> None:
        self.assertEqual(format_size(0), "0 B")
        self.assertEqual(format_size(512), "512 B")
        self.assertEqual(format_size(1024), "1.00 KB")
        self.assertEqual(format_size(1024 * 1024 * 5), "5.00 MB")

    def test_recycle_bin_flags_always_include_allow_undo(self) -> None:
        self.assertTrue(bool(SAFE_RECYCLE_FLAGS & FOF_ALLOWUNDO))

    def test_inventory_alias_matching(self) -> None:
        inv = SystemInventory()
        inv.add_name("Cốc Cốc")
        inv.add_name("BlueStacks")
        inv.add_name("Zalo 26.11.12")
        self.assertTrue(inv.is_installed("CocCoc"))
        self.assertTrue(inv.is_installed("HD-Player"))
        self.assertTrue(inv.is_installed("ZaloData"))
        self.assertFalse(inv.is_installed("WPS"))

    def test_scanner_protects_system_and_detects_junk_safely(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            drive = os.path.join(tmp, "drive_c")
            users_dir = os.path.join(drive, "Users")
            profile = os.path.join(users_dir, "TEST USER")
            local = os.path.join(profile, "AppData", "Local")
            roaming = os.path.join(profile, "AppData", "Roaming")
            prog_data = os.path.join(drive, "ProgramData")

            os.makedirs(os.path.join(local, "Temp"), exist_ok=True)
            os.makedirs(os.path.join(local, "Microsoft", "Windows"), exist_ok=True)
            os.makedirs(os.path.join(roaming, "ZaloData"), exist_ok=True)
            os.makedirs(os.path.join(roaming, "Claude", "Cache"), exist_ok=True)
            os.makedirs(os.path.join(prog_data, "WPS", "Installers"), exist_ok=True)
            os.makedirs(os.path.join(profile, ".local", "bin"), exist_ok=True)
            os.makedirs(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.0"), exist_ok=True)
            os.makedirs(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.1"), exist_ok=True)
            os.makedirs(os.path.join(roaming, "Apple Computer", "iTunes", "iPhone Software Updates"), exist_ok=True)
            os.makedirs(os.path.join(local, "MysteryPortableApp"), exist_ok=True)

            with open(os.path.join(local, "Temp", "junk.tmp"), "wb") as f:
                f.write(b"x" * 2048)
            with open(os.path.join(local, "Microsoft", "Windows", "keep.dat"), "wb") as f:
                f.write(b"sys")
            with open(os.path.join(roaming, "ZaloData", "chat.db"), "wb") as f:
                f.write(b"chat")
            with open(os.path.join(roaming, "Claude", "Cache", "c.bin"), "wb") as f:
                f.write(b"claude")
            with open(os.path.join(prog_data, "WPS", "Installers", "wps.exe"), "wb") as f:
                f.write(b"wps" * 100)
            with open(os.path.join(profile, ".local", "bin", "claude.exe.old.123"), "wb") as f:
                f.write(b"oldbin")
            with open(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.0", "claude.exe"), "wb") as f:
                f.write(b"v0")
            with open(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.1", "claude.exe"), "wb") as f:
                f.write(b"v1")
            with open(os.path.join(users_dir, "TEST"), "wb") as f:
                f.write(b"broken-space-log")
            with open(
                os.path.join(roaming, "Apple Computer", "iTunes", "iPhone Software Updates", "test.ipsw"),
                "wb",
            ) as f:
                f.write(b"ipsw")
            with open(os.path.join(local, "MysteryPortableApp", "data.bin"), "wb") as f:
                f.write(b"abc")

            # Make 1.0.1 newer than 1.0.0
            os.utime(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.0"), (1000, 1000))
            os.utime(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.1"), (2000, 2000))

            inv = SystemInventory()
            inv.add_name("Zalo")
            scanner = CleanScanner(user_profile=profile, system_drive=drive + os.sep, inventory=inv)
            items = scanner.scan()
            by_path = {os.path.normpath(it.path): it for it in items}

            # Protected paths must NEVER appear
            self.assertNotIn(os.path.normpath(os.path.join(local, "Microsoft")), by_path)
            self.assertNotIn(os.path.normpath(os.path.join(roaming, "ZaloData")), by_path)
            self.assertNotIn(os.path.normpath(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.1")), by_path)

            # Safe junk must appear and be checked
            temp_item = by_path[os.path.normpath(os.path.join(local, "Temp"))]
            self.assertEqual(temp_item.category, CATEGORY_TEMP)
            self.assertTrue(temp_item.children_only)
            self.assertTrue(temp_item.checked)

            self.assertIn(os.path.normpath(os.path.join(users_dir, "TEST")), by_path)
            self.assertIn(os.path.normpath(os.path.join(profile, ".local", "bin", "claude.exe.old.123")), by_path)
            self.assertIn(os.path.normpath(os.path.join(profile, ".local", "share", "claude", "versions", "1.0.0")), by_path)
            self.assertEqual(by_path[os.path.normpath(os.path.join(prog_data, "WPS"))].category, CATEGORY_ORPHAN)
            self.assertTrue(by_path[os.path.normpath(os.path.join(roaming, "Claude"))].checked)

            # Unknown portable app must be REVIEW and unchecked by default
            mystery = by_path[os.path.normpath(os.path.join(local, "MysteryPortableApp"))]
            self.assertEqual(mystery.risk, RISK_REVIEW)
            self.assertFalse(mystery.checked)

            # IPSW must be OPTIONAL + REVIEW + unchecked by default
            ipsw = by_path[os.path.normpath(os.path.join(roaming, "Apple Computer", "iTunes", "iPhone Software Updates", "test.ipsw"))]
            self.assertEqual(ipsw.category, CATEGORY_OPTIONAL)
            self.assertFalse(ipsw.checked)

    def test_multi_drive_scanning_detects_secondary_drive_junk_and_orphans(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            drive_c = os.path.join(tmp, "drive_c")
            drive_d = os.path.join(tmp, "drive_d")
            profile = os.path.join(drive_c, "Users", "TESTER")
            os.makedirs(profile, exist_ok=True)
            os.makedirs(os.path.join(drive_d, "MSOCache"), exist_ok=True)
            os.makedirs(os.path.join(drive_d, "Program Files", "OldUninstalledApp"), exist_ok=True)
            os.makedirs(os.path.join(drive_d, "3uTools9"), exist_ok=True)
            os.makedirs(os.path.join(drive_d, "Docs", "__pycache__"), exist_ok=True)

            with open(os.path.join(drive_d, "MSOCache", "cab.dat"), "wb") as f:
                f.write(b"mso")
            with open(os.path.join(drive_d, "Program Files", "OldUninstalledApp", "old.dll"), "wb") as f:
                f.write(b"dll")
            with open(os.path.join(drive_d, "3uTools9", "3u.exe"), "wb") as f:
                f.write(b"keep")
            with open(os.path.join(drive_d, "Docs", "keep.docx"), "wb") as f:
                f.write(b"realdoc")
            with open(os.path.join(drive_d, "Docs", "~$keep.docx"), "wb") as f:
                f.write(b"lock")
            with open(os.path.join(drive_d, "Docs", "Thumbs.db"), "wb") as f:
                f.write(b"thumb")
            with open(os.path.join(drive_d, "Docs", "crash.dmp"), "wb") as f:
                f.write(b"dump")
            old_tmp = os.path.join(drive_d, "Docs", "stale.tmp")
            with open(old_tmp, "wb") as f:
                f.write(b"tmp")
            os.utime(old_tmp, (1000, 1000))

            inv = SystemInventory()
            inv.add_name("3uTools")
            scanner = CleanScanner(
                user_profile=profile,
                system_drive=drive_c + os.sep,
                drives=[drive_c + os.sep, drive_d + os.sep],
                inventory=inv,
            )
            items = scanner.scan()
            by_path = {os.path.normpath(it.path): it for it in items}

            self.assertIn(os.path.normpath(os.path.join(drive_d, "MSOCache")), by_path)
            self.assertIn(os.path.normpath(os.path.join(drive_d, "Docs", "__pycache__")), by_path)
            self.assertIn(os.path.normpath(os.path.join(drive_d, "Docs", "~$keep.docx")), by_path)
            self.assertIn(os.path.normpath(os.path.join(drive_d, "Docs", "Thumbs.db")), by_path)
            self.assertIn(os.path.normpath(os.path.join(drive_d, "Docs", "crash.dmp")), by_path)
            self.assertIn(os.path.normpath(old_tmp), by_path)

            orphan = by_path[os.path.normpath(os.path.join(drive_d, "Program Files", "OldUninstalledApp"))]
            self.assertEqual(orphan.category, CATEGORY_ORPHAN)
            self.assertEqual(orphan.risk, RISK_REVIEW)
            self.assertFalse(orphan.checked)

            # Personal files and installed app folders must NEVER be flagged
            self.assertNotIn(os.path.normpath(os.path.join(drive_d, "Docs", "keep.docx")), by_path)
            self.assertNotIn(os.path.normpath(os.path.join(drive_d, "3uTools9")), by_path)

    def test_app_name_and_assets_exist(self) -> None:
        self.assertEqual(APP_NAME, "clean by haidang")
        for fname in (
            "hello_kitty.ico",
            "hello_kitty.png",
            "kitty_header.png",
            "kitty_wave.png",
            "kitty_happy.png",
            "kitty_startup.wav",
            "kitty_success.wav",
        ):
            self.assertTrue(os.path.isfile(resource_path(os.path.join("assets", fname))), fname)

    def test_sound_assets_valid_and_player_respects_mute(self) -> None:
        for wav_name in ("kitty_startup.wav", "kitty_success.wav"):
            with wave.open(resource_path(os.path.join("assets", wav_name)), "rb") as wf:
                self.assertGreater(wf.getnframes(), 1000)

        muted = SoundPlayer(enabled=False)
        self.assertFalse(muted.play("kitty_startup.wav"))

        with patch("clean_scan.sound.SoundPlayer._mci_play_sync", return_value=True) as mock_mci:
            player = SoundPlayer(enabled=True)
            self.assertTrue(player.play("kitty_startup.wav"))
            self.assertTrue(player.play("kitty_success.wav"))
            import time
            time.sleep(0.05)
            self.assertEqual(mock_mci.call_count, 2)

    def test_main_uses_unified_ui_with_sound(self) -> None:
        from clean_scan.ui import CleanScanApp
        with patch("clean_scan.sound.SoundPlayer.play", return_value=True) as mock_play:
            app = CleanScanApp("main.py", show_splash=True)
            t_end = __import__("time").time() + 0.35
            while __import__("time").time() < t_end:
                app.root.update()
                __import__("time").sleep(0.02)
            app.root.destroy()
            mock_play.assert_any_call("kitty_startup.wav")

    def test_send_children_only_keeps_parent_directory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            temp_dir = os.path.join(tmp, "Temp")
            os.makedirs(temp_dir)
            f1 = os.path.join(temp_dir, "a.tmp")
            f2 = os.path.join(temp_dir, "b.tmp")
            with open(f1, "wb") as fp:
                fp.write(b"12345")
            with open(f2, "wb") as fp:
                fp.write(b"67890")

            def fake_recycle(path: str):
                if path.endswith("a.tmp"):
                    os.remove(path)
                    return True, 0
                return False, 32

            with patch("clean_scan.recycle_bin._sh_recycle_single", side_effect=fake_recycle):
                res = send_path_to_recycle_bin(temp_dir, children_only=True)

            self.assertTrue(os.path.isdir(temp_dir))
            self.assertEqual(res["recycled_count"], 1)
            self.assertEqual(res["recycled_bytes"], 5)
            self.assertEqual(res["skipped_count"], 1)
            self.assertEqual(res["skipped_bytes"], 5)


if __name__ == "__main__":
    unittest.main()
