"""OpenRecomp-FGC loads launcher/t4core.py from an installed T4 folder (openrecomp/adapters/t4.py load_core) and calls
its functions directly. These checks pin what it relies on: signatures, loading under another module name, and an
effective_iso() that returns a saved path unchanged and never raises. No processes, no network, no disc.

python -B -m unittest discover -s tools -p test_launcher_compat.py -v
"""
import ast
import hashlib
import importlib.util
import inspect
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
CORE = ROOT / "launcher" / "t4core.py"

# Signatures as 0.1.5-beta shipped them. OpenRecomp calls every one of these (or reads the constant).
PINNED = {
    "effective_iso": "(s)",
    "find_runtime": "(s=None)",
    "save_settings": "(s, path=None)",
    "load_settings": "(path=None)",
    "game_env": "(s, exe=None)",
    "play_problems": "(s)",
    "build_command": "(iso, dry_run=False, accept_microsoft_license=False)",
    "verify_iso": "(path)",
    "run_lock_holder": "()",
    "take_run_lock": "(what='launcher-play')",
    "release_run_lock": "()",
    "graphics_support": "(exe)",
    "find_python": "()",
    "find_isos": "()",
    "online_command": "(s, role, peer='', port=7400, rounds=None)",
    "tail_lines": "(path, n=25)",
    "internal_res": "(s)",
    "check_prereqs": "()",
    "GameRun": "(s)",
    "OnlineRun": "(s, role, peer='', port=7400, rounds=None)",
}
CONSTANTS = ("SAVE_DIR", "STEPS", "RESOLUTIONS", "NO_WINDOW", "GAME_ELF", "subprocess", "DEFAULTS", "ROOT")


def load_like_openrecomp(path=CORE):
    """The same steps as openrecomp/adapters/t4.py load_core: a hashed module name, sys.modules['t4core'] set."""
    st = os.stat(path)
    name = "_openrecomp_t4core_" + hashlib.sha256(
        (os.path.normcase(str(path)) + "|%d|%d" % (st.st_size, st.st_mtime_ns)).encode("utf-8")).hexdigest()
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get("t4core")
    sys.modules[name] = sys.modules["t4core"] = module
    try:
        spec.loader.exec_module(module)
    finally:
        sys.modules.pop(name, None)
        if previous is None:
            sys.modules.pop("t4core", None)
        else:
            sys.modules["t4core"] = previous
    return module


core = load_like_openrecomp()


class SignatureTests(unittest.TestCase):
    def test_functions_openrecomp_calls_keep_their_signatures(self):
        for name, want in PINNED.items():
            with self.subTest(name=name):
                self.assertEqual(want, str(inspect.signature(getattr(core, name))))
        for name in ("start", "stop", "wait"):
            self.assertEqual("(self)", str(inspect.signature(getattr(core.GameRun, name))))
        self.assertTrue(issubclass(core.OnlineRun, core.GameRun))

    def test_constants_are_still_there(self):
        for name in CONSTANTS:
            self.assertTrue(hasattr(core, name), name)
        self.assertEqual(["prereq", "verify", "extract", "fork", "tools", "recomp", "stage", "runtime"],
                         [step for step, _ in core.STEPS])

    def test_new_helpers_for_the_window(self):
        for name, want in (("iso_disc_id", "(path)"), ("scan_isos", "()"), ("accept_iso", "(path)"),
                           ("parse_peer", "(text, port=7400)"), ("local_ipv4_addresses", "()"),
                           ("online_state", "(lines)"), ("version_info", "(s=None)")):
            with self.subTest(name=name):
                self.assertEqual(want, str(inspect.signature(getattr(core, name))))

    def test_standard_library_only(self):
        tree = ast.parse(CORE.read_text(encoding="utf-8"))
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
                names.add(node.module.split(".")[0])
        stdlib = getattr(sys, "stdlib_module_names", None)
        if stdlib is None:
            self.skipTest("Python < 3.10 has no sys.stdlib_module_names")
        self.assertEqual(set(), names - set(stdlib))


class LoadTests(unittest.TestCase):
    def test_loads_under_another_name_and_twice_side_by_side(self):
        tmp = Path(tempfile.mkdtemp(prefix="t4compat_"))
        self.addCleanup(shutil.rmtree, tmp, True)
        copy = tmp / "T4" / "launcher" / "t4core.py"
        copy.parent.mkdir(parents=True)
        shutil.copy2(CORE, copy)
        other = load_like_openrecomp(copy)
        self.assertNotEqual(core.__name__, other.__name__)
        self.assertEqual(str(tmp / "T4"), other.ROOT)       # paths follow the file, not the module name
        self.assertEqual(os.path.join(str(tmp / "T4"), "launcher", "settings.json"), other.SETTINGS_PATH)
        self.assertIs(core.effective_iso, core.effective_iso)
        self.assertIsNot(core.effective_iso, other.effective_iso)
        self.assertEqual("", other.effective_iso({}))       # empty folder, no tools\iso_extract.py: no crash


class EffectiveIsoCompatTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="t4compat_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.saved = self.tmp / "my own disc.iso"
        self.saved.write_bytes(b"\0" * 4096)
        for p in (patch.object(core, "_disc_cache", {}),):
            p.start()
            self.addCleanup(p.stop)

    def test_saved_path_is_returned_unchanged_when_the_reader_raises(self):
        boom = RuntimeError("synthetic reader failure")
        with patch.object(core, "_iso_module", side_effect=boom), \
                patch.object(core, "_disc_probe", side_effect=boom), \
                patch.object(core, "iso_disc_id", side_effect=boom):
            self.assertEqual(str(self.saved), core.effective_iso({"iso": str(self.saved)}))

    def test_fallback_never_raises(self):
        boom = RuntimeError("synthetic reader failure")
        root_iso = os.path.join(core.ROOT, "x.iso")
        with patch.object(core, "find_isos", return_value=[root_iso]), \
                patch.object(core, "iso_disc_id", side_effect=boom):
            self.assertEqual(root_iso, core.effective_iso({"iso": str(self.tmp / "gone.iso")}))
        with patch.object(core, "find_isos", side_effect=OSError("synthetic listing failure")):
            self.assertEqual("", core.effective_iso({}))
        with patch.object(core, "find_isos", return_value=[root_iso]), \
                patch.object(core, "_iso_module", side_effect=boom):
            self.assertEqual(root_iso, core.effective_iso({}))     # unreadable = unknown = kept, as before

    def test_saved_path_is_not_read(self):
        with patch.object(core, "_disc_probe", side_effect=AssertionError("read")):
            self.assertEqual(str(self.saved), core.effective_iso({"iso": str(self.saved)}))

    def test_game_env_and_play_problems_answer(self):
        s = dict(core.DEFAULTS, iso=str(self.saved))
        with patch.object(core, "graphics_support",
                          return_value={"fullscreen": False, "aa": False, "progressive": False, "widescreen": False}):
            env = core.game_env(s)
        self.assertEqual(str(self.saved), env["TEKKEN4_ISO"])
        problems = core.play_problems(s)
        self.assertIsInstance(problems, list)
        self.assertFalse(any("ISO is needed" in p for p in problems))


if __name__ == "__main__":
    unittest.main()
