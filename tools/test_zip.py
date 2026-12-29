"""Make the Sunday source test zip from this working tree, without Git or builds.

The catalog deliberately includes the CLI build and online test inputs only.
Maintainer notes, local tools/dependencies and local game outputs do not ship.
Every selected byte is checked with publish_source before creating an archive.
"""
import argparse
import hashlib
from datetime import datetime
import os
from pathlib import Path
import sys
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import publish_source
from package_release import LAUNCHER_FILES, ONLINE_FILES


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = ("config", "runtime", "patches")
ROOT_FILES = (
    "LICENSE", "TEST_ONLINE_DE.txt", "docs/THIRD_PARTY.md", "Tekken4.cmd",
    "launcher/NOTICE.txt",
    "docs/PYTHON_PLAYER_PATHS.md",
)
# Folders inside SOURCE_DIRS that the US build never reads, left out by exact path (nothing else is filtered).
# runtime/pal holds the parked PAL (SCES-50878) camera log: tools/stage_generated.cmd copies only
# runtime/*_overrides.cpp (not recursive) and tools/gfx_stage.py skips runtime/pal, so a US build never sees it.
NOT_SHIPPED_DIRS = ("runtime/pal",)
TOOLS = (
    "build_game.py", "net_play.py", "net_preflight.py", "player_common.py", "player_python.ps1", "us_tree.py",
    "build_game.ps1", "build_game_portable.ps1", "build_runtime.cmd", "build_runtime_portable.cmd",
    "build_ps2recomp_tools.cmd", "build_ps2recomp_tools_portable.cmd", "stage_generated.cmd", "cpu_needs_baseline.ps1",
    "run_game.cmd", "run_lock.ps1", "set_window_title.ps1", "iso_extract.py", "vu1_micro_from_elf.py",
    "t4_buildid.py", "toolchain_env.cmd", "t4_toolchain_clangcl.cmake", "fetch_msvc_sysroot.py",
    "release_payload.py", "net_play.ps1", "net_preflight.ps1", "collect_test_logs.ps1",
    "make_test_zip.ps1", "test_zip.py", "publish_source.py", "package_release.py", "build_release_runtime.py", "us_tree.ps1", "us_tree.cmd",
    "vu/vu_lift.py", "vu/vu_isa.py", "vu/build_fuzz.cmd", "vu/vulift_fuzz.cpp", "vu/vulift_fuzz_stubs.cpp",
)
MAX_FILE_SIZE = 32 * 1024 * 1024


def _walk_error(error):
    raise error


# Exact, reviewed client files in the local source test kit only. These contain
# translated password prompts, host variables, example paths, SOAP namespaces,
# routing and discovery constants, and the public lobby / support addresses.
# Any byte change (except checkout line endings) requires a fresh review.
REVIEWED_CLIENT = {
    # Default Windows system directory if SystemRoot is unset.
    "tools/package_release.py": (
        "b29c96980b6ba60f9a17ed54a07850bd624d45d241917645adbde4d25778665e",
        ("personal or machine-specific path",)),
    "launcher/t4_launcher.pyw": (
        "158336d95a76ee2c5ff601a605991d00d8fbc8f322e0bdc27179ad69af037215",
        ('unreviewed server URL',)),
    "launcher/t4_online.py": (
        "d84cb465a345b8cfc3d8f9294a4b3b611269b81cfdfbc7978f9fbf1f254d8871",
        ('server hostname assignment',)),
    "online/servers.json": (
        "60426d82c157e053f67af725b4e3f8f667c278a041937a73ce8582c11874f90b",
        ('literal network address',)),
    "online/t4lobby/client.py": (
        "11dbe7e30087bb1b723d44cf3804160ea8d68f6a91075551987c047cf0842432",
        ('server hostname assignment',)),
    "online/t4lobby/fwcheck.py": (
        "d5eaae49fdd40e91096646414af7f4a1151cc1e01e5d778e7190f20384164c19",
        ('personal or machine-specific path',)),
    "online/t4lobby/i18n_de.py": (
        "e9871d06af2cc661df0601add64e0f6faf7fa0bb3683a1f3b403b2049253b0b8",
        ('credential or private key content',)),
    "online/t4lobby/i18n_es.py": (
        "0b6479f88d4b0dd45702684c8a6d725949454494b5f261e4120707f0a0f7c614",
        ('credential or private key content',)),
    "online/t4lobby/i18n_fr.py": (
        "7c5878a1a4a2d9d628639acdddc31765c54fe08a4fca6beb541f82011199bf89",
        ('credential or private key content',)),
    "online/t4lobby/i18n_ja.py": (
        "b28cb1c242ed0b3eb88c1a3fa23820358b887e59349608e7ba22bec32980c5f0",
        ('credential or private key content',)),
    "online/t4lobby/i18n_ko.py": (
        "6dc6151f9516a629f4e3ec40ab06ae73f5f4297806233ae2ed3a65560bca16d5",
        ('credential or private key content',)),
    "online/t4lobby/i18n_pt_br.py": (
        "ee99ff8b7701872ab7568f3b9ea0016758dc972c23f8b349939856bf177bf975",
        ('credential or private key content',)),
    "online/t4lobby/netinfo.py": (
        "fc0cc2339d7539f2494433b5a4f459a977fb51d454c47d78f7fb130cfba9c429",
        ('literal network address',)),
    "online/t4lobby/portmap.py": (
        "eeb93a38ed751137b6e33ab881d9d3e4ced6f468a5dafff58b78af218c25c56c",
        ('personal or machine-specific path', 'literal network address', 'unreviewed server URL')),
    "online/t4lobby/servers.py": (
        "15fc92f0a0bf10699780f4692c91825b7e5c4946c6b6eff774c4e65f50f992ee",
        ('server hostname assignment',)),
    "online/t4lobby/tk_rooms.py": (
        "fe2afae25b54d9aa3becfb56ca9ac547b4ffe72f406195741931a58675a6dfcb",
        ('credential or private key content',)),
    "online/t4lobby/tk_tab.py": (
        "995b4d2709bb5f5c2cb116cc8cead2aabc49db2c0ee1022a1364f2dfe40107fa",
        ('credential or private key content',)),
}


