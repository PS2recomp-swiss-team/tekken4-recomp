"""Release clean-up: game pictures, internal logs, console modules and unused DLLs stay out of the player zip."""
import io
import struct
import sys
import tempfile
import unittest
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


if __name__ == "__main__":
    unittest.main()
