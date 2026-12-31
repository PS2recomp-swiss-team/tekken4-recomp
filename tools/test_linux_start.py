# SPDX-License-Identifier: MIT
"""The start on Linux: play-on-linux.sh of this game and what the launcher does under Proton."""
import ctypes
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools" / "linux"), str(ROOT / "launcher"), str(ROOT / "online")]
import play_on_linux  # noqa: E402
import t4core as core  # noqa: E402
from t4lobby import i18n  # noqa: E402


class Script(unittest.TestCase):
    def test_it_starts_this_launcher(self):
        text = play_on_linux.text("t4")
        self.assertNotIn(b"\r", text)
        for line in ("TITLE='Tekken 4 Online'", "PROGRAM='python/pythonw.exe'", "NEEDS='opengl'", "OPENED='linux-opened'",
                     "ARGUMENTS=('-I' '@/launcher/t4_launcher.pyw')", "RECOVER_IF='.t4-update/plan.json'"):
            self.assertIn("\n" + line + "\n", text.decode())

    def test_the_zip_entry_can_be_run(self):
        entry = play_on_linux.zip_entry(zipfile.ZipInfo("T/" + play_on_linux.NAME))
        self.assertEqual((entry.create_system, entry.external_attr >> 16), (3, 0o100755))


class Launcher(unittest.TestCase):
    def start(self, root, wine="Wine 11.0", fonts=None):
        calls = []
        with patch.object(core, "wine_version", lambda: wine), patch.object(core, "wine_fonts", side_effect=fonts):
            done = core.linux_start(root, run=lambda command, **kw: calls.append((command, kw["cwd"])))
        return done, calls

    def test_mark_and_execute_bit(self):
        self.assertIsInstance(core.ROOT, str)           # what the launcher hands over: not a Path
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.start(root), (True, []))
            self.assertTrue(os.path.isfile(os.path.join(root, "logs", "launcher", "linux-opened")))
            Path(root, play_on_linux.NAME).write_bytes(b"")
            done, calls = self.start(root, fonts=OSError("registry"))
            self.assertEqual((done, len(calls), calls[0][1]), (True, 1, root))
            self.assertEqual(calls[0][0][-3:], ["/bin/chmod", "755", play_on_linux.NAME])

    def test_the_linux_name_is_wines_answer(self):
        kept, asked = ctypes.create_string_buffer("/home/pläyer/x y.sh".encode()), []

        def ask(path):
            asked.append(path)
            return ctypes.addressof(kept) if path.endswith(".sh") else None
        kernel = Mock(wine_get_unix_file_name=Mock(side_effect=ask))
        self.assertEqual(core.linux_path(os.path.join("here", "x y.sh"), kernel), "/home/pläyer/x y.sh")
        self.assertEqual(asked, [os.path.abspath(os.path.join("here", "x y.sh"))])
        self.assertIsNone(core.linux_path("nothing", kernel))
        self.assertIsNone(core.linux_path("x.sh", object()), "Windows has no such function")

    def test_nothing_on_windows_and_no_stop_in_a_folder_that_cannot_be_written(self):
        with tempfile.TemporaryDirectory() as root:
            self.assertEqual(self.start(root, wine=None), (False, []))
            self.assertEqual(os.listdir(root), [])
            Path(root, "logs").write_bytes(b"")          # no folder can be made there
            self.assertEqual(self.start(root), (True, []))

    def test_arial_stands_in_for_segoe_ui(self):
        with patch.object(i18n, "under_wine", lambda: True):
            self.assertEqual(i18n.ui_family(), "Arial")


if __name__ == "__main__":
    unittest.main()
