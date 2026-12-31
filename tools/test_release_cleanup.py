"""Release clean-up: game pictures, internal logs, console modules and unused DLLs stay out of the player zip.
0.1.6: the stage holds only what build and play need (lists in package_release.py), checked on fake trees."""
import io
import json
import re
import struct
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_release as pr
from release_payload import pe_imports

ROOT = Path(__file__).resolve().parent.parent
PNG = b"\x89PNG\r\n\x1a\n" + b"\0" * 32


def fake_pe(path, dlls):
    """A minimal 64-bit PE file whose import table names `dlls`."""
    names = b"".join(n.encode() + b"\0" for n in dlls)
    table_at = 0x200
    names_at = table_at + 20 * (len(dlls) + 1)
    data = bytearray(0x400 + len(names))
    data[:2] = b"MZ"
    struct.pack_into("<I", data, 0x3C, 0x80)
    data[0x80:0x84] = b"PE\0\0"
    struct.pack_into("<HH", data, 0x84, 0x8664, 1)               # machine, one section
    struct.pack_into("<H", data, 0x80 + 20, 240)                  # optional header size
    struct.pack_into("<H", data, 0x80 + 24, 0x20B)                # PE32+
    struct.pack_into("<II", data, 0x80 + 24 + 112 + 8, 0x1000 + table_at, 20 * (len(dlls) + 1))
    section = 0x80 + 24 + 240
    data[section:section + 8] = b".rdata\0\0"
    struct.pack_into("<IIII", data, section + 8, len(data), 0x1000, len(data), 0)
    offset = 0
    for i, name in enumerate(dlls):
        struct.pack_into("<I", data, table_at + 20 * i + 12, 0x1000 + names_at + offset)
        struct.pack_into("<I", data, table_at + 20 * i + 16, 0x1000 + names_at)   # any non-zero thunk address
        offset += len(name) + 1
    data[names_at:names_at + len(names)] = names
    Path(path).write_bytes(bytes(data) + b"ps2_game_dll_init\0ps2_game.dll\0")


class ScannerRefusals(unittest.TestCase):
    def refused(self, name, content=b"text\n"):
        with self.assertRaises(ValueError, msg=name):
            pr.scan_stream(name, len(content), io.BytesIO(content), set())

    def accepted(self, name, content=b"text\n"):
        pr.scan_stream(name, len(content), io.BytesIO(content), set())

    def test_game_pictures_and_internal_logs_are_refused(self):
        self.refused("docs/img/character_select.png", PNG)
        self.refused("docs/img/readme.txt")
        self.refused("docs/ai/handoff.md")
        self.refused("docs/first_fight.png", PNG)
        self.refused("runtime/frame.bmp", b"BM" + b"\0" * 64)
        self.refused("launcher/intro.wav", b"RIFF" + b"\0" * 64)

    def test_dependency_pictures_and_our_documents_stay(self):
        self.accepted("source/fetch/raylib/logo/raylib_16x16.png", PNG)
        self.accepted("python/tcl/tk8.6/images/logo.gif", b"GIF89a" + b"\0" * 32)
        self.accepted("docs/KNOWN_ISSUES.md")
        self.accepted("LICENSES/openexr.txt")

    def test_console_modules_are_refused_by_name_and_by_content(self):
        self.refused("source/ps2recomp/ps2xRuntime/vita/module/libGL.suprx", b"SCE\0" + b"\0" * 64)
        self.refused("source/ps2recomp/ps2xRuntime/vita/module/renamed.dat", b"SCE\0" + b"\0" * 64)
        self.refused("source/ps2recomp/vita/kernel.skprx")


