"""Compile and exercise the retired Windows host wait experiment without game files."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
BUILD = ROOT / "build/review/wait-tests"
PATCHES = [ROOT / "docs/perf/retired/99u-ps2xRuntime-high-resolution-host-waits.patch",
           ROOT / "docs/perf/retired/99v-ps2xRuntime-coarse-timer-pacing-tail.patch"]


class HostWait(unittest.TestCase):
    def test_timer_and_wake_handoffs(self):
        helper = os.environ.get("T4_TEST_COMPILER_HELPER")
        if not helper:
            self.skipTest("set T4_TEST_COMPILER_HELPER to a compiler wrapper with its MSVC/SDK environment")
        BUILD.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as work:
            # Apply only the standalone helper files. Avoid finding the enclosing worktree.
            subprocess.run(["git", "apply", "--include=ps2xRuntime/*ps2_host_wait.*", *PATCHES],
                           env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(BUILD)), cwd=work, check=True)
            runtime = Path(work) / "ps2xRuntime"
            command = [os.sys.executable, helper, "/W4", "/WX", "/D_CRT_SECURE_NO_WARNINGS",
                       "/I" + str(runtime / "include"),
                       "/I" + str(runtime / "src/lib"), str(ROOT / "tools/host_wait_test.cpp"),
                       "/Fe" + str(BUILD / "host_wait_test.exe"), "/Fo" + str(BUILD) + os.sep]
            result = subprocess.run(command, cwd=BUILD, capture_output=True, text=True, timeout=120)
            (BUILD / "compile.log").write_text(result.stdout + result.stderr, encoding="utf-8")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        for mode in ("native", "coarse"):
            with self.subTest(mode=mode):
                result = subprocess.run([str(BUILD / "host_wait_test.exe"), mode], cwd=BUILD,
                                        capture_output=True, text=True, timeout=60)
                (BUILD / f"result-{mode}.log").write_text(result.stdout + result.stderr, encoding="utf-8")
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertIn("all passed", result.stdout)
                print(result.stdout, end="")


if __name__ == "__main__":
    unittest.main(verbosity=2)
