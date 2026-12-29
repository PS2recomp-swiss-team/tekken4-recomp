"""Exercise actual Tk pages in a disposable profile. No lobby or game required.

Run with the release interpreter. --shots DIR saves PrintWindow PNGs at 100% and
150%. The other scales and the minimum geometry are checked without taking PNGs.
"""
import argparse
import ctypes
import importlib.machinery
import importlib.util
import os
import shutil
from pathlib import Path
import sys
import subprocess
import tempfile
import tkinter as tk
import traceback
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
SHOTS = None
PAGES = ("build", "play", "settings", "online")
DIALOGS = {"controls": "open_controls", "check": "check_problem", "report": "report_problem", "ip": "open_ip"}


def load(root=ROOT):
    loader = importlib.machinery.SourceFileLoader("window", str(root / "launcher/t4_launcher.pyw"))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    window = importlib.util.module_from_spec(spec)
    loader.exec_module(window)
    return window


def descendants(parent):
    for child in parent.winfo_children():
        if child.winfo_ismapped() and not isinstance(child, tk.Toplevel):
            yield child
            yield from descendants(child)


def clipped(frame):
    """Check actual rendered geometry. A scrollable card may be below the fold."""
    for child in descendants(frame):
        if child.winfo_class() not in ("TLabel", "TButton", "TCheckbutton", "TRadiobutton", "Button"):
            continue
        text = str(child.cget("text"))
        if not text.strip():
            continue
        if child.winfo_reqwidth() > child.winfo_width() + 2 or child.winfo_reqheight() > child.winfo_height() + 2:
            yield (text[:70], child.winfo_reqwidth(), child.winfo_width(),
                   child.winfo_reqheight(), child.winfo_height())


def capture(core, top, tag, name):
    if SHOTS and tag.endswith(("-100", "-150")):
        SHOTS.mkdir(exist_ok=True, parents=True)
        path = SHOTS / f"{tag}-{name}.png"
        hwnd = ctypes.windll.user32.GetParent(top.winfo_id()) or top.winfo_id()
        core.capture_window(hwnd, str(path))


def dismiss_timers(root):
    # This test makes several successive interpreters in one process. Tcl's
    # after scripts must not refer to objects from an earlier interpreter.
    for timer in root.tk.splitlist(root.tk.call("after", "info")):
        root.tk.call("after", "cancel", timer)


def managed_probe(folder):
    install = folder / "install"
    managed = folder / "data"
    # A temp folder inside the checkout is inside core.ROOT unless we load
    # from the disposable installation. Keep the audited outside path a sibling.
    sys.path.insert(0, str(ROOT / "tools"))
    from package_release import LAUNCHER_FILES, ONLINE_FILES
    for directory, names in (("launcher", LAUNCHER_FILES), ("online", ONLINE_FILES)):
        for name in names:
            path = install / directory / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / directory / name, path)
    managed.mkdir()
    os.environ.update(RECOMPLAUNCHER="1", RECOMPLAUNCHER_DATA=str(managed), T5_FW_CHECK="0",
                      T5_PAD_NAV="0", T5_NOTIFY="0", T5_PORTMAP="0", TEKKEN4_LOBBY_SERVER="127.0.0.1:9")
    for key in ("APPDATA", "LOCALAPPDATA", "T5_ONLINE_DIR", "TEKKEN4_ONLINE_DIR", "USERPROFILE",
                "HOME", "OPENRECOMP_HOME", "TEMP", "TMP"):
        os.environ[key] = str(folder / "outside")
    writes = []

    def guard(event, args):
        if event.startswith("socket.") and event in ("socket.connect", "socket.sendto", "socket.getaddrinfo"):
            raise OSError("offline")
        if event == "open" and (not args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR)):
            return
        if event in ("open", "os.mkdir", "os.rename", "os.remove", "os.rmdir"):
            for value in args[:2 if event == "os.rename" else 1]:
                if isinstance(value, (str, bytes)):
                    path = Path(os.fsdecode(value)).resolve()
                    if not (path.is_relative_to(install) or path.is_relative_to(managed)):
                        writes.append(str(path))
                        raise PermissionError(path)

    sys.addaudithook(guard)
    win = load(install)
    core = win.core
    assert Path(core.ROOT) == install
    core.weak_pc = lambda: False
    core.scan_isos = lambda: ([], [])
    core.check_prereqs = lambda: []
    app = win.App()
    app.attributes("-alpha", 0.0)
    app.nb.select(app.tab_online)
    app.update()
    app.save()
    tab = app.online
    tab.pw_var.set("dummy-password")
    tab._remember_session("dummy", "dummy-session")
    win.theme._disk_save()
    assert not win.updater.enabled()
    assert Path(core.SETTINGS_PATH).is_file()
    login = (managed/"online/online.json").read_text(encoding="utf8")
    assert "dummy-session" in login and "dummy-password" not in login
    app.on_close()
    assert not writes, writes
    assert not (folder/"outside").exists()