class StagingRules(unittest.TestCase):
    def test_docs_copy_leaves_out_pictures_and_logs(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "docs"), Path(tmp, "out")
            for name in ("img/a.png", "ai/prompts/x.md", "KNOWN_ISSUES.md", "rollback/net_build.cmd"):
                (src / name).parent.mkdir(parents=True, exist_ok=True)
                (src / name).write_bytes(b"x")
            pr.copy_tree(src, dst, pr.DOCS_SKIP)
            self.assertEqual(sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()),
                             ["KNOWN_ISSUES.md", "rollback/net_build.cmd"])

    def test_source_copy_leaves_out_vita_modules(self):
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "ps2recomp"), Path(tmp, "out")
            for name in ("ps2xRuntime/vita/module/libGL.suprx", "ps2xRuntime/CMakeLists.txt", "vita/build.sh"):
                (src / name).parent.mkdir(parents=True, exist_ok=True)
                (src / name).write_bytes(b"x")
            pr.copy_tree(src, dst, {".git", "out", "generated", "__pycache__"}, {".suprx", ".skprx"})
            self.assertEqual(sorted(p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()),
                             ["ps2xRuntime/CMakeLists.txt", "vita/build.sh"])

    def test_every_shipped_library_has_its_notice(self):
        notices = {p.stem for p in (ROOT / "tools" / "release_notices").glob("*.txt")}
        for name in ("ffmpeg-bundle", "zlib", "libjxl", "highway", "brotli", "libwebp", "libvpx", "openexr", "freetype",
                     "harfbuzz", "fribidi", "libass"):
            self.assertIn(name, notices)
        index = (ROOT / "tools" / "release_notices" / "ffmpeg-bundle.txt").read_text(encoding="utf-8")
        shipped = index.split("NOT shipped")[0]
        for dll in pr.RUNTIME_DLLS:
            self.assertIn(dll, shipped)
        text = (ROOT / "tools" / "release_notices" / "openexr.txt").read_text(encoding="utf-8")
        self.assertIn("NOT shipped", text)
        self.assertNotIn("no OpenEXR component is part of this release's inputs", text)

    def test_the_generator_keeps_its_licence_warning(self):
        head = (ROOT / "tools" / "vu1" / "vu1n_gen.py").read_text(encoding="utf-8")[:600]
        self.assertIn("no LICENSE file", head)


class RuntimeDlls(unittest.TestCase):
    def bin_dir(self, tmp, dlls, exe_imports, dll_imports=()):
        runtime = Path(tmp, "bin", "runtime")
        runtime.mkdir(parents=True)
        Path(tmp, "bin", "tools").mkdir()
        Path(tmp, "bin", "tools", "ps2_recomp.exe").write_bytes(b"MZ")
        for name in ("ps2EntryRunner.exe", "ps2EntryRunner-sse2.exe"):
            fake_pe(runtime / name, exe_imports)
        for name in dlls:
            fake_pe(runtime / name, dll_imports)
        return Path(tmp, "bin")

    def test_the_list_is_the_fourteen_loaded_dlls(self):
        self.assertEqual(len(pr.RUNTIME_DLLS), 14)
        self.assertEqual(len({n.lower() for n in pr.RUNTIME_DLLS}), 14)
        for gone in ("avformat-61.dll", "avfilter-10.dll", "avdevice-61.dll", "SDL2.dll", "freetype.dll", "harfbuzz.dll",
                     "OpenEXR-3_3.dll", "Imath-3_1.dll", "libwebpdecoder.dll", "libwebpdemux.dll"):
            self.assertNotIn(gone, pr.RUNTIME_DLLS)

    def test_import_names_are_read_from_a_pe_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_pe(Path(tmp, "a.dll"), ["KERNEL32.dll", "avutil-59.dll"])
            self.assertEqual(pe_imports(Path(tmp, "a.dll")), {"kernel32.dll", "avutil-59.dll"})

    def test_exactly_the_list_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            pr.prebuilt_check(self.bin_dir(tmp, pr.RUNTIME_DLLS, ["KERNEL32.dll", "avcodec-61.dll"], ["KERNEL32.dll", "avutil-59.dll"]))

    def test_an_extra_or_a_missing_dll_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "extra sdl2.dll"):
                pr.prebuilt_check(self.bin_dir(tmp, [*pr.RUNTIME_DLLS, "SDL2.dll"], ["KERNEL32.dll"]))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "missing zlib1.dll"):
                pr.prebuilt_check(self.bin_dir(tmp, [n for n in pr.RUNTIME_DLLS if n != "zlib1.dll"], ["KERNEL32.dll"]))

    def test_a_program_that_loads_a_dll_we_do_not_ship_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "avformat-61.dll"):
                pr.prebuilt_check(self.bin_dir(tmp, pr.RUNTIME_DLLS, ["KERNEL32.dll", "avformat-61.dll"]))
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "freetype.dll"):
                pr.prebuilt_check(self.bin_dir(tmp, pr.RUNTIME_DLLS, ["KERNEL32.dll"], ["freetype.dll"]))

    def test_a_reused_bin_folder_is_pruned_to_the_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            bin_dir = self.bin_dir(tmp, [*pr.RUNTIME_DLLS, "SDL2.dll", "OpenEXR-3_3.dll"], ["KERNEL32.dll"])
            pr.prune_dlls(bin_dir)
            pr.prebuilt_check(bin_dir)
            self.assertEqual(len(list((bin_dir / "runtime").glob("*.dll"))), 14)


