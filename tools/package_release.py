"""Stage T4 from reviewed local inputs and make its standalone and OpenRecomp-FGC release archives.

The zip's T4 folder carries the game program compiled here (bin\\runtime: ps2EntryRunner.exe and its SSE2 twin, no
game code, tools/build_release_runtime.py), the recompiler (bin\\tools\\ps2_recomp.exe), the bundled clang-cl +
lld-link with clang's own headers (toolchain\\llvm), Python, our sources and the PS2Recomp source (source\\). The
player's PC compiles only the code made from their disc (tools/build_game_dll.py): no Visual Studio, no Windows SDK,
no Microsoft download, no Git, no network.

Top-level names a launcher 0.1.2 keeps as the player's own (deps, game, generated, out, logs, build, save,
settings.json, openrecomp-release.json) never appear in the zip: such a launcher can then install and update it.
See docs/RELEASE_DOWNLOADS.md for the input lock format and release gates.
"""
import argparse
import fnmatch
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import zipfile

sys.dont_write_bytecode = True
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent / "linux")]
import linux_archive
import play_on_linux
from release_payload import checked_input, digest, files, pe_imports, safe_name, tree_digest
from build_release_runtime import RUNTIME_DLLS

ROOT = Path(__file__).resolve().parent.parent
PS2_HEAD = "eb8688b2fd191129f103a39543002c005b33409c"
FETCH = ("raylib", "imgui", "rlimgui", "sse2neon", "elfio", "toml11", "fmt", "libdwarf", "rabbitizer")
# Names a launcher 0.1.2 (and 0.1.3) protects as the player's own at the top of the T4 folder: never in the zip.
PLAYER_NAMES = {"deps", "game", "generated", "out", "logs", "build", "save", "settings.json", "openrecomp-release.json"}
TOOLS = (
    "build_game_dll.py", "build_release_runtime.py",
    "build_game.py", "net_play.py", "net_preflight.py", "player_common.py", "player_python.ps1",
    "us_tree.py", "us_tree.ps1", "us_tree.cmd",
    "build_game.ps1", "build_game_portable.ps1", "build_runtime.cmd", "build_runtime_portable.cmd",
    "build_ps2recomp_tools.cmd", "build_ps2recomp_tools_portable.cmd", "stage_generated.cmd", "cpu_needs_baseline.ps1",
    "run_game.cmd", "run_lock.ps1", "set_window_title.ps1", "iso_extract.py", "disc_image.py", "vu1_micro_from_elf.py", "t4_buildid.py",
    "toolchain_env.cmd", "t4_toolchain_clangcl.cmake", "fetch_msvc_sysroot.py",
    "prepare_portable_tree.py", "release_payload.py", "package_release.py", "release_toolchain.json",
    "net_play.ps1", "net_preflight.ps1", "collect_test_logs.ps1",
)
BAD_PARTS = {"recompdata", "game", "generated", "logs", "save", "saves", "bios", "keys", "screenshots", ".git", "__pycache__", "out", "sysroot-cache", "sysroot-work"}
BAD_NAMES = {"data.bin", "system.cnf", "ioprp243.img", "slus_203.28", "sces_508.78", "ps2entryrunner.exe",
             "register_functions.cpp", "ps2_recompiled_functions.h", "ps2_recompiled_stubs.h", "settings.json"}
BAD_SUFFIXES = {".iso", ".elf", ".irx", ".cso", ".chd", ".mcd", ".ps2", ".sav", ".log", ".gpr", ".rep", ".obj", ".o", ".pdb", ".ilk", ".key", ".keys", ".pem",
                ".suprx", ".skprx", ".self", ".vpk"}          # console modules/packages (PS2Recomp's tree carries Vita driver binaries)