class Layout(unittest.TestCase):
    def test_managed_writes(self):
        with tempfile.TemporaryDirectory() as folder:
            subprocess.run([sys.executable, "-I", "-B", __file__, "--managed-probe", folder],
                           check=True, timeout=100)


    def test_write_probe(self):
        win = load()
        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            (here/"launcher").mkdir()
            self.assertTrue(win.writable_install(folder))
            self.assertEqual(list(here.rglob("*")), [here/"launcher"])
            with patch.object(win.os, "open", side_effect=PermissionError) as create:
                self.assertFalse(win.writable_install(folder))
                create.assert_called_once()

    def test_cancel_close(self):
        win = load()
        app = Mock()
        page = app._controls_dlg
        page.dirty = True
        self.assertFalse(win.App.confirm_controls(app))
        page.close.assert_called_once()
        page.dirty = False
        app.build_busy = False
        app.game = app.online._lobby_game
        with patch.object(win.messagebox, "askyesno", return_value=False) as confirm:
            win.App.on_close(app)
        confirm.assert_called_once()
        app.game.stop.assert_not_called()
        app.destroy.assert_not_called()

    def test_pages(self):
        with tempfile.TemporaryDirectory() as folder:
            env = dict.fromkeys(("APPDATA", "LOCALAPPDATA", "HOME", "USERPROFILE", "OPENRECOMP_HOME",
                                 "TEKKEN4_ONLINE_DIR", "T5_ONLINE_DIR", "TEMP", "TMP"), folder)
            env.update(TEKKEN4_LOBBY_SERVER="127.0.0.1:9", T5_UI_CACHE=folder, T5_PORTMAP="0", T5_NET_BIND="127.0.0.1",
                       T5_FW_CHECK="0", T5_PAD_NAV="0", T5_NOTIFY="0")
            with patch.dict(os.environ, env), patch("socket.create_connection", side_effect=OSError("offline")):
                window = load()
                window.enable_dpi_awareness()
                for lang in ("en", "de", "es", "fr", "pt-BR", "ja", "ko"):
                    for scale in (1, 1.5, 1.25, 2) if lang in ("en", "de") else (1,):
                        with self.subTest(language=lang, scale=scale):
                            self.pages(window, folder, lang, scale)

    def pages(self, win, folder, lang, scale):
        errors = []
        core = win.core
        settings = dict(core.DEFAULTS, language=lang, controls_hint_shown=True)
        prereqs = [dict(name=n, detail="included", ok=True, fix="") for n in (
            "Python (included)", "clang-cl (included)", "lld-link (included)",
            "Tekken 4 program (included)", "Recompiler (included)")]
        tag = f"{lang}-{round(scale * 100)}"
        with (patch.object(core, "load_settings", return_value=settings),
              patch.object(core, "scan_isos", return_value=([], [])),
              patch.object(core, "prebuilt_release", return_value=True),
              patch.object(core, "STEPS", core.PREBUILT_STEPS),
              patch.object(win.updater, "enabled", return_value=True),
              patch.object(core, "SETTINGS_PATH", str(Path(folder)/"settings.json")),
              patch.object(core, "local_ipv4_addresses", return_value=[]),
              patch.object(core, "check_prereqs", return_value=prereqs),
              patch.object(core, "SAVE_DIR", folder),
              patch.object(win.App, "report_callback_exception", lambda _, *args: errors.append(
                  "".join(traceback.format_exception(*args))))):
            app = win.App(scale=scale)
            try:
                app.attributes("-alpha", 0.0)
                app.geometry("+2400+100")
                app.update()
                self.assertEqual(str(app.tab_build), app.nb.select())
                self.assertEqual(4, len(app.nb.tabs()))
                self.assertEqual([win.t(s) for s in ("Build", "Play offline", "Settings", "Play online")],
                                 [str(app.nb.tab(i, "text")).strip() for i in range(4)])
                for minimum in (False, True):
                    if minimum:
                        app.geometry("%dx%d" % app.minsize())
                    for i, name in enumerate(PAGES):
                        app.nb.select(i)
                        app.update()
                        page = app.nametowidget(app.nb.select())
                        if name == "online":
                            self.assertIsNotNone(app.online, errors)
                            # The T5DR cards debounce Configure by 60 ms. Measure after both
                            # the resize and the resulting scrollbar adjustment have settled.
                            for _ in range(5):
                                complete = tk.BooleanVar(app)
                                app.after(90, lambda: complete.set(True))
                                app.wait_variable(complete)
                                app.update()
                                if app.online.view._wrap_after is None:
                                    break
                        bad = list(clipped(page))
                        if bad:
                            errors.append((name, minimum, bad))
                        if not minimum:
                            capture(core, app, tag, name)
                for name, method in DIALOGS.items():
                    dialog = getattr(app, method)()
                    top = getattr(dialog, "top", dialog)
                    self.assertIsInstance(top, tk.Toplevel, method)
                    top.attributes("-alpha", 0.0)
                    top.geometry("+2400+100")
                    app.update()
                    bad = list(clipped(top))
                    if bad:
                        errors.append((name, bad))
                    capture(core, top, tag, name)
                    top.destroy()
                print(tag, "minimum", app.minsize(), "effective", round(app.tk.call("tk", "scaling")*.75, 2),
                      "errors", errors, flush=True)
                self.assertEqual([], errors)
            finally:
                dismiss_timers(app)
                app.on_close()


if __name__ == "__main__":
    if sys.argv[1:2] == ["--managed-probe"]:
        managed_probe(Path(sys.argv[2]).resolve())
        sys.exit()
    parser = argparse.ArgumentParser()
    parser.add_argument("--shots", type=Path)
    opts, rest = parser.parse_known_args()
    SHOTS = opts.shots
    unittest.main(argv=[sys.argv[0], *rest])

