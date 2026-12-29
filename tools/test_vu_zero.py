"""Native bitwise differential check for 99z, with no game DLL or game data.

Set TEKKEN4_SRC to the prepared PS2Recomp checkout and T4_TEST_COMPILER_HELPER
to the same compiler wrapper used by test_host_wait.py. Supports source trees
either immediately before or immediately after 99z.
"""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parent
ROOT = TOOLS.parent
PATCH = ROOT / "patches/99z-ps2xRuntime-inline-exact-VU-zeros.patch"
BUILD = ROOT / "build/vu-zero-tests"


def prepare(rt, work):
    include = work / "ps2xRuntime/include"
    header = include / "runtime/ps2_vu_lift_rt.h"
    header.parent.mkdir(parents=True)
    header.write_text((rt / "include/runtime/ps2_vu_lift_rt.h").read_text(encoding="utf8"),
                      encoding="utf8", newline="\n")

    def apply(*args):
        subprocess.run(["git", "apply", *args, PATCH], cwd=work, check=True,
                       env=dict(os.environ, GIT_CEILING_DIRECTORIES=str(work.parent)))

    if "productZero" in header.read_text(encoding="utf8"):
        apply("--reverse")
    old = header.read_text(encoding="utf8")
    apply()
    start = old.index("    template <int K, int M>\n    VL_INLINE __m128 fin(")
    fin = old[start:old.index("    // status after a flag writer", start)]
    cpp = (rt / "src/lib/vu/ps2_vu_lift.cpp").read_text(encoding="utf8")
    reference = cpp[cpp.index("    uint32_t fmacExact("):cpp.index("    // finSlow / stickySlow run for")]
    (work / "reference.inc").write_text(fin.replace("__m128 fin(", "__m128 oldFin(") + reference,
                                        encoding="utf8", newline="\n")
    return include


class VuZeroFlags(unittest.TestCase):
    def test_fin_and_product_bits(self):
        helper = os.getenv("T4_TEST_COMPILER_HELPER")
        tree = os.getenv("TEKKEN4_SRC")
        if not helper or not tree:
            self.skipTest("set TEKKEN4_SRC and T4_TEST_COMPILER_HELPER for native VU testing")
        rt = Path(tree).resolve() / "ps2xRuntime"
        BUILD.mkdir(exist_ok=True, parents=True)
        with tempfile.TemporaryDirectory(dir=BUILD) as folder:
            work = Path(folder)
            include = prepare(rt, work)
            for simd in ("sse41", "sse2"):
                with self.subTest(simd=simd):
                    flags = (["-msse4.1"] if simd == "sse41" else
                             ["-DPS2X_SIMD_BASELINE=1", "/FI" + str(rt / "include/ps2_simd_baseline.h")])
                    exe = work / f"check-{simd}.exe"
                    cmd = [sys.executable, helper, "/DPS2X_GAME_DLL_VIEW=1", "/D_CRT_SECURE_NO_WARNINGS",
                           *flags, "/I" + str(work), "/I" + str(include), "/I" + str(rt / "include"),
                           "/Fe" + str(exe), "/Fo" + str(exe.with_suffix(".obj")), TOOLS / "vu_zero_test.cpp"]
                    subprocess.run(cmd, cwd=work, check=True, timeout=120)
                    result = subprocess.run([exe], cwd=work, capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("6881280 vectors, 0 differences", result.stdout)
                    print(simd, result.stdout, end="")


if __name__ == "__main__":
    unittest.main(verbosity=2)
