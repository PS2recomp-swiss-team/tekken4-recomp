"""PlayStation pads read as HID (patches/99c-ps2xRuntime-playstation-hid-pads.patch): builds tools/ps2_hid_pad_test.cpp
against the header the patch adds (every USB and Bluetooth report mode of a DualShock 4 / DualSense / Edge, CRC, the
XInput-shaped result) and runs it, and checks what the patch must never do: write to a pad. Needs MSVC for the build part;
no game, no window, no pad."""
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "logs/ps2-hid-pad-tests"
PATCH = ROOT / "patches/99c-ps2xRuntime-playstation-hid-pads.patch"
HEADER = "ps2xRuntime/include/runtime/ps2_hid_pad.h"


def added_lines(patch_text, name=None):
    """'+' lines of the patch (of one file when given), without the +++ line."""
    out, cur = [], None
    for line in patch_text.splitlines():
        if line.startswith("diff --git"):
            cur = line.split(" b/")[-1]
        elif line.startswith("+") and not line.startswith("+++") and (name is None or cur == name):
            out.append(line[1:])
    return out


class HidPadPatch(unittest.TestCase):
    def test_patch_touches_only_the_host_pad(self):
        text = PATCH.read_text(encoding="utf-8")
        files = set(re.findall(r"^diff --git a/(\S+) b/", text, re.M))
        self.assertEqual(files, {HEADER, "ps2xRuntime/src/lib/ps2_host_pad.cpp"})
        self.assertNotIn("\r", text)

    def test_patch_sorts_after_the_bindings_patch(self):
        self.assertGreater(PATCH.name, "99-ps2xRuntime-pad-bindings.patch")

    def test_nothing_is_ever_sent_to_a_pad(self):
        # An output or feature report (or just reading the calibration feature report) switches a Bluetooth pad's mode.
        code = "\n".join(added_lines(PATCH.read_text(encoding="utf-8")))
        code = re.sub(r"//[^\n]*", "", code)
        for call in ("WriteFile", "HidD_SetFeature", "HidD_GetFeature", "HidD_SetOutputReport", "HidD_GetInputReport",
                     "HidD_GetIndexedString", "DeviceIoControl", "GENERIC_WRITE"):
            self.assertNotIn(call, code, call)
        self.assertIn("GENERIC_READ", code)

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
        (include / "ps2_hid_pad.h").write_text("\n".join(added_lines(PATCH.read_text(encoding="utf-8"), HEADER)) + "\n",
                                               encoding="utf-8", newline="\n")
        script = BUILD / "build.cmd"
        script.write_text('@echo off\ncall "%s" >nul || exit /b 1\n'
                          'cl /nologo /std:c++17 /EHsc /W4 /WX /D_CRT_SECURE_NO_WARNINGS /O1 /I"%s" "%s" /Fe"%s" /Fo"%s"\n'
                          % (Path(install) / "VC/Auxiliary/Build/vcvars64.bat", BUILD / "include",
                             ROOT / "tools/ps2_hid_pad_test.cpp", BUILD / "ps2_hid_pad_test.exe",
                             BUILD / "ps2_hid_pad_test.obj"), encoding="ascii")
        result = subprocess.run(["cmd", "/c", str(script)], cwd=BUILD, capture_output=True, text=True)
        (BUILD / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(BUILD / "ps2_hid_pad_test.exe")], cwd=BUILD, capture_output=True, text=True,
                                timeout=120)
        (BUILD / "result.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all passed", result.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
