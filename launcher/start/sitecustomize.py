"""What `Tekken 4 Online.exe` does.

`Tekken 4 Online.exe` is Python's own signed pythonw.exe (byte for byte python/pythonw.exe), only under another
name. `PYTHON312._pth` beside it names its only search path, Start, and switches on the isolated mode: PYTHON*
variables and the player's own Python files do not reach it. Python then imports this file by itself. It opens the
launcher with the private Python in the folder python and ends at once.

The release keeps this file in Start/start.zip, with the few files of Python's library that are needed here
(tools/package_release.py, add_starter). So it can also speak when the folder python is missing, and Python writes no
__pycache__ (it never does for a zip).
"""
import os

TITLE = "Tekken 4 Online"
MESSAGE = ("Could not start Tekken 4 Online.\n"
           "Extract the complete zip to a folder you can write to.")


def command(top):
    """The program and its arguments. An interrupted update is finished or undone first (launcher/updater.py)."""
    work = os.path.join(top, ".t4-update")
    if os.path.exists(os.path.join(work, "plan.json")):
        return [os.path.join(work, "python", "pythonw.exe"), "-I", "-B", os.path.join(work, "updater.py"), "--recover"]
    return [os.path.join(top, "python", "pythonw.exe"), "-I", os.path.join(top, "launcher", "t4_launcher.pyw")]


def start(top):
    args = command(top)
    for path in args:
        # Full paths only: another Python on this PC is never used.
        if os.path.isabs(path) and not os.path.isfile(path):
            raise FileNotFoundError(path)
    import _winapi
    line = " ".join('"%s"' % arg for arg in args)       # a Windows path has no quotation mark
    pid = _winapi.CreateProcess(args[0], line, None, None, False, 0, None, top, None)[2]
    try:
        import ctypes
        # The player's double click belongs to this process: let the launcher window come to the front.
        ctypes.windll.user32.AllowSetForegroundWindow(pid)
    except Exception:
        pass                                            # the launcher runs already


def main():
    try:
        # <folder>/Start/start.zip/sitecustomize.py. Not sys.executable: PYTHONEXECUTABLE can change that one.
        start(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    except BaseException:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, MESSAGE, TITLE, 0x10)        # MB_ICONERROR
        finally:
            os._exit(1)
    os._exit(0)                                         # never on to Python's own prompt


main()