# Pictures and sound/video belong to dependencies only (their logos, Tk's images), never to our own folders: a frame
# of the running game is game material.
MEDIA_SUFFIXES = {".png", ".jpg", ".jpeg", ".bmp", ".gif", ".tga", ".webp", ".dds", ".tif", ".tiff", ".wav", ".ogg", ".mp3", ".mp4", ".avi", ".mkv", ".pss"}
MEDIA_PREFIXES = ("python/", "toolchain/", "source/fetch/", "source/ps2recomp/", "deps/fetch/", "deps/ps2recomp/")
# Not release inputs: the docs folders img (pictures of the running game) and ai (internal work logs).
DOCS_SKIP = {"__pycache__", "img", "ai"}
# 0.1.6: the stage holds what build and play need, by lists: a new file of the repo never ships by itself.
# Top of the T4 folder; README.md is the player text docs/PLAYER_README.md. Tekken4.cmd starts the small launcher.
TOP_FILES = ("LICENSE", "START_HIER.txt", "Tekken4.cmd")
PLAYER_README = "docs/PLAYER_README.md"
# docs\: these and exactly one RELEASE_NOTES_<version>.md (package() wants the one of --version).
DOCS_FILES = ("KNOWN_ISSUES.md", "THIRD_PARTY.md", "LINUX_STEAM_DECK.md")
NOTES_NAME = re.compile(r"RELEASE_NOTES_[^/\\]+\.md")
# config\: the two files the recompile step reads (build_game.py: ps2_recomp.exe config/ghidra_export.toml, which
# names config/function_map.csv). The Ghidra tables and the analyzer seed are maintainer inputs only.
CONFIG_FILES = ("ghidra_export.toml", "function_map.csv")
LAUNCHER_FILES = (
    "control_languages.json", "controls_ui.py", "dialog_languages.json", "first_start.py", "languages.json",
    "problem_check.py", "problem_check_ui.py", "problem_report_ui.py", "release_sig.py", "scroll_area.py",
    "t4_cli.py", "t4_controls.py", "t4_controls_ini.py", "t4_help.py", "t4_i18n.py", "t4_launcher.pyw",
    "t4_online.py", "t4_pads.py", "t4_report.py", "t4core.py", "tab_look.py", "update_languages.json",
    "updater.py",
)
ONLINE_FILES = (
    "servers.json", "t4lobby/LICENSE", "t4lobby/SOURCE.json", "t4lobby/__init__.py",
    "t4lobby/auto_spectate.py", "t4lobby/buildid.py", "t4lobby/chat.py", "t4lobby/client.py",
    "t4lobby/compatibility.py", "t4lobby/dialogs.py", "t4lobby/fighters.py", "t4lobby/fwcheck.py",
    "t4lobby/handover.py", "t4lobby/i18n.py", "t4lobby/i18n_de.py", "t4lobby/i18n_es.py",
    "t4lobby/i18n_fr.py", "t4lobby/i18n_ja.py", "t4lobby/i18n_known.py", "t4lobby/i18n_ko.py",
    "t4lobby/i18n_pt_br.py", "t4lobby/lag.py", "t4lobby/match_driver.py", "t4lobby/nat.py",
    "t4lobby/netinfo.py", "t4lobby/notify.py", "t4lobby/padmap.py", "t4lobby/padnav.py", "t4lobby/portmap.py",
    "t4lobby/private_chat.py", "t4lobby/proto.py", "t4lobby/ranks.py", "t4lobby/report_upload.py",
    "t4lobby/servers.py", "t4lobby/sets.py", "t4lobby/spectate.py", "t4lobby/t4game.py", "t4lobby/theme.py",
    "t4lobby/tk_challenges.py", "t4lobby/tk_private_chat.py", "t4lobby/tk_ranked_chars.py",
    "t4lobby/tk_rooms.py", "t4lobby/tk_search.py", "t4lobby/tk_spectate.py", "t4lobby/tk_stats.py",
    "t4lobby/tk_tab.py", "t4lobby/tk_tour.py", "t4lobby/tk_views.py", "t4lobby/tklist.py",
    "t4lobby/tour_client.py", "t4lobby/tour_text.py", "t4lobby/winfront.py",
)
# The start program is Python's own signed pythonw.exe under the player's file name, byte for byte the staged
# python/pythonw.exe. No program of our own: virus scanners know this file. launcher/start/sitecustomize.py says what
# it does. The spelling matters: an updater swaps the top names in this order (capitals first), so the DLL, Start and
# the _pth are in place before the exe changes, and a double click works at every step of an interrupted update.
STARTER = "Tekken 4 Online.exe"
STARTER_SHA256 = "d72294fb338bc2fc8896d25a7395a4db466425427e1559e77185d5135a830681"     # pythonw.exe of Python 3.12.10
START_COPIES = {STARTER: "python/pythonw.exe", "PYTHON312.dll": "python/python312.dll",
                "VCRUNTIME140.dll": "python/vcruntime140.dll", "Start/_ctypes.pyd": "python/DLLs/_ctypes.pyd",
                "Start/libffi-8.dll": "python/DLLs/libffi-8.dll"}
START_PTH = "PYTHON312._pth"             # beside the DLL: Python looks there first
START_PTH_TEXT = "Start\\start.zip\nStart\nimport site\n"
START_ZIP = "Start/start.zip"
START_SOURCE = "launcher/start/sitecustomize.py"
START_LIBRARY = ("ctypes/__init__.py", "ctypes/_endian.py", "struct.py", "types.py")    # and the package encodings
START_FILES = (*START_COPIES, START_PTH, START_ZIP)
REQUIRED_NOTICES = {"ffmpeg-bundle", "zlib", "libjxl", "highway", "brotli", "libwebp", "libvpx", "openexr",
                    "freetype", "harfbuzz", "fribidi", "libass"}
REQUIRED_LICENSES = {"project", "python", "llvm", "ps2recomp", "ffmpeg", "microsoft-build-tools", "microsoft-windows-sdk", *FETCH}
# Paths left out of copied folders (globs on the path inside that folder, any case; a folder takes its files along).
VU_SKIP = ("test_vu_lift.py", "build_fuzz.cmd", "vulift_fuzz*.cpp")             # developer tests of the VU lifter
PS2RECOMP_SKIP = ("ps2xAnalyzer",)          # maintainer tool, never built (PS2X_BUILD_ANALYZER=OFF); SDK symbol data
PYTHON_SKIP = ("Lib/turtledemo", "Lib/pydoc_data", "Lib/lib2to3", "tcl/tk8.6/demos",
               "DLLs/_test*.pyd", "DLLs/_ctypes_test.pyd")                       # demos and CPython's own test modules
# Windows' own DLLs the shipped programs and DLLs may import; anything else must be in bin\runtime.
SYSTEM_DLLS = {"kernel32.dll", "user32.dll", "gdi32.dll", "shell32.dll", "winmm.dll", "ws2_32.dll", "opengl32.dll", "imm32.dll",
               "ole32.dll", "bcrypt.dll",
               # Patch 99c (PlayStation pads read as HID): Windows' own HID and device-setup libraries (System32)
               "hid.dll", "setupapi.dll"}
GAME_SYMBOL = re.compile(rb"(?:func_[0-9a-fA-F]{6,8}|[A-Za-z_]\w*_0x[0-9a-fA-F]{6,8})")
KNOWN_GAME_SHA256 = {"ad6526bdeb68fd741d3a35ed5cd26dec2cf611cbaaf364b89102fbe831579eb0"}
# Reviewed handwritten PAL reference source has many named guest entry points.
# Pin content, not a path exemption: edits or substituted lifted source fail again.
HANDWRITTEN_SHA256 = {"c7cec562d2550f3e73f8a11f39b8b5bd9e3da28846bb7f6575424ccead034c91"}


