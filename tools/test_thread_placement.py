"""Thread placement (patches/99l-Thread-placement-on-PCs-with-2-to-5-cores.patch): builds tools/thread_placement_test.cpp
against the plan header the patch adds and runs it (mocked processor layouts of players' PCs, the 7950X stand-ins,
hybrid laptops, big desktops, 4,000 random layouts), and checks what the patch touches. Needs MSVC (like
test_pad_bindings.py); no game, no window."""
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "logs/thread-placement-tests"
PATCH = ROOT / "patches/99l-Thread-placement-on-PCs-with-2-to-5-cores.patch"
HEADER = "ps2xRuntime/include/runtime/ps2_thread_placement.h"


def added_file(patch_text, name):
    """The text of a file a patch creates ('+' lines of its hunk)."""
    marker = "+++ b/" + name
    start = patch_text.index(marker)
    lines = patch_text[start:].splitlines()[2:]      # skip the +++ line and the @@ line
    out = []
    for line in lines:
        if line.startswith("diff --git"):
            break
        if line.startswith("+"):
            out.append(line[1:])
    return "\n".join(out) + "\n"


class ThreadPlacementPatch(unittest.TestCase):
    def test_patch_touches_only_the_thread_start_sites(self):
        text = PATCH.read_text(encoding="utf-8")
        files = set(re.findall(r"^diff --git a/(\S+) b/", text, re.M))
        self.assertEqual(files, {
            "ps2xRuntime/CMakeLists.txt", "ps2xRuntime/include/runtime/ps2_thread_placement.h",
            "ps2xRuntime/include/runtime/ps2_thread_placement_api.h", "ps2xRuntime/src/lib/gs/gs_threaded_backend.cpp",
            "ps2xRuntime/src/lib/ps2_runtime.cpp", "ps2xRuntime/src/lib/ps2_thread_placement.cpp",
            "ps2xRuntime/src/lib/ps2_vu1_async.cpp"})
        self.assertNotIn("\r", text)
        # Each of the four hot threads applies the plan right after naming itself.
        for name, role in (("GameThread", "kGameThread"), ("VU1Worker", "kVu1Worker"), ("GSFrontWorker", "kGsFrontWorker")):
            self.assertRegex(text, r'SetCurrentThreadName\("%s"\);\n\+\s+ps2_thread_placement::applyToCurrentThread\('
                                   r'ps2_thread_placement::%s\);' % (name, role))
        self.assertRegex(text, r"Level::AboveNormal\);\n\+\s+ps2_thread_placement::applyToCurrentThread\("
                               r"ps2_thread_placement::kGsThread\);")
        # The switch is documented where players and the log read it.
        self.assertIn("TEKKEN4_THREAD_PLACE=0", text)
        # Host scheduling only: the patch must not touch guest state code.
        self.assertIn("no guest state is read or written", text)

    def test_role_numbers_match(self):
        text = PATCH.read_text(encoding="utf-8")
        api = added_file(text, "ps2xRuntime/include/runtime/ps2_thread_placement_api.h")
        plan = added_file(text, HEADER)
        nums = dict(re.findall(r"(k\w+) = (\d)", api))
        self.assertEqual(nums, {"kGameThread": "0", "kVu1Worker": "1", "kGsThread": "2", "kGsFrontWorker": "3"})
        for role, n in (("Game", 0), ("Vu1", 1), ("GsRender", 2), ("GsFront", 3)):
            self.assertRegex(plan, r"\b%s = %d," % (role, n))

    def test_header_builds_and_passes(self):
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / (
            "Microsoft Visual Studio/Installer/vswhere.exe")
        if not vswhere.exists():
            self.skipTest("MSVC discovery tool missing")
        install = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                  "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                  "installationPath"], capture_output=True, text=True).stdout.strip()
        if not install:
            self.skipTest("MSVC C++ tools missing")
        include = BUILD / "include/runtime"
        include.mkdir(parents=True, exist_ok=True)
        (include / "ps2_thread_placement.h").write_text(added_file(PATCH.read_text(encoding="utf-8"), HEADER),
                                                        encoding="utf-8", newline="\n")
        script = BUILD / "build.cmd"
        script.write_text('@echo off\ncd /d "%s"\ncall "%s" >nul 2>nul || exit /b 1\n'
                          'cl /nologo /std:c++17 /EHsc /W4 /WX /O1 /I"%s" "%s" /Fe"%s" /Fo"%s"\n'
                          % (BUILD, Path(install) / "VC/Auxiliary/Build/vcvars64.bat", BUILD / "include",
                             ROOT / "tools/thread_placement_test.cpp", BUILD / "thread_placement_test.exe",
                             BUILD / "thread_placement_test.obj"), encoding="ascii")
        result = subprocess.run(["cmd", "/c", str(script)], cwd=BUILD, capture_output=True, text=True)
        (BUILD / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(BUILD / "thread_placement_test.exe")], cwd=BUILD, capture_output=True, text=True,
                                timeout=120)
        (BUILD / "result.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all passed", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
