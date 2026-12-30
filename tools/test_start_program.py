"""`Tekken 4 Online.exe` for real: Python's own pythonw.exe with Start/ beside it, in a folder made here.

No window reaches the player's screen: a test that waits for the message box runs on a desktop of its own.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import time
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "launcher")]
import package_release as pr
import updater

PYTHON = Path(sys.base_prefix)
# Stands for the launcher and for the updater: says how it was started.
WITNESS = """import json, os, sys
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "started.tmp")
with open(out, "w", encoding="utf-8") as f:
    json.dump(dict(exe=sys.executable, argv=sys.argv, cwd=os.getcwd(), isolated=sys.flags.isolated,
                   no_bytecode=sys.flags.dont_write_bytecode, path=sys.path), f)
os.replace(out, out[:-3] + "json")
"""


def small_python(target):
    """The parts of a private Python that a stand-in script needs."""
    for name in ("pythonw.exe", "python312.dll", "vcruntime140.dll", "DLLs/_ctypes.pyd", "DLLs/libffi-8.dll"):
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(PYTHON / name, target / name)
    for folder in ("", "encodings", "ctypes", "json", "collections", "re", "importlib"):
        (target / "Lib" / folder).mkdir(parents=True, exist_ok=True)
        for path in (PYTHON / "Lib" / folder).glob("*.py"):
            shutil.copyfile(path, target / "Lib" / folder / path.name)
    (target / "python312._pth").write_text(".\nLib\nDLLs\n", encoding="ascii")


def make_package(top, version="0.1.8"):
    small_python(top / "python")
    pr.add_starter(top)
    (top / "launcher").mkdir()
    (top / "launcher/t4_launcher.pyw").write_text(WITNESS, encoding="utf-8")
    for name in updater.REQUIRED:
        if not (top / name).exists():
            (top / name).parent.mkdir(parents=True, exist_ok=True)
            (top / name).write_bytes(b"")
    (top / "release.json").write_text(json.dumps(dict(package="standalone", version=version)), encoding="utf-8")


def started(path, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            path.unlink()
            return data
        time.sleep(.02)
    raise AssertionError("not started: " + str(path))


class HiddenDesktop:
    """Runs one program on a desktop nobody sees and reads its message box."""

    def __init__(self):
        self.user = ctypes.WinDLL("user32", use_last_error=True)
        self.kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        self.user.CreateDesktopW.restype = wintypes.HANDLE
        self.name = "t4start%d" % os.getpid()
        self.desktop = self.user.CreateDesktopW(self.name, None, None, 0, 0x10000000, None)
        if not self.desktop:
            raise unittest.SkipTest("no second desktop in this session")

    def close(self):
        self.user.CloseDesktop(wintypes.HANDLE(self.desktop))

    def run(self, program, cwd, seconds=20):
        """(exit code, texts of the message box)"""
        class Startup(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("reserved", wintypes.LPWSTR), ("desktop", wintypes.LPWSTR),
                        ("title", wintypes.LPWSTR), ("numbers", wintypes.DWORD * 8), ("show", wintypes.WORD),
                        ("cb2", wintypes.WORD), ("reserved2", ctypes.c_void_p), ("handles", wintypes.HANDLE * 3)]

        class Process(ctypes.Structure):
            _fields_ = [("process", wintypes.HANDLE), ("thread", wintypes.HANDLE), ("pid", wintypes.DWORD), ("tid", wintypes.DWORD)]
        info, proc, texts = Startup(cb=ctypes.sizeof(Startup), desktop=self.name), Process(), []
        if not self.kernel.CreateProcessW(str(program), None, None, None, False, 0, None, str(cwd),
                                          ctypes.byref(info), ctypes.byref(proc)):
            raise ctypes.WinError(ctypes.get_last_error())
        callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def text(window):
            buffer = ctypes.create_unicode_buffer(1000)
            self.user.SendMessageTimeoutW(wintypes.HWND(window), 13, ctypes.c_size_t(1000), buffer, 2, 2000, None)  # WM_GETTEXT
            return buffer.value

        def visit(window, _):
            name = ctypes.create_unicode_buffer(100)
            self.user.GetClassNameW(wintypes.HWND(window), name, 100)
            if name.value == "#32770" and self.user.IsWindowVisible(wintypes.HWND(window)):
                texts.append(text(window))
                child = callback(lambda w, _: texts.append(text(w)) or True)
                self.user.EnumChildWindows(wintypes.HWND(window), child, 0)
                self.user.PostMessageW(wintypes.HWND(window), 0x10, 0, 0)       # WM_CLOSE
                return False
            return True
        code, end, visitor = wintypes.DWORD(259), time.monotonic() + seconds, callback(visit)
        while code.value == 259 and time.monotonic() < end:
            if not texts:
                self.user.EnumDesktopWindows(wintypes.HANDLE(self.desktop), visitor, 0)
            time.sleep(.05)
            self.kernel.GetExitCodeProcess(proc.process, ctypes.byref(code))
        if code.value == 259:
            self.kernel.TerminateProcess(proc.process, 99)
        self.kernel.CloseHandle(proc.thread)
        self.kernel.CloseHandle(proc.process)
        return code.value, texts


@unittest.skipUnless(os.name == "nt" and (PYTHON / "python312.dll").is_file() and (PYTHON / "pythonw.exe").is_file(),
                     "needs Windows and a full Python 3.12")
class StartProgram(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if pr.digest(PYTHON / "pythonw.exe") != pr.STARTER_SHA256:
            pin = mock.patch.object(pr, "STARTER_SHA256", pr.digest(PYTHON / "pythonw.exe"))
            pin.start()
            cls.addClassCleanup(pin.stop)
        temp = tempfile.TemporaryDirectory(prefix="Spieler ä 1% ")
        cls.addClassCleanup(temp.cleanup)
        cls.base = Path(temp.name).resolve()
        cls.top = cls.base / "Tekken 4"
        cls.top.mkdir()
        make_package(cls.top)
        cls.desktop = HiddenDesktop()
        cls.addClassCleanup(cls.desktop.close)
        cls.exe = cls.top / pr.STARTER
        cls.other = cls.base / "somewhere else"
        cls.other.mkdir()

    def files(self):
        return {p.relative_to(self.top).as_posix() for p in self.top.rglob("*") if not p.is_relative_to(self.top / "python")}

    def click(self, exe=None):
        self.assertEqual(self.desktop.run(exe or self.exe, self.other), (0, []))

    def test_the_program_is_the_private_pythonw(self):
        self.assertEqual(self.exe.read_bytes(), (self.top / "python/pythonw.exe").read_bytes())
        pr.check_starter(self.top)
        for name in pr.START_FILES:
            pr.scan_name(name, 1)
            with self.subTest(name=name):
                data = (self.top / name).read_bytes()
                try:
                    if name == pr.START_ZIP:
                        with zipfile.ZipFile(self.top / name, "a") as z:
                            z.writestr("more.py", b"")
                    else:
                        (self.top / name).write_bytes(data + b"x")
                    with self.assertRaises((ValueError, zipfile.BadZipFile)):
                        pr.check_starter(self.top)
                finally:
                    (self.top / name).write_bytes(data)
        for name in ("Start/more.dll", "more/PYTHON312.dll", "PYTHON313.dll", "Start/start.exe"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                pr.scan_name(name, 1)
        with self.assertRaises(ValueError):
            pr.scan_layout(["Start/extra.py"])

    def test_opens_the_launcher(self):
        before = self.files()
        self.click()
        seen = started(self.top / "launcher/started.json")
        self.assertEqual(Path(seen["exe"]), self.top / "python/pythonw.exe")
        self.assertEqual(seen["argv"], [str(self.top / "launcher/t4_launcher.pyw")])
        self.assertEqual(Path(seen["cwd"]), self.top)
        self.assertEqual(seen["isolated"], 1)
        self.assertEqual(self.files(), before)          # no __pycache__, nothing else left

    def test_other_python_settings_do_not_reach_it(self):
        bad = self.base / "bad"
        bad.mkdir()
        for name in ("sitecustomize.py", "usercustomize.py", "encodings.py", "startup.py", "ctypes.py"):
            (bad / name).write_text(f"open({str(self.base / 'hijacked')!r}, 'w').close()\n", encoding="utf-8")
        (bad / "python312._pth").write_text("nowhere", encoding="ascii")
        env = dict(PYTHONHOME=str(bad), PYTHONPATH=str(bad), PYTHONSTARTUP=str(bad / "startup.py"),
                   PYTHONUSERBASE=str(bad), PYTHONINSPECT="1", PYTHONVERBOSE="1", PYTHONEXECUTABLE=str(bad / "python.exe"))
        before = self.files()
        with mock.patch.dict(os.environ, env):
            self.click()
        seen = started(self.top / "launcher/started.json")
        self.assertEqual(seen["isolated"], 1)
        self.assertFalse([p for p in seen["path"] if "bad" in Path(p).parts])
        self.assertFalse((self.base / "hijacked").exists())
        self.assertEqual(self.files(), before)

    def test_unfinished_update_comes_first(self):
        work = self.top / ".t4-update"
        self.addCleanup(shutil.rmtree, work)
        small_python(work / "python")
        (work / "updater.py").write_text(WITNESS, encoding="utf-8")
        (work / "plan.json").write_text("[]")
        self.click()
        seen = started(work / "started.json")
        self.assertEqual(Path(seen["exe"]), work / "python/pythonw.exe")
        self.assertEqual(seen["argv"], [str(work / "updater.py"), "--recover"])
        self.assertEqual((seen["isolated"], seen["no_bytecode"]), (1, 1))
        self.assertEqual(Path(seen["cwd"]), self.top)
        self.assertFalse((self.top / "launcher/started.json").exists())

    def test_missing_parts_show_the_message(self):
        text = ["Tekken 4 Online", "Could not start Tekken 4 Online.\nExtract the complete zip to a folder you can write to."]
        for name in ("launcher", "launcher/t4_launcher.pyw", "python", "python/pythonw.exe"):
            with self.subTest(missing=name):
                away = self.base / "away"
                os.replace(self.top / name, away)
                try:
                    code, texts = self.desktop.run(self.exe, self.other)
                finally:
                    os.replace(away, self.top / name)
                self.assertEqual(code, 1)
                self.assertEqual(texts[0], text[0])
                self.assertIn(text[1], texts)
        plan = self.top / ".t4-update/plan.json"        # an unfinished update without its recovery copy
        plan.parent.mkdir()
        self.addCleanup(shutil.rmtree, plan.parent)
        plan.write_text("[]")
        code, texts = self.desktop.run(self.exe, self.other)
        self.assertEqual((code, texts[0]), (1, text[0]))
        self.assertFalse((self.top / "launcher/started.json").exists())

    def test_a_double_click_works_at_every_step_of_an_interrupted_update(self):
        """An older version has none of the new files, and its updater moves the names in its own order."""
        root = self.base / "player"
        shutil.copytree(self.top, root)
        for name in (*pr.START_COPIES, pr.START_PTH):
            (root / name).unlink()
        shutil.rmtree(root / "Start")
        (root / pr.STARTER).write_bytes(b"old start program")
        (root / "release.json").write_text(json.dumps(dict(package="standalone", version="0.1.7")))
        work = root / updater.WORK
        shutil.copytree(self.top, work / "new")
        shutil.copytree(root / "python", work / "python")
        (work / "updater.py").write_text(WITNESS, encoding="utf-8")
        new_exe, steps, replace = (root / pr.STARTER), [], os.replace

        def step(src, dst):
            replace(src, dst)
            if new_exe.read_bytes() == b"old start program":
                return
            # The one library that sorts behind the exe is part of Windows on nearly every PC.
            steps.append(Path(dst).name)
            self.click(new_exe)
            self.assertEqual(started(work / "started.json")["argv"][1], "--recover")
        with mock.patch.object(updater.os, "replace", step), mock.patch.dict(os.environ, RECOMPLAUNCHER=""):
            updater.swap(root, "0.1.8")
        self.assertEqual(steps[0], pr.STARTER)
        self.assertGreater(len(steps), 5)
        self.assertTrue(updater.recover(root))
        self.assertEqual(new_exe.read_bytes(), b"old start program")
        self.assertFalse((root / "Start").exists() or (root / pr.START_PTH).exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