def scan_name(name, size):
    p = safe_name(name)
    parts = [part.lower() for part in p.parts]
    placeholder = "/".join(parts) in {
        "deps/ps2recomp/ps2xruntime/src/runner/register_functions.cpp",
        "deps/ps2recomp/ps2xruntime/include/ps2_recompiled_functions.h",
        "deps/ps2recomp/ps2xruntime/include/ps2_recompiled_stubs.h",
        "source/ps2recomp/ps2xruntime/src/runner/register_functions.cpp",
        "source/ps2recomp/ps2xruntime/include/ps2_recompiled_functions.h",
        "source/ps2recomp/ps2xruntime/include/ps2_recompiled_stubs.h",
    }
    # Rabbitizer's own sources keep enum tables in folders named "generated" (upstream, not game code).
    checked_parts = [q for q in parts if q != "generated"] if parts[:3] in (["deps", "fetch", "rabbitizer"], ["source", "fetch", "rabbitizer"]) else parts
    # The prebuilt game program (0.1.4) is the one ps2EntryRunner.exe allowed: bin/runtime, checked in prebuilt_check().
    prebuilt_program = len(parts) == 3 and parts[:2] == ["bin", "runtime"] and parts[2] in ("ps2entryrunner.exe", "ps2entryrunner-sse2.exe")
    if any(part in BAD_PARTS for part in checked_parts) or (parts[-1] in BAD_NAMES and not placeholder and not prebuilt_program) or p.suffix.lower() in BAD_SUFFIXES:
        raise ValueError("forbidden release path: " + name)
    if parts[0] in PLAYER_NAMES or "openrecomp-fgc" in parts or p.suffix.lower() in {".pfx", ".p12", ".kdbx"}:
        raise ValueError("private or non-T4 release path: " + name)
    if re.search(r"(?:slus|sces|scus|sles)[_.-]?\d{3}[_.-]?\d{2}", parts[-1]):
        raise ValueError("disc executable name: " + name)
    if re.search(r"(?:scph|ps2bios|biosdump|vu1_)[\w.-]*\.(?:bin|rom|dat)", parts[-1]):
        raise ValueError("BIOS/microcode name: " + name)
    if "screenshot" in parts[-1] or parts[-1] in {"id_rsa", "id_ed25519"}:
        raise ValueError("private/test artifact name: " + name)
    if parts[:2] in (["docs", "img"], ["docs", "ai"]):
        raise ValueError("not a release input (game pictures / internal logs): " + name)
    if p.suffix.lower() in MEDIA_SUFFIXES and not "/".join(parts).startswith(MEDIA_PREFIXES):
        raise ValueError("picture or media file outside the dependency trees: " + name)
    if re.search(r"(?:func_[0-9a-f]{6,8}|_0x[0-9a-f]{6,8})\.(?:cpp|c|h|hpp)$", parts[-1]):
        raise ValueError("lifted game source filename: " + name)
    if any(parts[i:i + 2] in (["toolchain", "msvc"], ["toolchain", "winsdk"]) for i in range(len(parts) - 1)):
        raise ValueError("Microsoft sysroot must only be fetched on the player's PC: " + name)
    approved_binary_prefix = "/".join(parts).startswith(("python/", "toolchain/llvm/", "toolchain/cmake/", "toolchain/ninja/", "deps/ffmpeg/", "bin/runtime/", "bin/tools/"))
    if p.suffix.lower() in {".bin", ".rom", ".img"} and not approved_binary_prefix:
        raise ValueError("unapproved binary data: " + name)
    # All compiled files need a narrow tool/dependency location, regardless of size.
    if p.suffix.lower() in {".exe", ".dll", ".pyd", ".lib", ".a"}:
        if not approved_binary_prefix and name not in START_COPIES:
            raise ValueError("unapproved compiled file: " + name)
    if p.suffix.lower() == ".exe" and size > 20 * 1024 * 1024 and not "/".join(parts).startswith("toolchain/llvm/"):
        raise ValueError("large executable outside LLVM: " + name)
    if size > 2 * 1024 ** 3:
        raise ValueError("unexpectedly large release member: " + name)


def scan_stream(name, size, stream, reference_hashes, depth=0):
    scan_name(name, size)
    h = hashlib.sha256()
    symbols = set()
    tail = b""
    first = b""
    archive = io.BytesIO() if name.lower().endswith(".zip") else None
    if archive is not None and size > 256 * 1024 * 1024:
        raise ValueError("nested archive exceeds 256 MiB scan budget: " + name)
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        h.update(block)
        if len(first) < 0x9000:
            first += block[:0x9000 - len(first)]
        if len(symbols) < 64:
            symbols.update(GAME_SYMBOL.findall(tail + block))
        if re.search(rb"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----", tail + block):
            raise ValueError("private key material: " + name)
        tail = block[-256:]
        if archive is not None:
            archive.write(block)
    if first.startswith((b"\x7fELF", b"\x7fPKG", b"SCE\0")) or first[0x8001:0x8006] == b"CD001":
        raise ValueError("disc/ELF/PKG/console module content: " + name)
    if first.startswith((b"MZ", b"!<arch>\n")) and Path(name).suffix.lower() not in {".exe", ".dll", ".pyd", ".lib", ".a"}:
        raise ValueError("disguised compiled binary: " + name)
    if h.hexdigest() in reference_hashes | KNOWN_GAME_SHA256:
        raise ValueError("byte-identical game content: " + name)
    if len(symbols) >= 64 and h.hexdigest() not in HANDWRITTEN_SHA256:
        raise ValueError("dense lifted game function names: " + name)
    if Path(name).name.lower() in {"register_functions.cpp", "ps2_recompiled_functions.h", "ps2_recompiled_stubs.h"} and (symbols or size > 65536):
        raise ValueError("upstream placeholder contains generated game declarations: " + name)
    # FFmpeg's bundled zip and Python stdlib zip receive the same content checks.
    if archive is not None:
        if depth >= 2:
            raise ValueError("nested archive exceeds scan depth: " + name)
        archive.seek(0)
        with zipfile.ZipFile(archive) as z:
            scan_zip(z, reference_hashes, prefix=name + "!", depth=depth + 1)
    return h.hexdigest()


