"""Compare native GS palette loads and hashes against the scalar path.

Use the same T4_TEST_COMPILER_HELPER wrapper as test_host_wait.py and set
TEKKEN4_SRC to the checkout containing ps2xRuntime. No game files are needed.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent


class TextureStore(unittest.TestCase):
    def test_clut_load_and_hash(self):
        helper = os.getenv("T4_TEST_COMPILER_HELPER")
        tree = os.getenv("TEKKEN4_SRC")
        if not helper or not tree:
            self.skipTest("set TEKKEN4_SRC and T4_TEST_COMPILER_HELPER for native GS testing")
        rt = Path(tree).resolve() / "ps2xRuntime"
        gs = rt / "src/lib/gs"
        sources = [TOOLS / "gs_clut_test.cpp", gs / "ps2_gs_memory.cpp", gs / "gpu/gs_texture_store.cpp"]
        with tempfile.TemporaryDirectory() as folder:
            exe = Path(folder) / "gs_clut_test.exe"
            cmd = [sys.executable, str(Path(helper).resolve()), "/Gy", "/I" + str(rt / "include"),
                   "/I" + str(gs / "gpu"), *sources, "/Fe" + str(exe)]
            compiled = subprocess.run(cmd, cwd=folder, text=True, capture_output=True, timeout=120)
            self.assertEqual(compiled.returncode, 0, compiled.stdout + compiled.stderr)
            result = subprocess.run([exe], cwd=folder, text=True, capture_output=True, timeout=60)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("passed", result.stdout)
            print(result.stdout, end="")


if __name__ == "__main__":
    unittest.main(verbosity=2)