VERSION = "0.1.6-beta"
TOML = '[general]\ninput = "game/disc/SLUS_203.28"\noutput = "generated/"\nghidra_output = "config/function_map.csv"\n'


def write(root, name, data=b"x\n"):
    path = Path(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def fake_repo(root, version=VERSION, leave_out=()):
    """A repository tree with every listed file and the files that must stay out of the stage."""
    names = [*pr.TOP_FILES, pr.PLAYER_README, *("docs/" + n for n in pr.DOCS_FILES), f"docs/RELEASE_NOTES_{version}.md",
             *("launcher/" + n for n in pr.LAUNCHER_FILES), *("tools/" + n for n in pr.TOOLS),
             *("online/" + n for n in pr.ONLINE_FILES), "config/function_map.csv", pr.START_SOURCE,
             # must stay out
             "README.md", "docs/status.md", "docs/HANDOFF_WISHIN.md", "docs/RELEASE_NOTES_0.1.5-beta.md",
             "docs/rollback/net_compare.py", "docs/gfx/x.patch", "config/ghidra_functions.csv",
             "config/ghidra_functions_only.csv", "config/extra_functions.csv", "config/analyzer_seed.toml",
             "launcher/NOTICE.txt", "patches/debug/vif1-dma-trace.patch", "tools/release_notices/zlib.txt",
             "tools/vu/test_vu_lift.py", "tools/vu/build_fuzz.cmd", "tools/vu/vulift_fuzz.cpp",
             "tools/vu/vulift_fuzz_stubs.cpp", "tools/grok_probe.py", "runtime/pal/pal_reference.cpp",
             # ships from the copied folders
             "tools/vu/vu_lift.py", "tools/vu/vu_isa.py", "tools/gamedll/ps2_runtime_exports.def",
             "tools/gamedll/include/t4_game_dll.h", "runtime/tekken4_net.cpp", "runtime/tekken4_net.h"]
    for name in names:
        if name not in leave_out:
            write(root, name, ("file " + name + "\n").encode())
    if "config/ghidra_export.toml" not in leave_out:
        write(root, "config/ghidra_export.toml", TOML.encode())
    write(root, "patches/01-first.patch", b"Subject: one\r\n--- a/x\r\n+++ b/x\r\n")        # CRLF: bytes stay as they are
    write(root, "patches/99l-gl33.patch", b"diff --git a/y b/y\n")
    return Path(root)


SHIPPED_OWN = sorted([
    "LICENSE", "START_HIER.txt", "Tekken4.cmd", "README.md",
    "docs/KNOWN_ISSUES.md", "docs/THIRD_PARTY.md", "docs/LINUX_STEAM_DECK.md", f"docs/RELEASE_NOTES_{VERSION}.md",
    "config/ghidra_export.toml", "config/function_map.csv", "LICENSES/t4-launcher.txt",
    *("launcher/" + n for n in pr.LAUNCHER_FILES), *("online/" + n for n in pr.ONLINE_FILES),
    *("tools/" + n for n in pr.TOOLS), "patches/01-first.patch", "patches/99l-gl33.patch",
    "runtime/tekken4_net.cpp", "runtime/tekken4_net.h", "tools/vu/vu_lift.py", "tools/vu/vu_isa.py",
    "tools/gamedll/ps2_runtime_exports.def", "tools/gamedll/include/t4_game_dll.h"])


class StageLists(unittest.TestCase):
    """0.1.6 (task T6): what the T4 folder holds of our own tree."""

    def test_the_lists(self):
        self.assertEqual(pr.TOP_FILES, ("LICENSE", "START_HIER.txt", "Tekken4.cmd"))
        self.assertEqual(pr.PLAYER_README, "docs/PLAYER_README.md")
        self.assertEqual(pr.DOCS_FILES, ("KNOWN_ISSUES.md", "THIRD_PARTY.md", "LINUX_STEAM_DECK.md"))
        self.assertEqual(pr.CONFIG_FILES, ("ghidra_export.toml", "function_map.csv"))
        for name in ("t4core.py", "t4_launcher.pyw", "t4_report.py", "t4_cli.py", "updater.py", "t4_online.py"):
            self.assertIn(name, pr.LAUNCHER_FILES)
        self.assertIn("t4lobby/client.py", pr.ONLINE_FILES)
        self.assertIn("servers.json", pr.ONLINE_FILES)
        self.assertEqual(pr.VU_SKIP, ("test_vu_lift.py", "build_fuzz.cmd", "vulift_fuzz*.cpp"))
        self.assertEqual(pr.PS2RECOMP_SKIP, ("ps2xAnalyzer",))
        self.assertEqual(pr.PYTHON_SKIP, ("Lib/turtledemo", "Lib/pydoc_data", "Lib/lib2to3", "tcl/tk8.6/demos",
                                          "DLLs/_test*.pyd", "DLLs/_ctypes_test.pyd"))
        # unchanged: the player's own names, the tool names (build, play, folder markers, the packaging scripts
        # OpenRecomp-FGC loads from the stage, the maintainer build scripts)
        self.assertEqual(pr.PLAYER_NAMES, {"deps", "game", "generated", "out", "logs", "build", "save", "settings.json",
                                           "openrecomp-release.json"})
        self.assertEqual(len(pr.TOOLS), 35)
        for name in ("build_game.ps1", "iso_extract.py", "disc_image.py", "net_preflight.ps1", "package_release.py", "release_payload.py",
                     "build_release_runtime.py", "build_game.py", "build_game_dll.py", "t4_buildid.py", "net_play.py",
                     "build_runtime.cmd", "build_ps2recomp_tools_portable.cmd", "fetch_msvc_sysroot.py"):
            self.assertIn(name, pr.TOOLS)
        for top in (*pr.TOP_FILES, "README.md"):
            self.assertNotIn(top.lower(), pr.PLAYER_NAMES)

    def test_own_files_are_exactly_the_lists(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fake_repo(tmp)
            ours = pr.own_files(root, VERSION)
            self.assertEqual(sorted(dst for _, dst in ours), SHIPPED_OWN)
            sources = {dst: src for src, dst in ours}
            self.assertEqual(sources["README.md"], root / "docs" / "PLAYER_README.md")      # the player text, not the repo's
            self.assertIn("Tekken4.cmd", sources)
            self.assertEqual(sources["patches/01-first.patch"], root / "patches" / "01-first.patch")

    def test_a_copied_stage_passes_the_scanner_and_keeps_the_patch_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fake_repo(Path(tmp, "repo"))
            stage = Path(tmp, "T4")
            for src, dst in pr.own_files(root, VERSION):
                write(stage, dst, src.read_bytes())
            pr.scan(stage)
            self.assertEqual((stage / "patches" / "01-first.patch").read_bytes(), (root / "patches" / "01-first.patch").read_bytes())
            self.assertFalse((stage / "patches" / "debug").exists())
            self.assertFalse((stage / "tools" / "release_notices").exists())
            self.assertFalse((stage / "launcher" / "NOTICE.txt").exists())
            self.assertTrue((stage / "Tekken4.cmd").is_file())

    def test_a_missing_listed_file_stops_packaging(self):
        for gone in ("Tekken4.cmd", pr.PLAYER_README, "docs/LINUX_STEAM_DECK.md", "docs/KNOWN_ISSUES.md",
                     "docs/THIRD_PARTY.md", f"docs/RELEASE_NOTES_{VERSION}.md", "config/function_map.csv",
                     "config/ghidra_export.toml", "launcher/t4core.py", "tools/iso_extract.py"):
            with self.subTest(gone=gone), tempfile.TemporaryDirectory() as tmp:
                root = fake_repo(tmp, leave_out=(gone,))
                with self.assertRaisesRegex(ValueError, "missing release files: .*" + re.escape(gone)):
                    pr.own_files(root, VERSION)
        with tempfile.TemporaryDirectory() as tmp:
            root = fake_repo(tmp)
            for patch in (root / "patches").glob("*.patch"):
                patch.unlink()
            with self.assertRaisesRegex(ValueError, r"patches/\*\.patch"):
                pr.own_files(root, VERSION)

    def test_the_notes_must_be_those_of_the_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fake_repo(tmp, version="0.1.5-beta")           # only older notes in the repo
            with self.assertRaisesRegex(ValueError, r"RELEASE_NOTES_0\.1\.6-beta\.md"):
                pr.own_files(root, VERSION)
            for bad in ("", None, "../x", "0.1.6 beta", "a/b"):
                with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "invalid release version"):
                    pr.own_files(root, bad)

    def test_a_config_file_the_toml_names_must_be_on_the_list(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = fake_repo(tmp)
            write(root, "config/ghidra_export.toml", (TOML + 'seed = "config/analyzer_seed.toml"\n').encode())
            with self.assertRaisesRegex(ValueError, "analyzer_seed.toml"):
                pr.own_files(root, VERSION)
            self.assertEqual(pr.config_names_used(root), ["analyzer_seed.toml", "function_map.csv"])


class StageScanner(unittest.TestCase):
    """scan(path) keeps its one argument (OpenRecomp-FGC calls scanner.scan(root)) and refuses docs/config files off
    the lists, in a folder and in a zip."""

    GOOD = ("docs/KNOWN_ISSUES.md", "docs/THIRD_PARTY.md", "docs/LINUX_STEAM_DECK.md", f"docs/RELEASE_NOTES_{VERSION}.md",
            "config/ghidra_export.toml", "config/function_map.csv", "tools/build_game.py", "README.md")

    def folder(self, tmp, extra=(), names=GOOD):
        root = Path(tmp, "T4")
        for name in (*names, *extra):
            write(root, name, b"text\n")
        return root

    def as_zip(self, folder):
        archive = folder.with_suffix(".zip")
        with zipfile.ZipFile(archive, "w") as z:
            for path in sorted(p for p in folder.rglob("*") if p.is_file()):
                z.write(path, path.relative_to(folder).as_posix())
        return archive

    def test_the_signature_stays(self):
        import inspect
        self.assertEqual(list(inspect.signature(pr.scan).parameters), ["path"])

    def test_listed_files_pass_in_a_folder_and_in_a_zip(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = self.folder(tmp)
            pr.scan(folder)
            pr.scan(self.as_zip(folder))
        with tempfile.TemporaryDirectory() as tmp:      # no notes at all: the scanner passes, package() wants them
            pr.scan(self.folder(tmp, names=[n for n in self.GOOD if "RELEASE_NOTES" not in n]))

    def test_files_off_the_lists_are_refused_in_a_folder_and_in_a_zip(self):
        cases = {"docs/status.md": "doc not on the release list", "docs/HANDOFF_WISHIN.md": "doc not on the release list",
                 "docs/rollback/net_compare.py": "doc not on the release list",
                 "docs/PLAYER_README.md": "doc not on the release list",
                 "docs/RELEASE_NOTES_0.1.5-beta.md": "more than one release notes file",
                 "docs/sub/RELEASE_NOTES_0.1.6-beta.md": "doc not on the release list",
                 "config/ghidra_functions.csv": "config file not on the release list",
                 "config/analyzer_seed.toml": "config file not on the release list",
                 "config/old/function_map.csv": "config file not on the release list",
                 "Docs/PROJECT_MAP.md": "doc not on the release list"}
        for name, message in cases.items():
            with self.subTest(name=name), tempfile.TemporaryDirectory() as tmp:
                folder = self.folder(tmp, (name,))
                with self.assertRaisesRegex(ValueError, message):
                    pr.scan(folder)
                with self.assertRaisesRegex(ValueError, message):
                    pr.scan(self.as_zip(folder))

    def test_the_layout_rule_alone(self):
        pr.scan_layout(["docs/RELEASE_NOTES_0.1.6-beta.md", "docs/THIRD_PARTY.md", "config/function_map.csv",
                        "tools/vu/vu_lift.py", "source/ps2recomp/docs/x.md", "source/fetch/fmt/doc/index.md"])
        with self.assertRaisesRegex(ValueError, "more than one release notes file"):
            pr.scan_layout(["docs/RELEASE_NOTES_0.1.6-beta.md", "docs/RELEASE_NOTES_0.1.6-beta2.md"])
        with self.assertRaisesRegex(ValueError, "doc not on the release list"):
            pr.scan_layout(["docs\\PLAYER_README.md"])
        for name in ("docs/known_issues.md", "DOCS/status.md", "Config/ghidra_functions.csv", "config/Function_Map.csv"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                pr.scan_layout([name])          # names are exact; the folder in any case


class StageSkips(unittest.TestCase):
    def tree(self, root, names):
        for name in names:
            write(root, name)
        return sorted(name for name in names)

    def listing(self, folder):
        return sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file())

    def test_private_python_leaves_out_demos_and_test_modules(self):
        keep = ["python.exe", "pythonw.exe", "python312.dll", "LICENSE.txt", "Lib/tkinter/__init__.py",
                "Lib/tkinter/ttk.py", "Lib/unittest/__init__.py", "Lib/venv/__init__.py", "Lib/pydoc.py",
                "Lib/turtle.py", "Lib/json/__init__.py", "DLLs/_tkinter.pyd", "DLLs/_ctypes.pyd", "DLLs/_socket.pyd",
                "DLLs/tcl86t.dll", "tcl/tcl8.6/init.tcl", "tcl/tk8.6/tk.tcl", "tcl/tk8.6/ttk/ttk.tcl",
                "tcl/tix8.4.3/Tix.tcl", "tcl/tk8.6/images/logo.gif"]
        gone = ["Lib/turtledemo/__main__.py", "Lib/turtledemo/clock.py", "Lib/pydoc_data/topics.py",
                "Lib/lib2to3/main.py", "Lib/lib2to3/fixes/fix_print.py", "tcl/tk8.6/demos/widget",
                "tcl/tk8.6/demos/images/earth.gif", "DLLs/_testcapi.pyd", "DLLs/_testbuffer.pyd",
                "DLLs/_testinternalcapi.pyd", "DLLs/_ctypes_test.pyd", "DLLs/_testmultiphase.pyd",
                "Lib/idlelib/idle.py", "Lib/test/test_os.py", "Lib/site-packages/pip/__init__.py",
                "Lib/__pycache__/os.cpython-312.pyc"]
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "py"), Path(tmp, "out")
            self.tree(src, keep + gone)
            pr.private_python(src, dst)
            self.assertEqual(self.listing(dst), sorted(keep + ["python312._pth"]))

    def test_the_analyzer_leaves_the_ps2recomp_source_and_nothing_else(self):
        keep = ["CMakeLists.txt", "ps2xRecomp/include/ps2recomp/control_flow_analyzer.h",
                "ps2xRecomp/src/lib/gif_dma_kick_analyzer.cpp", "ps2xTest/src/elf_analyzer_tests.cpp",
                "ps2xRuntime/include/ps2_runtime.h", ".t4-vendored.json"]
        gone = ["ps2xAnalyzer/CMakeLists.txt", "ps2xAnalyzer/include/ps2recomp/sce_symbol_database_data.h",
                "ps2xAnalyzer/src/elf_analyzer.cpp", "ps2xRuntime/vita/module/libGL.suprx", ".git/HEAD"]
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp, "ps2recomp"), Path(tmp, "out")
            self.tree(src, keep + gone)
            pr.copy_tree(src, dst, {".git", "out", "generated", "__pycache__"}, {".suprx", ".skprx"}, pr.PS2RECOMP_SKIP)
            self.assertEqual(self.listing(dst), sorted(keep))

    def test_path_globs(self):
        self.assertTrue(pr.path_skipped("vulift_fuzz_stubs.cpp", pr.VU_SKIP))
        self.assertTrue(pr.path_skipped("VULIFT_FUZZ.CPP", pr.VU_SKIP))
        self.assertFalse(pr.path_skipped("vu_lift.py", pr.VU_SKIP))
        self.assertTrue(pr.path_skipped("ps2xAnalyzer/src/a.cpp", pr.PS2RECOMP_SKIP))
        self.assertFalse(pr.path_skipped("ps2xRecomp/ps2xAnalyzer.txt", pr.PS2RECOMP_SKIP))
        self.assertTrue(pr.path_skipped("tcl\\tk8.6\\demos\\x", pr.PYTHON_SKIP))
        self.assertFalse(pr.path_skipped("tcl/tk8.6/demos_not", pr.PYTHON_SKIP))



class PlayerTextClaims(unittest.TestCase):
    """What the shipped player texts promise matches what the zip holds (0.1.6 review findings)."""

    def read(self, rel):
        return (ROOT / rel).read_text(encoding="utf-8")

    def test_cmake_and_ninja_are_not_said_to_be_in_the_folder(self):
        # package_release stages only LLVM's clang-cl and lld-link into toolchain (cmake/ninja build bin here)
        self.assertNotIn("CMake", self.read("docs/PLAYER_README.md"))
        self.assertNotIn("Ninja", self.read("docs/LINUX_STEAM_DECK.md"))
        third = self.read("docs/THIRD_PARTY.md")
        section = third.split("## Programs and libraries in the release zip", 1)[1]
        table = "\n".join(line for line in section.split("\n## ", 1)[0].splitlines() if line.startswith("|"))
        self.assertIn("| LLVM", table)
        self.assertNotIn("| CMake", table)
        self.assertNotIn("| Ninja", table)
        self.assertIn("not in the zip: CMake", third)

    def test_buttons_and_tabs_are_named_as_the_launcher_shows_them(self):
        readme, known = self.read("docs/PLAYER_README.md"), self.read("docs/KNOWN_ISSUES.md")
        for gone in ("Save problem report", "Quick Match", "**Ranked** ", "Build game", "START ONLINE", "build.log"):
            self.assertNotIn(gone, readme + known, gone)
        window = self.read("launcher/t4_launcher.pyw")
        views = self.read("online/t4lobby/tk_views.py")
        report = self.read("launcher/problem_report_ui.py")
        for name, source in (("Build", window), ("BUILD GAME", window), ("Play offline", window), ("Settings", window),
                             ("Play by IP", window), ("Stop session", window), ("Check my problem...", window),
                             ("Report a problem...", window),
                             ("Start at VS character select on both PCs", window), ("Quick match", views),
                             ("Ranked match", views), ("Remember me", views), ("Save report", report)):
            with self.subTest(name=name):
                self.assertIn('t("%s")' % name, source)
                self.assertIn(name, readme)
        self.assertIn('"Start at VS character select on both PCs"', known)

    def test_saves_and_logs_are_where_the_texts_say(self):
        """Offline cards beside the game program, controls and lobby match logs in save, Play by IP in logs/net."""
        sys.path.insert(0, str(ROOT / "launcher"))
        try:
            import t4_report
            import updater
        finally:
            sys.path.pop(0)
        readme, known = self.read("docs/PLAYER_README.md"), self.read("docs/KNOWN_ISSUES.md")
        for keep in ("`save\\`", "`game\\disc\\mc0`", "`game\\disc\\mc1`", "`launcher\\settings.json`"):
            self.assertIn(keep, readme)
            self.assertIn(keep.strip("`").rstrip("\\"), updater.UNPACK_AGAIN)
        self.assertNotIn("keep your old saves and settings", readme)
        self.assertNotIn("in their own log folder", known)
        for text in (readme, known):
            for name in t4_report.LOG_FILES[3:]:
                self.assertIn("`%s`" % name.replace("/", "\\"), text)
        self.assertIn("`save\\mc0`", known)
        self.assertIn("after Play by IP the newest folder under `logs\\net\\`", known)
        manifest = json.loads(self.read("recomplauncher.json"))
        self.assertLessEqual({"{install}/game/disc/mc0", "{install}/game/disc/mc1", "{install}/save"},
                             set(manifest["saves"]))

    def test_build_time_is_not_understated_and_updates_go_into_a_new_folder(self):
        for rel in ("docs/PLAYER_README.md", "START_HIER.txt"):
            text = self.read(rel)
            self.assertNotIn("about 2 minutes", text, rel)
            self.assertNotIn("etwa 2 Minuten", text, rel)
        self.assertIn("new, empty folder", self.read("docs/PLAYER_README.md"))
        self.assertIn("new, empty folder", self.read("START_HIER.txt"))
        notes = sorted((ROOT / "docs").glob("RELEASE_NOTES_*.md"))[-1]
        self.assertIn("new, empty folder", notes.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