def scan_zip(z, reference_hashes, prefix="", depth=0, wrapper=""):
    seen = set()
    hashes = {}
    total = 0
    for member in z.infolist():
        safe_name(member.filename)
        if not member.filename.startswith(wrapper):
            raise ValueError("unexpected file outside the release folder: " + member.filename)
        name = member.filename[len(wrapper):]
        key = member.filename.replace("\\", "/").casefold()
        if key in seen:
            raise ValueError("duplicate/case-colliding zip member: " + key)
        seen.add(key)
        if (member.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValueError("zip symlink: " + member.filename)
        if not member.is_dir():
            total += member.file_size
            if total > 4 * 1024 ** 3:
                raise ValueError("archive exceeds 4 GiB scan budget")
            with z.open(member) as stream:
                # Prefix is diagnostic only; nested members still obey the same path rules.
                hashes[name] = scan_stream(prefix + name, member.file_size, stream, reference_hashes, depth)
    return hashes


def scan_layout(names):
    """docs/ and config/ of a stage hold only their lists: a doc that is not one of DOCS_FILES or the one
    RELEASE_NOTES_*.md, or a config file not in CONFIG_FILES, is refused. Names are relative to the T4 folder."""
    notes = []
    for name in names:
        parts = name.replace("\\", "/").split("/")
        top = parts[0].casefold()
        if top in ("launcher", "online"):
            allowed = LAUNCHER_FILES if top == "launcher" else ONLINE_FILES
            if name not in {top + "/" + item for item in allowed}:
                raise ValueError("unlisted launcher or lobby file: " + name)
        if top == "start" and name not in START_FILES:
            raise ValueError("unlisted file of the start program: " + name)
        if top == "config" and (len(parts) != 2 or parts[1] not in CONFIG_FILES):
            raise ValueError("config file not on the release list: " + name)
        if top == "docs":
            if len(parts) == 2 and parts[1] in DOCS_FILES:
                continue
            if len(parts) == 2 and NOTES_NAME.fullmatch(parts[1]):
                notes.append(name)
                continue
            raise ValueError("doc not on the release list: " + name)
    if len(notes) > 1:
        raise ValueError("more than one release notes file: " + ", ".join(sorted(notes)))


def scan(path):
    references = set()
    disc = ROOT / "game" / "disc"
    if disc.is_dir():
        references = {digest(p) for p in files(disc)}
    path = Path(path)
    if path.is_file():
        with zipfile.ZipFile(path) as z:
            names = [m.filename for m in z.infolist() if not m.is_dir()]
            wrapper = next((n.partition("/")[0] + "/" for n in names if n.startswith("Tekken4-Online-v") and "/" in n), "")
            scan_layout([n.removeprefix(wrapper) for n in names])
            hashes = scan_zip(z, references, wrapper=wrapper)
            if wrapper:
                verify_sums(hashes, z.read(wrapper + "SHA256SUMS"))
    else:
        if not path.is_dir():
            raise ValueError("scan input must be an existing directory or zip: " + str(path))
        found = list(files(path))
        scan_layout([file.relative_to(path).as_posix() for file in found])
        seen = set()
        for file in found:
            name = file.relative_to(path).as_posix()
            if name.casefold() in seen:
                raise ValueError("case-colliding release path: " + name)
            seen.add(name.casefold())
            with file.open("rb") as stream:
                scan_stream(name, file.stat().st_size, stream, references)


def path_skipped(rel, patterns):
    """True when `rel` (a path inside a copied folder) or one of its parent folders matches a glob of `patterns`."""
    parts = PurePosixPath(str(rel).replace("\\", "/")).parts
    prefixes = ["/".join(parts[:i]).casefold() for i in range(1, len(parts) + 1)]
    return any(fnmatch.fnmatchcase(prefix, pattern.casefold()) for pattern in patterns for prefix in prefixes)


def copy_tree(src, dst, skip=(), skip_suffixes=(), skip_paths=()):
    for path in files(src):
        rel = path.relative_to(src)
        if any(part.lower() in skip for part in rel.parts) or path.suffix.lower() in skip_suffixes:
            continue
        if skip_paths and path_skipped(rel.as_posix(), skip_paths):
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)


def private_python(src, dst):
    """Full python.org install/layout, never the embeddable distribution."""
    required = ("python.exe", "pythonw.exe", "Lib/tkinter/__init__.py", "DLLs/_tkinter.pyd", "LICENSE.txt")
    for name in required:
        if not (src / name).is_file():
            raise ValueError("private Python requires tkinter/Tcl-Tk and licence: " + name)
    if not (src / "tcl").is_dir():
        raise ValueError("private Python has no tcl directory")
    # Only standard library/runtime files. Site packages and user hooks cannot enter the zip.
    for path in files(src):
        rel = path.relative_to(src)
        if any(part.lower() in {"site-packages", "__pycache__", "test", "tests", "idlelib", "ensurepip"} for part in rel.parts):
            continue
        if path_skipped(rel.as_posix(), PYTHON_SKIP):
            continue
        if rel.parts[0] not in {"Lib", "DLLs", "tcl"} and len(rel.parts) != 1:
            continue
        if len(rel.parts) == 1 and not (path.suffix.lower() in {".exe", ".dll", ".txt"}):
            continue
        if path.suffix.lower() in {".pyc", ".pdb"}:
            continue
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    dlls = list(dst.glob("python3[0-9][0-9].dll"))
    if len(dlls) != 1:
        raise ValueError("expected exactly one versioned CPython DLL")
    (dst / (dlls[0].stem + "._pth")).write_text(".\nLib\nDLLs\n", encoding="ascii")


def start_members(stage, root=ROOT):
    """Contents of Start/start.zip: our one file and the parts of the staged Python library it needs."""
    library = Path(stage) / "python" / "Lib"
    names = [*START_LIBRARY, *("encodings/" + p.name for p in sorted((library / "encodings").glob("*.py")))]
    members = {name: (library / name).read_bytes() for name in names}
    members["sitecustomize.py"] = (Path(root) / START_SOURCE).read_bytes().replace(b"\r\n", b"\n")
    return dict(sorted(members.items()))


