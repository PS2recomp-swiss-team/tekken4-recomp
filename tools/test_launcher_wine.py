"""Wine / Proton (Linux, Steam Deck; docs/LINUX_STEAM_DECK.md): the build and Play by IP are plain Python, so the
launcher refuses neither there, asks no PowerShell and starts none. Mocked: no process is started.

python -B -m unittest discover -s tools -p test_launcher_wine.py -v
"""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("t4core_wine_tests", ROOT / "launcher" / "t4core.py")
core = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)


class Fn:
    def __init__(self, ret):
        self.ret = ret

    def __call__(self):
        return self.ret


class WineNtdll:
    wine_get_version = Fn(b"10.0")


class WindowsNtdll:
    pass


def never(*_a, **_k):
    raise AssertionError("a process was started")


class Detect(unittest.TestCase):
    def test_stand_ins(self):
        self.assertEqual(core.wine_version(WineNtdll()), "Wine 10.0")
        self.assertIsNone(core.wine_version(WindowsNtdll()))

    @unittest.skipUnless(os.name == "nt", "Windows")
    def test_this_pc_is_windows(self):
        self.assertIsNone(core.wine_version())


class NoPowerShell(unittest.TestCase):
    """Wine without a working PowerShell: every process start is an error here."""

    def setUp(self):
        for target, name in ((core, "wine_version"), (core.subprocess, "run"), (core.subprocess, "Popen")):
            patcher = patch.object(target, name, never if target is core.subprocess else Fn("Wine 10.0"))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_gate_is_gone(self):
        for name in ("powershell_problem", "NO_POWERSHELL", "POWERSHELL_PROBE"):
            self.assertFalse(hasattr(core, name), name)
        for path in sorted((ROOT / "launcher").glob("*.py*")):
            text = path.read_text(encoding="utf-8").lower()
            for word in ("powershell.exe", "pwsh", "powershell_problem"):
                self.assertNotIn(word, text, "%s: %s" % (path.name, word))
        for name in ("languages.json", "dialog_languages.json"):
            self.assertNotIn("PowerShell", (ROOT / "launcher" / name).read_text(encoding="utf-8"), name)

    def test_play_by_ip_is_not_refused(self):
        with patch.object(core, "play_problems", return_value=["not built"]):
            with self.assertRaises(ValueError) as e:      # straight on to the usual checks
                core.online_command({}, "host")
            self.assertEqual(str(e.exception), "not built")
        with tempfile.TemporaryDirectory() as tmp:
            runtime = os.path.join(tmp, "src", "out", "runtime", "ps2xRuntime", "ps2EntryRunner.exe")
            os.makedirs(os.path.dirname(runtime))
            for name in (runtime, os.path.join(os.path.dirname(runtime), "t4net_build.json")):
                open(name, "w").close()
            with patch.object(core, "find_runtime", return_value=(runtime, "settings")), \
                    patch.object(core, "play_problems", return_value=[]), \
                    patch.object(core, "effective_iso", return_value="game.iso"), \
                    patch.object(core, "iso_disc_id", return_value=None):
                for role, peer in (("host", ""), ("join", "203.0.113.5")):
                    command = core.online_command({}, role, peer)
                    self.assertTrue(command[3].endswith("net_play.py"), command)
                    self.assertFalse(any("powershell" in arg.lower() or arg.lower().endswith(".ps1")
                                         for arg in command), command)

    def test_the_build_is_not_refused(self):
        command = core.build_command("game.iso")
        self.assertTrue(command[3].endswith("build_game.py"), command)
        self.assertFalse(any("powershell" in arg.lower() or arg.lower().endswith(".ps1") for arg in command))
        with patch.object(core, "bundled_toolchain", return_value=True), \
                patch.object(core, "prebuilt_release", return_value=False), \
                patch.object(core, "sysroot_ready", return_value=False):
            rows = core.check_prereqs()
        self.assertTrue(rows)
        for row in rows:
            self.assertNotIn("powershell", (row["id"] + row["name"] + row["fix"]).lower(), row)


if __name__ == "__main__":
    unittest.main()
