"""Windowless setup and direct offline play for an unpacked Tekken 4 release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))  # bundled Python runs with -I
import t4core as core

ROOT = Path(core.ROOT)
READY = Path(core.LOG_DIR) / "recomplauncher-ready.json"
RUNTIME = ROOT / "deps/ps2recomp/out/runtime/ps2xRuntime"
WRONG_DISC, BUILD_FAILED, NOT_READY, FILE_ERROR = 20, 21, 22, 23


def wrong_disc(reason):
    print("wrong-input game", " ".join(reason.split()), flush=True)
    return WRONG_DISC


def clean_interrupted_build():
    # Only the builder's unfinished files. Keep finished disc files, stamped objects and saves.
    for name in core._iso_module().DEFAULT_FILES:
        (ROOT / "game/disc" / (name + ".part")).unlink(missing_ok=True)
    for path in (RUNTIME / "ps2_game.dll.new", Path(core.BUILD_STATE + ".tmp"),
                 Path(core.SETTINGS_PATH + ".tmp"), READY.with_suffix(".tmp")):
        path.unlink(missing_ok=True)


# The release packager takes no part in the player's build. It counts with its hash of 0.1.7, so an update
# from 0.1.7 keeps the built game.
NOT_IN_THE_GAME = {"tools/package_release.py":
                   bytes.fromhex("b29c96980b6ba60f9a17ed54a07850bd624d45d241917645adbde4d25778665e")}


def build_inputs(iso):
    # An update can replace all the shipped files and their timestamps without changing
    # the game. Compare the build inputs by content, the player's large image by path/size/time.
    digest = hashlib.sha256()
    # The checked release receipt covers the large compiler, headers and vendored source.
    # Skip docs, package name, and version changes that do not affect the built game.
    receipt = ROOT / "SHA256SUMS"
    if receipt.is_file():
        for line in receipt.read_bytes().splitlines():
            if line.partition(b"  ")[2].startswith((b"toolchain/", b"source/ps2recomp/")):
                digest.update(line + b"\n")
    for pattern in ("runtime/*.cpp", "runtime/*.h", "bin/runtime/*", "bin/tools/*.exe", "config/*", "patches/*.patch",
                    "source/ps2recomp/.t4-vendored.json", "toolchain/toolchain.json",
                    "tools/*.py", "tools/gamedll/**/*", "tools/vu/*.py"):
        for path in sorted(ROOT.glob(pattern)):
            if path.is_file():
                name = path.relative_to(ROOT).as_posix()
                digest.update(name.encode() + b"\0")
                digest.update(NOT_IN_THE_GAME.get(name) or hashlib.sha256(path.read_bytes()).digest())
    stat = iso.stat()
    return [digest.hexdigest(), str(iso), stat.st_size, stat.st_mtime_ns, os.getenv("TEKKEN4_SIMD_BASELINE")]


def outputs():
    # Do not report success for a deleted or partially restored game.
    paths = [Path(core.BUILD_STATE), RUNTIME / "ps2EntryRunner.exe", RUNTIME / "ps2_game.dll"]
    state = core.read_json(core.BUILD_STATE)
    if not isinstance(state, dict):
        return None
    paths.extend(ROOT / "game/disc" / name for name in core._iso_module().DEFAULT_FILES)
    paths.extend(RUNTIME / path.name for path in sorted((ROOT / "bin/runtime").glob("*.dll")))
    paths.extend([RUNTIME / "t4net_build.json", RUNTIME / "t4net_build.txt"])
    try:
        result = [[s.st_size, s.st_mtime_ns] for s in (path.stat() for path in paths)]
        return result if all(size for size, _ in result) else None
    except FileNotFoundError:
        return None


def run_build(iso):
    labels = dict(core.STEPS)
    failed = ""
    with subprocess.Popen(core.build_command(str(iso)), cwd=ROOT, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=core.NO_WINDOW,
                          text=True, encoding="utf-8", errors="replace") as build:
        for line in build.stdout:
            step = core.RE_STEP.match(line.strip())
            if step and step[3] in labels:
                progress = (int(step[1]) - 1) / int(step[2])
                print(f"progress {progress:g} {labels[step[3]]}", flush=True)
            elif line.startswith("FAILED at step "):
                failed = line.strip()
        if build.wait():
            if failed.startswith("FAILED at step 'verify'") or "ISO is truncated" in failed:
                return wrong_disc("The disc is incomplete or modified. Choose a clean Tekken 4 (USA) ISO, SLUS-20328.")
            print(failed or "Could not build Tekken 4.", "See logs/build_game.log.", flush=True)
            return BUILD_FAILED
    return 0


def prepare(iso):
    clean_interrupted_build()
    inputs = build_inputs(iso)
    finished = outputs()
    cached = finished and core.read_json(READY) == {"inputs": inputs, "outputs": finished}
    if not cached:
        READY.unlink(missing_ok=True)
        result = run_build(iso)
        if result:
            return result
        finished = outputs()
        if not finished:
            print("Setup ended without the game files. See logs/build_game.log.")
            return BUILD_FAILED
    settings = core.load_settings()
    settings["iso"] = str(iso)
    core.save_settings(settings)
    if not cached:
        temp = READY.with_suffix(".tmp")
        temp.write_text(json.dumps({"inputs": inputs, "outputs": finished}), encoding="utf-8")
        temp.replace(READY)
    print("progress 1 Already built" if cached else "progress 1 Ready to play", flush=True)
    return 0


def play(iso, overrides):
    settings = core.load_settings()
    settings["iso"] = str(iso)
    settings.update(overrides)
    problems = core.play_problems(settings)
    if problems or not (RUNTIME / "ps2_game.dll").is_file():
        print(problems[0] if problems else "The game library is missing. Run setup again.")
        return NOT_READY
    if core.run_lock_holder():
        print("Close the other Tekken 4 game before starting another.")
        return 24
    game = core.GameRun(settings)
    core.take_run_lock("cli-play")
    try:
        game.start()
        code = game.wait()["exit"]
    finally:
        core.release_run_lock()
    # GameRun records an unsigned DWORD. sys.exit takes a signed C int on Windows.
    return code if code < 2**31 else code - 2**32


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=core.version_info()["version"])
    commands = parser.add_subparsers(dest="command", required=True)
    setup = commands.add_parser("prepare")
    offline = commands.add_parser("play", argument_default=argparse.SUPPRESS)
    for command in (setup, offline):
        command.add_argument("--iso", required=True, type=Path)
    offline.add_argument("--resolution", choices=core.RES_LABEL)
    for key in ("fullscreen", "sound", "widescreen", "aa", "progressive", "unlock_all", "debug_panel"):
        offline.add_argument("--" + key.replace("_", "-"), action=argparse.BooleanOptionalAction)
    args = vars(parser.parse_args(argv))
    try:
        iso = args.pop("iso").resolve()
        ok, reason = core.accept_iso(str(iso))
        if not ok:
            return wrong_disc(reason)
        if not core.prebuilt_release():
            print("Unpack the complete Windows release of Tekken 4 and try again.")
            return BUILD_FAILED
        return prepare(iso) if args.pop("command") == "prepare" else play(iso, args)
    except (OSError, subprocess.SubprocessError) as error:
        print(f"Could not run Tekken 4. {error}", file=sys.stderr)
        return FILE_ERROR


if __name__ == "__main__":
    sys.exit(main())