def add_starter(stage, root=ROOT):
    """Make the start program from the staged python folder."""
    stage = Path(stage)
    (stage / "Start").mkdir()
    for name, source in START_COPIES.items():
        shutil.copyfile(stage / source, stage / name)
    (stage / START_PTH).write_bytes(START_PTH_TEXT.encode("ascii"))
    with zipfile.ZipFile(stage / START_ZIP, "x", zipfile.ZIP_STORED) as z:
        for name, data in start_members(stage, root).items():
            z.writestr(zipfile.ZipInfo(name), data)     # fixed time stamp: same input, same bytes
    check_starter(stage, root)


def check_starter(stage, root=ROOT):
    stage = Path(stage)
    for name, source in START_COPIES.items():
        if digest(stage / name) != digest(stage / source):
            raise ValueError(f"{name} is not the staged {source}")
    if digest(stage / STARTER) != STARTER_SHA256:
        raise ValueError(STARTER + " is not the reviewed pythonw.exe (STARTER_SHA256)")
    if (stage / START_PTH).read_bytes() != START_PTH_TEXT.encode("ascii"):
        raise ValueError("changed file of the start program: " + START_PTH)
    with zipfile.ZipFile(stage / START_ZIP) as z:
        if {n: z.read(n) for n in z.namelist()} != start_members(stage, root):
            raise ValueError("changed file of the start program: " + START_ZIP)


def python_self_test(stage):
    env = {k: v for k, v in os.environ.items() if k.upper() not in {"PATH", "PYTHONPATH", "PYTHONHOME", "TCL_LIBRARY", "TK_LIBRARY"}}
    env["PATH"] = str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32")
    code = "import sys, pathlib, tkinter, ssl, ctypes, json, zlib; p=pathlib.Path(sys.executable).parent.resolve(); assert sys.flags.isolated; assert all(pathlib.Path(x).resolve().is_relative_to(p) for x in sys.path); t=tkinter.Tk(); t.withdraw(); t.update(); t.destroy(); print('private Python/Tk OK')"
    subprocess.run([str(stage / "python" / "python.exe"), "-I", "-B", "-c", code], cwd=stage, env=env, check=True)


def prebuilt_check(bin_dir):
    """The prebuilt program must be the game-DLL host (patch 99): it loads ps2_game.dll and carries no game code."""
    for name in ("ps2EntryRunner.exe", "ps2EntryRunner-sse2.exe"):
        data = (bin_dir / "runtime" / name).read_bytes()
        if b"ps2_game_dll_init" not in data or b"ps2_game.dll" not in data.replace(b"\0", b""):
            raise ValueError(f"bin/runtime/{name} is not a game-DLL runtime (PS2X_GAME_DLL)")
        if len(data) > 20 * 1024 * 1024:
            raise ValueError(f"bin/runtime/{name} is too large for a runtime without game code")
    if not (bin_dir / "tools" / "ps2_recomp.exe").is_file():
        raise ValueError("bin/tools/ps2_recomp.exe is missing")
    # Exactly the DLLs the program loads: none missing (it would not start), none extra (each needs its notice).
    have = {p.name.lower(): p for p in (bin_dir / "runtime").glob("*.dll")}
    want = {name.lower() for name in RUNTIME_DLLS}
    if set(have) != want:
        raise ValueError("bin/runtime DLLs differ from RUNTIME_DLLS: missing " + (", ".join(sorted(want - set(have))) or "none")
                         + "; extra " + (", ".join(sorted(set(have) - want)) or "none"))
    for path in [bin_dir / "runtime" / "ps2EntryRunner.exe", bin_dir / "runtime" / "ps2EntryRunner-sse2.exe", *have.values()]:
        unknown = pe_imports(path) - want - SYSTEM_DLLS
        if unknown:
            raise ValueError(f"bin/runtime/{path.name} loads a DLL that is not shipped: " + ", ".join(sorted(unknown)))


def prune_dlls(bin_dir):
    """A bin folder reused from an earlier package (--bin) had all 28 DLLs of the FFmpeg zip: keep the ones loaded."""
    want = {name.lower() for name in RUNTIME_DLLS}
    for path in (bin_dir / "runtime").glob("*.dll"):
        if path.name.lower() not in want:
            path.unlink()                      # a copy inside the new staging folder, never an input


def llvm_subset(src, dst):
    """What the player's PC needs of LLVM: clang-cl, lld-link and clang's own headers (no import librarian, no
    resource compiler, no sanitizer runtimes)."""
    for name in ("clang-cl.exe", "lld-link.exe"):
        (dst / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "bin" / name, dst / "bin" / name)
    headers = sorted((src / "lib" / "clang").glob("*/include"))
    if len(headers) != 1:
        raise ValueError("expected one clang resource include folder in the LLVM input")
    copy_tree(headers[0], dst / headers[0].relative_to(src))


def config_names_used(root=ROOT):
    """The config/ files config/ghidra_export.toml names (the recompile step reads them besides the toml)."""
    text = (Path(root) / "config" / "ghidra_export.toml").read_text(encoding="utf-8")
    return sorted({m.group(1) for m in re.finditer(r'"config/([^"/\\]+)"', text)})


