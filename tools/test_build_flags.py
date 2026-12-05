"""Compiler flags of the build plans and the analyzer switch of the maintainer tools scripts. No build is run.

The runtime build silences only clang's deprecated-declarations warning (hundreds of lines from the PS2Recomp sources);
-Wno-switch would hide missing enum cases and stays out. The flags are part of the netplay build id.
"""
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS))
import build_game  # noqa: E402

QUIET = "/clang:-Wno-deprecated-declarations"
FLAG_NAMES = ("-DCMAKE_CXX_FLAGS_RELWITHDEBINFO=", "-DCMAKE_C_FLAGS_RELWITHDEBINFO=")


def plan(runtime, portable):
    return build_game.cmake_plan(Path("R"), Path("T"), "runtime", runtime, portable, {"TEKKEN4_SIMD_BASELINE": "0"})


def flag_strings(configure):
    found = {name: [arg for arg in configure if arg.startswith(name)] for name in FLAG_NAMES}
    for name, args in found.items():
        assert len(args) == 1, (name, args)
    return {name: args[0] for name, args in found.items()}


class RuntimeFlags(unittest.TestCase):
    def test_portable_runtime_silences_deprecated_declarations_once_per_string(self):
        configure = plan(True, True)[0]
        for name, arg in flag_strings(configure).items():
            with self.subTest(name=name):
                self.assertEqual(arg.count(QUIET), 1)
                self.assertTrue(arg.endswith(" " + QUIET), arg)
                self.assertEqual(arg, name + "/Z7 /O2 /Ob2 /DNDEBUG /utf-8 " + QUIET)

    def test_no_build_plan_hides_switch_warnings(self):
        for runtime in (False, True):
            for portable in (False, True):
                for command in plan(runtime, portable):
                    for arg in command:
                        self.assertNotIn("Wno-switch", arg)

    def test_visual_studio_runtime_gets_no_clang_option(self):
        # cl.exe does not know /clang: options; a source checkout without the bundled toolchain builds with it.
        configure = plan(True, False)[0]
        for name, arg in flag_strings(configure).items():
            with self.subTest(name=name):
                self.assertEqual(arg, name + "/Z7 /O2 /Ob2 /DNDEBUG /utf-8")

    def test_tools_plan_is_unchanged(self):
        for portable in (False, True):
            configure = plan(False, portable)[0]
            with self.subTest(portable=portable):
                self.assertFalse(any(arg.startswith(FLAG_NAMES) for arg in configure))
                self.assertFalse(any("/clang:" in arg for arg in configure))
                self.assertEqual(configure[-5:], ["-DCMAKE_BUILD_TYPE=Release", "-DPS2X_BUILD_RUNTIME=OFF",
                                                  "-DPS2X_BUILD_TEST=OFF", "-DPS2X_BUILD_STUDIO=OFF",
                                                  "-DPS2X_BUILD_ANALYZER=OFF"])

    def test_runtime_plan_keeps_the_analyzer_off(self):
        for portable in (False, True):
            self.assertIn("-DPS2X_BUILD_ANALYZER=OFF", plan(True, portable)[0])


class ToolsScripts(unittest.TestCase):
    def test_both_tools_scripts_turn_the_analyzer_off(self):
        # The release source has no ps2xAnalyzer folder; the vendored CMakeLists defaults the option to ON.
        for name in ("build_ps2recomp_tools.cmd", "build_ps2recomp_tools_portable.cmd"):
            text = (TOOLS / name).read_text(encoding="utf-8")
            with self.subTest(name=name):
                cmake = [line for line in text.splitlines() if "-DPS2X_BUILD_RUNTIME=OFF" in line]
                self.assertEqual(len(cmake), 1)
                self.assertIn("-DPS2X_BUILD_ANALYZER=OFF", cmake[0])
                self.assertNotIn("ps2_analyzer", text)


if __name__ == "__main__":
    unittest.main()