def source_findings(name, data):
    reasons = publish_source.scan_file(name, data)
    if reasons and name in REVIEWED_CLIENT:
        expected, reviewed = REVIEWED_CLIENT[name]
        if hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == expected:
            return [reason for reason in reasons if reason not in reviewed]
    return reasons


def scan_entries(entries):
    """Validate an iterable of (archive name, bytes); return unchanged entries."""
    checked = []
    findings = []
    seen = {}
    for name, data in entries:
        path = publish_source.safe_name(name)
        for count in range(1, len(path.parts) + 1):
            prefix = "/".join(path.parts[:count])
            previous = seen.setdefault(prefix.casefold(), prefix)
            if previous != prefix:
                raise ValueError("case-colliding source paths")
        if any(name == previous for previous, _ in checked):
            raise ValueError("duplicate source path")
        if len(data) > MAX_FILE_SIZE:
            findings.append(name + ": oversized input; manual review required")
        else:
            findings.extend(name + ": " + reason for reason in source_findings(name, data))
        checked.append((name, data))
    if "LICENSE" not in {name for name, _ in checked}:
        raise ValueError("source zip must retain the root LICENSE")
    if findings:
        raise ValueError("Test zip refused; fix the selected source files first:\n" + "\n".join(findings))
    return checked


def source_entries(root):
    """Read only the explicit Sunday catalog; never follow links/reparse points."""
    root = Path(root).absolute()
    publish_source._no_links(root)
    if not root.is_dir():
        raise ValueError("source root must be a directory")
    paths = [root / name for name in ROOT_FILES]
    paths.extend(root / "launcher" / name for name in LAUNCHER_FILES)
    paths.extend(root / "online" / name for name in ONLINE_FILES)
    paths.extend(root / "tools" / name for name in TOOLS)
    for name in SOURCE_DIRS + ("tools/vu1",):
        folder = root / name
        publish_source._no_links(folder)
        if not folder.is_dir():
            raise ValueError("missing source directory: " + name)
        # Do not use an exclusion filter inside source folders: contamination
        # here must fail the scan rather than silently disappear from the zip.
        for parent, directories, filenames in os.walk(folder, followlinks=False, onerror=_walk_error):
            for child in directories + filenames:
                publish_source._no_links(Path(parent) / child)
            directories[:] = [child for child in directories
                              if (Path(parent) / child).relative_to(root).as_posix() not in NOT_SHIPPED_DIRS]
            paths.extend(Path(parent) / child for child in filenames)
    entries = []
    for path in sorted(paths):
        name = path.relative_to(root).as_posix()
        publish_source._no_links(path)
        if not path.is_file():
            raise ValueError("missing source file: " + name)
        if path.stat().st_size > MAX_FILE_SIZE:
            raise ValueError(name + ": oversized input; manual review required")
        entries.append((name, path.read_bytes()))
    return scan_entries(entries)


def create_zip(root, archive, entries=None):
    """Scan all bytes before writing anything; never overwrite an old archive."""
    root = Path(root).absolute()
    archive = Path(archive).absolute()
    publish_source._no_links(root)
    publish_source._no_links(archive)
    root = root.resolve()
    archive = archive.resolve()
    try:
        relative = archive.relative_to(root)
    except ValueError:
        raise ValueError("test zip output must stay inside the source folder")
    if (not relative.parts or relative.parts[0].lower() in {".git", "config", "runtime", "patches", "tools"}
            or archive.suffix.lower() != ".zip"):
        raise ValueError("output must be a .zip outside source and Git directories")
    if archive.exists():
        raise ValueError("output already exists; nothing was overwritten")
    entries = source_entries(root) if entries is None else scan_entries(entries)
    archive.parent.mkdir(parents=True, exist_ok=True)
    publish_source._no_links(archive.parent)
    with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as output:
        for name, data in entries:
            output.writestr(name, data)
    # Read back the result before reporting success, including CRC and scan.
    with zipfile.ZipFile(archive) as output:
        if output.testzip() is not None:
            raise ValueError("archive CRC check failed; retained for inspection")
        scan_entries((name, output.read(name)) for name in output.namelist())
    return archive, len(entries)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--out-dir", type=Path, help="output folder inside this tree (default: dist/sunday)")
    parser.add_argument("--check-only", action="store_true", help="scan the exact catalog, write nothing")
    args = parser.parse_args(argv)
    try:
        root = args.root.absolute()
        entries = source_entries(root)
        if args.check_only:
            print("Test source scan passed: {} files. Nothing written.".format(len(entries)))
            return 0
        directory = args.out_dir or root / "dist" / "sunday"
        if not directory.is_absolute():
            directory = root / directory
        name = "tekken4-sunday-test-" + datetime.now().strftime("%Y%m%d-%H%M%S-%f") + ".zip"
        archive, count = create_zip(root, directory / name, entries)
        print("Test zip: {}".format(archive))
        print("Size: {:,} bytes; {} source files.".format(archive.stat().st_size, count))
        print("Source only. Each player installs the tools and builds from their own ISO; see TEST_ONLINE_DE.txt.")
    except (OSError, UnicodeError, ValueError, zipfile.BadZipFile) as error:
        print(str(error), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