def own_files(root, version):
    """Our part of the stage as (source file, path in the T4 folder), from the lists above. A listed file that is
    missing, or a config file the toml names that is not listed, stops packaging before anything is written."""
    root = Path(root)
    if not re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]*", version or ""):
        raise ValueError("invalid release version: " + str(version))
    listed = [(name, name) for name in TOP_FILES] + [(PLAYER_README, "README.md")]
    listed += [("docs/" + name, "docs/" + name) for name in (*DOCS_FILES, f"RELEASE_NOTES_{version}.md")]
    listed += [("config/" + name, "config/" + name) for name in CONFIG_FILES]
    listed += [("launcher/" + name, "launcher/" + name) for name in LAUNCHER_FILES]
    listed += [("online/" + name, "online/" + name) for name in ONLINE_FILES]
    listed.append(("launcher/NOTICE.txt", "LICENSES/t4-launcher.txt"))
    listed += [("tools/" + name, "tools/" + name) for name in TOOLS]
    missing = [src for src in (*(src for src, _ in listed), START_SOURCE) if not (root / src).is_file()]
    if missing:
        raise ValueError("missing release files: " + ", ".join(missing))
    unlisted = [name for name in config_names_used(root) if name not in CONFIG_FILES]
    if unlisted:
        raise ValueError("config/ghidra_export.toml names files that are not on the release list: " + ", ".join(unlisted))
    result = [(root / src, dst) for src, dst in listed]
    # patches\*.patch only, unchanged bytes (patches\debug is a maintainer aid: not in the receipt, not applied).
    patches = sorted((root / "patches").glob("*.patch"))
    if not patches:
        raise ValueError("missing release files: patches/*.patch")
    result += [(path, "patches/" + path.name) for path in patches]
    # runtime\pal is the PAL cousin's reference source; the US build never stages it (0.1.2 zip had none).
    for folder, skip, skip_paths in (("runtime", {"__pycache__", "pal"}, ()), ("tools/vu", {"__pycache__"}, VU_SKIP),
                                     ("tools/gamedll", {"__pycache__"}, ())):
        for path in files(root / folder):
            rel = path.relative_to(root / folder)
            if any(part.lower() in skip for part in rel.parts) or path_skipped(rel.as_posix(), skip_paths):
                continue
            result.append((path, folder + "/" + rel.as_posix()))
    return result


def verify_sums(hashes, data):
    """Accept either CRLF or LF. Require one entry per payload file, including the two standalone additions."""
    expected = sorted(value + "  " + name for name, value in hashes.items() if name != "SHA256SUMS")
    if sorted(data.decode("utf-8").splitlines()) != expected:
        raise ValueError("SHA256SUMS does not match the payload")


def checksum_bytes(hashes):
    return "".join(value + "  " + name + "\n" for name, value in sorted(hashes.items())).encode("utf-8")


def write_bundle(archive, stage, payload, launcher, version):
    """Use the verified launcher snapshot and only the checked T4 payload."""
    with zipfile.ZipFile(archive, "x", zipfile.ZIP_DEFLATED) as out:
        launcher.add_to(out, version, stage / "SHA256SUMS")
        for name, path in payload.items():
            out.write(path, "T4/" + name)
        out.write(stage / "SHA256SUMS", "T4/SHA256SUMS")
    # The launcher bytes are checked separately. Check every T4 byte against its receipt.
    with zipfile.ZipFile(archive) as z:
        hashes = {}
        for entry in z.infolist():
            if entry.filename.startswith("T4/"):
                with z.open(entry) as stream:
                    hashes[entry.filename[3:]] = hashlib.file_digest(stream, "sha256").hexdigest()
        verify_sums(hashes, z.read("T4/SHA256SUMS"))


def launcher_input(folder, rehearsal):
    if folder is not None:
        from launcher_release import checked_launcher
        return checked_launcher(folder, rehearsal=rehearsal)
    if rehearsal:
        raise ValueError("--rehearsal requires --launcher-release")


def release_archives(stage, destination, launcher_release=None, *, rehearsal=False):
    _release_archives(stage, destination, launcher_input(launcher_release, rehearsal))


def _release_archives(stage, destination, launcher):
    """Package an already reviewed and scanned T4 stage without changing it or its input lock."""
    stage, destination = stage.resolve(), destination.resolve()
    if destination.is_relative_to(stage):
        raise ValueError("release output must be outside the T4 stage")
    info = json.loads((stage / "release.json").read_text(encoding="utf-8"))
    version = info["version"]
    if info.get("package") != "bundle" or not re.fullmatch(r"\d+\.\d+\.\d+(?:-[a-zA-Z0-9.]+)?", version):
        raise ValueError("expected release.json for a versioned T4 bundle stage")
    # A tag suffix is part of the signed version. The release flag never changes an asset name.
    wrapper = f"Tekken4-Online-v{version}/"
    standalone = destination / (wrapper[:-1] + "-Windows-x64.zip")
    bundle = destination / f"OpenRecomp-Tekken4-v{version}.zip"
    linux = destination / linux_archive.name_for(standalone.name)       # the same files as the standalone zip
    outputs = [bundle, standalone, linux] if launcher else [standalone, linux]
    sums = destination / "SHA256SUMS"
    if any(p.exists() for p in [*outputs, sums, destination / "SHA256SUMS.sig"]):
        raise ValueError("release files must be new, before signing")
    payload = {p.relative_to(stage).as_posix(): p for p in files(stage)}
    receipt = payload.pop("SHA256SUMS")
    required = {"LICENSES/" + n + ".txt" for n in REQUIRED_NOTICES | REQUIRED_LICENSES}
    required.update("launcher/" + name for name in LAUNCHER_FILES)
    required.update("online/" + name for name in ONLINE_FILES)
    scan_layout(payload)
    required.update((*TOP_FILES, *START_FILES, "LICENSES/t4-launcher.txt", "README.md", "python/python.exe", "python/pythonw.exe", "tools/build_game.py",
                     "tools/build_game.ps1", "docs/THIRD_PARTY.md", f"docs/RELEASE_NOTES_{version}.md"))
    if missing := required - payload.keys():
        raise ValueError("missing release files: " + ", ".join(sorted(missing)))
    prebuilt_check(stage / "bin")
    check_starter(stage)
    hashes = {name: digest(path) for name, path in payload.items()}
    # A copied stage can otherwise pass its own checksums and fail the player's fork step.
    marker = json.loads((stage / "source/ps2recomp/.t4-vendored.json").read_bytes())
    patches = [{"name": p.name, "sha256": hashes["patches/" + p.name]}
               for p in sorted((stage / "patches").glob("*.patch"))]
    if not patches or marker.get("head") != PS2_HEAD or marker.get("patches") != patches:
        raise ValueError("vendored source does not match the release patches")
    verify_sums(hashes, receipt.read_bytes())
    info["package"] = "standalone"
    additions = {"release.json": (json.dumps(info, indent=2) + "\n").encode("utf-8"),
                 "recomplauncher.json": (ROOT / "recomplauncher.json").read_bytes(), "README.txt": (ROOT / "README.txt").read_bytes(),
                 play_on_linux.NAME: play_on_linux.text("t4")}
    if payload.keys() & (additions.keys() - {"release.json"}):
        raise ValueError("standalone additions must not already exist in the T4 stage")
    for name, data in additions.items():
        hashes[name] = hashlib.sha256(data).hexdigest()
    destination.mkdir(parents=True, exist_ok=True)
    if launcher:
        write_bundle(bundle, stage, payload, launcher, version)
    with zipfile.ZipFile(standalone, "x", zipfile.ZIP_DEFLATED) as z:
        for name, path in payload.items():
            if name not in additions:
                z.write(path, wrapper + name)
        for name, data in additions.items():
            entry = zipfile.ZipInfo(wrapper + name)
            entry.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(play_on_linux.zip_entry(entry) if name == play_on_linux.NAME else entry, data)
        z.writestr(wrapper + "SHA256SUMS", checksum_bytes(hashes))
    scan(standalone)
    linux_archive.make(standalone, linux)
    linux_archive.check(standalone, linux)
    with sums.open("xb") as stream:
        stream.write(checksum_bytes({p.name: digest(p) for p in outputs}))
    print("Release files:", *outputs, sums, sep="\n", flush=True)


