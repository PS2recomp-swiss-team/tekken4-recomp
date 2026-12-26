"""Compile and run the actual host wait helper added by patch 99u; no game needed."""
import os
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build/review/wait-tests"
PATCH = ROOT / "patches/99u-ps2xRuntime-high-resolution-host-waits.patch"


def added_file(name):
    current, lines = None, []
    for line in PATCH.read_text(encoding="utf-8").splitlines():
        if line.startswith("diff --git"):
            current = line.split(" b/")[-1]
        elif current == name and line.startswith("+") and not line.startswith("+++"):
            lines.append(line[1:])
    return "\n".join(lines) + "\n"


class HostWait(unittest.TestCase):
    def test_timer_and_wake_handoffs(self):
        BUILD.mkdir(parents=True, exist_ok=True)
        include = BUILD / "include/runtime"
        include.mkdir(parents=True, exist_ok=True)
        (include / "ps2_host_wait.h").write_text(added_file("ps2xRuntime/include/runtime/ps2_host_wait.h"), encoding="utf-8")
        source = BUILD / "ps2_host_wait.cpp"
        source.write_text(added_file("ps2xRuntime/src/lib/ps2_host_wait.cpp"), encoding="utf-8")
        helper = os.environ.get("T4_TEST_COMPILER_HELPER")
        if helper:
            command = [os.sys.executable, helper, "/W4", "/WX", "/I" + str(BUILD / "include"),
                       str(source), str(ROOT / "tools/host_wait_test.cpp"),
                       "/Fe" + str(BUILD / "host_wait_test.exe"), "/Fo" + str(BUILD) + os.sep]
        else:
            self.skipTest("set T4_TEST_COMPILER_HELPER to a compiler wrapper with its MSVC/SDK environment")
        result = subprocess.run(command, cwd=BUILD, capture_output=True, text=True, timeout=120)
        (BUILD / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = subprocess.run([str(BUILD / "host_wait_test.exe")], cwd=BUILD,
                                capture_output=True, text=True, timeout=60)
        (BUILD / "result.log").write_text(result.stdout + result.stderr, encoding="utf-8")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("all passed", result.stdout)
        print(result.stdout, end="")


if __name__ == "__main__":
    unittest.main(verbosity=2)
