"""Compile the staging-region code from patch 99q and verify upload border validity.
No game files, window or GPU are needed. Logs stay under build/review/render-tests.
"""
import os
from pathlib import Path
import re
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build/review/render-tests"
PATCH = ROOT / "patches/99q-ps2xRuntime-initialized-staging-borders.patch"


class StagingUpload(unittest.TestCase):
    def test_initialized_regions(self):
        text = PATCH.read_text(encoding="utf-8")
        added = "\n".join(line[1:] for line in text.splitlines()
                          if line.startswith("+") and not line.startswith("+++"))
        helper = re.search(r"    struct StageRegion\n.*?\n    };", added, re.S)
        self.assertIsNotNone(helper)
        vswhere = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / (
            "Microsoft Visual Studio/Installer/vswhere.exe")
        if not vswhere.exists():
            self.skipTest("MSVC discovery tool missing")
        install = subprocess.run([str(vswhere), "-latest", "-products", "*", "-requires",
                                  "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property",
                                  "installationPath"], capture_output=True, text=True, check=True).stdout.strip()
        if not install:
            self.skipTest("MSVC C++ tools missing")
        BUILD.mkdir(parents=True, exist_ok=True)
        (BUILD / "stage_region.h").write_text(helper.group() + "\n", encoding="utf-8")
        script = BUILD / "build.cmd"
        script.write_text('@echo off\ncall "%s" >nul || exit /b 1\n'
                          'cl /nologo /std:c++17 /EHsc /W4 /WX /O1 /I"%s" "%s" /Fe"%s" /Fo"%s"\n'
                          % (Path(install) / "VC/Auxiliary/Build/vcvars64.bat", BUILD,
                             ROOT / "tools/staging_upload_test.cpp", BUILD / "staging_upload_test.exe",
                             BUILD / "staging_upload_test.obj"), encoding="ascii")
        helper_script = os.environ.get("T4_TEST_COMPILER_HELPER")
        command = ([os.sys.executable, helper_script, "/W4", "/WX", "/I" + str(BUILD),
                    str(ROOT / "tools/staging_upload_test.cpp"),
                    "/Fe" + str(BUILD / "staging_upload_test.exe"), "/Fo" + str(BUILD / "staging_upload_test.obj")]
                   if helper_script else ["cmd", "/d", "/c", str(script)])
        result = subprocess.run(command, cwd=BUILD, capture_output=True, text=True, timeout=120)
        (BUILD / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(BUILD / "staging_upload_test.exe")], cwd=BUILD,
                                capture_output=True, text=True, timeout=60)
        (BUILD / "result.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all passed", result.stdout)
        print(result.stdout, end="")


if __name__ == "__main__":
    unittest.main(verbosity=2)