def package(a):
    launcher = launcher_input(a.launcher_release, a.rehearsal)
    lock = json.loads(a.inputs.read_text(encoding="utf-8"))
    stage = a.stage.resolve()
    archive = a.zip.resolve()
    if stage.exists() or archive.exists():
        raise ValueError("stage and zip must both be new paths; nothing is deleted or overwritten")
    if stage == ROOT or ROOT.is_relative_to(stage) or archive.is_relative_to(stage):
        raise ValueError("unsafe staging/output location")
    # docs/THIRD_PARTY.md (provenance inventory), the notes of this version, the player README: all required.
    ours = own_files(ROOT, a.version)
    # Validate every input before writing the staging directory.
    dirs = {name: checked_input(lock[name], directory=True) for name in ("python", "ps2recomp", "llvm", "cmake", "ninja")}
    sources = {name: checked_input(lock["fetch"][name], directory=True) for name in FETCH}
    ffmpeg = checked_input(lock["ffmpeg"])
    sysroot_lock = checked_input(lock["sysroot_lock"])
    sysroot_data = json.loads(sysroot_lock.read_text(encoding="utf-8"))
    if sysroot_data.get("schema") != 1 or sysroot_data.get("architecture") != "x64" or not sysroot_data.get("payloads") or sysroot_data.get("license_reviewed") is not True:
        raise ValueError("reviewed x64 Microsoft payload lock is required")
    licenses = {name: checked_input(record) for name, record in lock["licenses"].items()}
    # cmake/ninja build the program here and are not shipped; the program links Microsoft's static C/C++ runtime
    # (their texts stay in LICENSES); LLVM's clang-cl/lld-link are shipped.
    # The notices of the libraries inside the FFmpeg bundle are ours to keep right: tools/release_notices (they replace
    # a lock entry of the same name; SDL2 is no longer shipped).
    notices = {p.stem: p for p in sorted((ROOT / "tools" / "release_notices").glob("*.txt"))}
    if not REQUIRED_NOTICES.issubset(notices):
        raise ValueError("missing tools/release_notices texts: " + ", ".join(sorted(REQUIRED_NOTICES - notices.keys())))
    if not REQUIRED_LICENSES.issubset(licenses):
        raise ValueError("missing licence texts: " + ", ".join(sorted(REQUIRED_LICENSES - licenses.keys())))
    pins = json.loads((ROOT / "tools" / "release_toolchain.json").read_text(encoding="utf-8"))
    for name in ("llvm", "cmake", "ninja"):
        receipt = json.loads((dirs[name] / ".t4-payload.json").read_text(encoding="utf-8"))
        if receipt["sha256"] != pins[name]["sha256"] or receipt["tree_sha256"] != tree_digest(dirs[name]):
            raise ValueError("tool payload differs from verified archive: " + name)
    marker = json.loads((dirs["ps2recomp"] / ".t4-vendored.json").read_text(encoding="utf-8"))
    patches = [{"name": p.name, "sha256": digest(p)} for p in sorted((ROOT / "patches").glob("*.patch"))]
    if marker.get("head") != PS2_HEAD or marker.get("patches") != patches:
        raise ValueError("vendored PS2Recomp must attest the exact pinned head and all current patches")
    if not a.sysroot or not (Path(a.sysroot) / "sysroot.json").is_file() or not a.work:
        raise ValueError("--sysroot (Microsoft headers/libraries for the program build) and --work are required")
    work = Path(a.work).resolve()
    if work.exists() and any(work.iterdir()):
        raise ValueError("--work must be a new or empty folder")
    stage.mkdir(parents=True)
    # Include only reviewed source files. Build the native starter separately.
    for source, name in ours:
        target = stage / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    private_python(dirs["python"], stage / "python")
    llvm_subset(dirs["llvm"], stage / "toolchain" / "llvm")
    # Omit checkout metadata/build directories without modifying the supplied tree.
    # A source tree contaminated with staged game code still fails the final scan.
    # PS2Recomp's tree carries five prebuilt PS Vita driver modules (ps2xRuntime/vita/module/*.suprx): unused on
    # Windows, no licence text with them -- never copied (the scanner refuses them too). ps2xAnalyzer is never built.
    copy_tree(dirs["ps2recomp"], stage / "source" / "ps2recomp", {".git", "out", "generated", "__pycache__"}, {".suprx", ".skprx"},
              PS2RECOMP_SKIP)
    for name, path in sources.items():
        copy_tree(path, stage / "source" / "fetch" / name, {".git", "out", "build", "__pycache__"})
    (stage / "LICENSES").mkdir(exist_ok=True)
    for name, path in licenses.items():
        if not re.fullmatch(r"[a-z0-9_-]+", name):
            raise ValueError("invalid licence component name: " + name)
        if name in ("cmake", "ninja", "vu1_generator", "sdl2") or name in notices:
            continue                       # not shipped any more (0.1.4; SDL2: this clean-up), or our own text below
        shutil.copy2(path, stage / "LICENSES" / (name + ".txt"))
    for name, path in notices.items():
        shutil.copy2(path, stage / "LICENSES" / (name + ".txt"))
    from prepare_portable_tree import prepare
    prepare(stage, stage / "source" / "ps2recomp")
    # The game program, compiled here from exactly that prepared source (tools/build_release_runtime.py).
    if a.bin:
        # The program of an earlier package of the same runtime sources (its build is not byte-reproducible: PE time
        # stamps), reused so a fix outside the program keeps every player's build id. Checked like a fresh one.
        copy_tree(Path(a.bin), stage / "bin")
        prune_dlls(stage / "bin")
        prebuilt_check(stage / "bin")
    import build_release_runtime
    lic = work / "licenses"
    lic.mkdir(parents=True)
    for name in ("microsoft-build-tools", "microsoft-windows-sdk"):
        shutil.copy2(licenses[name], lic / (name + ".txt"))
    code = 0 if a.bin else build_release_runtime.main(["--work", str(work / "build"), "--tree", str(stage / "source" / "ps2recomp"),
                                       "--fetch", str(sources["raylib"].parent),
                                       "--ffmpeg", str(ffmpeg), "--python", str(dirs["python"]), "--llvm", str(dirs["llvm"]),
                                       "--cmake", str(dirs["cmake"]), "--ninja", str(dirs["ninja"]), "--sysroot", str(a.sysroot),
                                       "--sysroot-lock", str(sysroot_lock), "--licenses", str(lic), "--out", str(stage / "bin")])
    if code:
        raise ValueError("building the game program failed")
    prebuilt_check(stage / "bin")
    (stage / "toolchain" / "toolchain.json").write_text(json.dumps({k: v for k, v in pins.items() if k in ("schema", "platform", "verified_metadata_date", "llvm")}, indent=2) + "\n", encoding="utf-8")
    bad = sorted(p.name for p in stage.iterdir() if p.name.lower() in PLAYER_NAMES)
    if bad:
        raise ValueError("the T4 folder must not carry a player's name (launcher 0.1.2 refuses it): " + ", ".join(bad))
    # Strip maintainer paths from public provenance; retain exact digests, source and version.
    def public(value):
        if isinstance(value, dict):
            return {k: public(v) for k, v in value.items() if k != "path"}
        return value
    (stage / "release.json").write_text(json.dumps({"version": a.version, "package": "bundle", "path": "C", "runtime": "prebuilt",
                                                    "min_launcher": a.min_launcher, "inputs": public(lock)}, indent=2) + "\n", encoding="utf-8")
    add_starter(stage)
    python_self_test(stage)
    scan(stage)
    sums = "".join(digest(p) + "  " + p.relative_to(stage).as_posix() + "\n" for p in files(stage))
    (stage / "SHA256SUMS").write_text(sums, encoding="utf-8")
    archive.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for path in files(stage):
            z.write(path, path.relative_to(stage).as_posix())
    scan(archive)
    checksum = archive.with_name(archive.name + ".sha256")
    with checksum.open("x", encoding="ascii") as f:
        f.write(digest(archive) + "  " + archive.name + "\n")
    print("Staged, private-Python-tested, scanned folder and zip:", archive)
    _release_archives(stage, a.standalone_dir or archive.parent, launcher)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--scan-only", type=Path, help="scan a folder or zip, write nothing")
    p.add_argument("--standalone-from", type=Path, help="reuse a checked T4 bundle stage with its SHA256SUMS")
    p.add_argument("--standalone-dir", type=Path, help="destination for release files, defaults to the --zip folder")
    p.add_argument("--launcher-release", type=Path, help="also make the bundle using a signed OpenRecomp-FGC 0.1.12 release folder")
    p.add_argument("--rehearsal", action="store_true", help="allow a missing launcher signature and mark the bundle as unsigned")
    p.add_argument("--hash-tree", type=Path, help="print a local input directory digest, write nothing")
    p.add_argument("--inputs", type=Path, help="reviewed local input lock JSON")
    p.add_argument("--stage", type=Path)
    p.add_argument("--zip", type=Path)
    p.add_argument("--version")
    p.add_argument("--sysroot", help="Microsoft headers/libraries (msvc, winsdk, sysroot.json) for building the program here")
    p.add_argument("--work", type=Path, help="new folder for building the program")
    p.add_argument("--min-launcher", default="0.1.2", help="oldest OpenRecomp-FGC that can install and build this release")
    p.add_argument("--bin", type=Path, help="reuse this bin folder (an earlier package's, same runtime sources) instead of building it")
    a = p.parse_args()
    try:
        if a.scan_only:
            scan(a.scan_only)
            print("Release scan passed:", a.scan_only)
        elif a.standalone_from:
            if not a.standalone_dir:
                p.error("--standalone-from requires --standalone-dir")
            scan(a.standalone_from)
            release_archives(a.standalone_from, a.standalone_dir, a.launcher_release, rehearsal=a.rehearsal)
        elif a.hash_tree:
            print(tree_digest(a.hash_tree))
        else:
            if not all((a.inputs, a.stage, a.zip, a.version, a.sysroot, a.work)):
                p.error("packaging requires --inputs, --stage, --zip, --version, --sysroot and --work")
            package(a)
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, subprocess.CalledProcessError) as e:
        print("ERROR:", e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
