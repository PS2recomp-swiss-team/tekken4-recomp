"""Logic of the Tekken 4 (US) easy launcher: paths, settings, tool checks, starting the game.

No GUI in here (t4_launcher.pyw is the window), so everything can be tested from a script.
Python 3.8+ standard library only. Written new for this project; the window's layout follows the T5DR Online
launcher.
"""
import ctypes
import filecmp
import hashlib
import ipaddress
import json
import math
import os
import re
import socket
import subprocess
import sys
import threading
import time
import zlib


def read_json(path):
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError, RecursionError):
        return None


HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)                       # repo root, or the folder of the release zip
RECOMPLAUNCHER = os.environ.get("RECOMPLAUNCHER") == "1"
# OpenRecomp exchanges launcher/ as a unit. Only root settings.json is protected.
_manifest = read_json(os.path.join(ROOT, "release.json"))
BUNDLE = isinstance(_manifest, dict) and _manifest.get("package") == "bundle" and not RECOMPLAUNCHER
SETTINGS_PATH = os.path.join(ROOT if BUNDLE else HERE, "settings.json")
LOG_DIR = os.path.join(ROOT, "logs")
LAUNCHER_LOG_DIR = os.path.join(LOG_DIR, "launcher")
LAST_RUN_LOG = os.path.join(LAUNCHER_LOG_DIR, "last_run.log")
PREVIOUS_RUN_LOG = os.path.join(LAUNCHER_LOG_DIR, "previous_run.log")
BUILD_LOG = os.path.join(LOG_DIR, "build_game.log")
BUILD_STATE = os.path.join(LOG_DIR, "build_game_state.json")
RUN_LOCK = os.path.join(LOG_DIR, "run.lock")
GAME_ELF = os.path.join(ROOT, "game", "disc", "SLUS_203.28")
DOCS_GRAPHICS = os.path.join(ROOT, "docs", "GRAPHICS.md")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0

IS_RELEASE = os.path.isfile(os.path.join(ROOT, "release.json"))   # unpacked release zip (docs/RELEASE_PLAN_T4.md)
# The game's working directory: controls.ini, and for lobby matches the empty online memory cards (save\mc0, mc1)
# and the online logs (net.log, rb_frames.log). Play by IP uses a folder of its own under logs\net.
SAVE_DIR = os.path.join(ROOT, "save") if IS_RELEASE else os.path.join(HERE, "save")
# Offline saves: the game keeps its memory cards beside the game program it loads (GAME_ELF), not in SAVE_DIR.
OFFLINE_CARDS = tuple(os.path.join(os.path.dirname(GAME_ELF), name) for name in ("mc0", "mc1"))


def offline_saves_dir():
    """The folder a player copies to keep the offline saves: memory card 1, or card 2 when only that one exists."""
    for card in OFFLINE_CARDS:
        if os.path.isdir(card):
            return card
    return OFFLINE_CARDS[0]

STEPS = [  # (script step name, short label shown in the Build tab)
    ("prereq", "Check the build tools"),
    ("verify", "Check your Tekken 4 ISO"),
    ("extract", "Unpack the game files from the ISO"),
    ("fork", "Get the PS2Recomp source"),
    ("tools", "Build the recompiler"),
    ("recomp", "Translate the game code"),
    ("stage", "Stage the translated code"),
    ("runtime", "Build the game (the long step)"),
]
# 0.1.4 release folders: the game program and the recompiler come prebuilt (bin\runtime, bin\tools); the PC compiles
# only the code made from the disc. Same step names (every launcher follows them), plainer labels.
PREBUILT_STEPS = [
    ("prereq", "Check the bundled tools"),
    ("verify", "Check your Tekken 4 ISO"),
    ("extract", "Unpack the game files from the ISO"),
    ("fork", "Check the included source"),
    ("tools", "Recompiler (included)"),
    ("recomp", "Translate the game code"),
    ("stage", "Translate the VU programs"),
    ("runtime", "Compile the game (about a minute)"),
]

# ------------------------------------------------------------------ settings
RESOLUTIONS = [  # key = TEKKEN4_INTERNAL_RES value (docs/GRAPHICS.md), label; the same steps as T5DR's launcher
    ("low", "Low: 480p native, no smoothing (old PCs)", None),
    ("lowest", "Lowest (0.5x, weak graphics)", None),
    ("native", "Native (640x448)", None),
    ("1080p", "1080p", None),
    ("1440p", "1440p", None),
    ("4k", "4K", None),
    ("auto", "Auto (your screen's step, at most 1080p on integrated graphics)", None),
]
RES_LABEL = {k: l for k, l, _ in RESOLUTIONS}

DEFAULTS = {
    "language": "auto",
    "controls_hint_shown": False,
    "input_delay": "auto",
    "iso": "",                 # path of the player's Tekken 4 (USA) image
    "resolution": "auto",      # TEKKEN4_INTERNAL_RES
    "fullscreen": False,       # needs a runtime that knows TEKKEN4_FULLSCREEN (checked in the exe)
    "sound": True,             # TEKKEN4_SOUND
    "debug_panel": False,      # PS2X_DEBUG_PANEL (F1 in the game)
    "fullscreen_exclusive": False,  # TEKKEN4_FULLSCREEN=exclusive instead of borderless (a little less input lag)
    "unlock_all": True,        # TEKKEN4_UNLOCK_ALL: all characters unlocked from the start (save file untouched)
    "aa": True,                # TEKKEN4_AA: on = fxaa (the runtime's default), off = off
    "progressive": True,       # TEKKEN4_PROGRESSIVE: the game's own 480p mode (no interlace lines)
    "auto_vs": True,           # online: boot straight to VS character select (net_play.py -NoAutoVs when off)
    "widescreen": False,       # TEKKEN4_WIDESCREEN: 16:9 fights (wider view, HUD kept 4:3); works online with any mix
    "runtime_exe": "",         # optional: use this ps2EntryRunner.exe instead of the one the build made
    "last_run": None,          # {"time":..., "seconds":..., "exit":..., "ok":bool, "log":path, "note":...}
    "last_build": None,        # {"time":..., "ok":bool, "dry_run":bool, "log":path}
}


def _settings_source(path):
    if path is None and BUNDLE and not os.path.exists(SETTINGS_PATH):
        # A manually overlaid 0.1.6 install can still have the old file.
        return os.path.join(HERE, "settings.json")
    return os.fspath(path or SETTINGS_PATH)


def load_settings(path=None):
    path = _settings_source(path)
    s = dict(DEFAULTS)
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            raise ValueError("settings.json is not an object")
        for k, v in data.items():
            # Config editors may write the manifest's strings verbatim to JSON.
            if RECOMPLAUNCHER and isinstance(DEFAULTS.get(k), bool) and v in ("true", "false"):
                v = v == "true"
            if k in DEFAULTS and (DEFAULTS[k] is None or isinstance(v, type(DEFAULTS[k])) or v is None):
                s[k] = v
        if s["resolution"] not in RES_LABEL:
            s["resolution"] = DEFAULTS["resolution"]
    except FileNotFoundError:
        if weak_pc():
            s["resolution"] = "low"
    except (OSError, ValueError, RecursionError) as e:  # keep damaged settings for the player
        try:
            os.replace(path, path + ".bad")
        except OSError:
            pass
        s["_warning"] = "settings.json was damaged (%s); defaults are used, the old file is settings.json.bad" % e
    if RECOMPLAUNCHER and os.environ.get("TEKKEN4_ISO"):
        # Play supplies the selected image even after restoring an older settings backup.
        s["iso"] = os.environ["TEKKEN4_ISO"]
    return s


def save_settings(s, path=None):
    # Keep other launchers' keys on disk without treating them as game options.
    previous = read_json(_settings_source(path))
    path = os.fspath(path or SETTINGS_PATH)
    data = {k: s.get(k, v) for k, v in DEFAULTS.items()}
    if isinstance(previous, dict):
        data = {**previous, **data}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, sort_keys=True)
    os.replace(tmp, path)


# ------------------------------------------------------------------ screen / resolution
def screen_height():
    try:
        return ctypes.windll.user32.GetSystemMetrics(1)      # primary screen height in pixels (DPI aware process)
    except Exception:
        return 1080


def internal_res(s):
    """TEKKEN4_INTERNAL_RES value; the runtime picks the scale (auto = the screen's step, see docs/GRAPHICS.md).
    "low" is the old-PC preset: the PS2's own 480p (native) with anti-aliasing and anisotropic filtering off."""
    r = s.get("resolution")
    if r == "low":
        return "native"
    return r if r in RES_LABEL else "native"


def weak_pc():
    """True on a PC with at most 4 logical processors: the first start then picks the Low preset (docs/PERF.md
    "Old PCs"). The player can change it in Settings."""
    try:
        return (os.cpu_count() or 8) <= 4
    except Exception:
        return False


# ------------------------------------------------------------------ finding things
def find_python():
    """Interpreter for the helper scripts: the release's own python\\, else the one running the launcher."""
    own = os.path.join(ROOT, "python", "python.exe")
    if os.path.isfile(own):
        return own
    exe = sys.executable
    if exe.lower().endswith("pythonw.exe"):
        alt = exe[:-len("pythonw.exe")] + "python.exe"
        if os.path.isfile(alt):
            return alt
    return exe


def git_branch(tree):
    """Branch checked out in the git tree (clone or worktree), read from .git without running git; None if unknown."""
    dot = os.path.join(tree, ".git")
    try:
        if os.path.isfile(dot):  # a worktree: "gitdir: <path>"
            with open(dot, "r", encoding="utf-8") as f:
                line = f.readline().strip()
            if not line.startswith("gitdir:"):
                return None
            gitdir = line[len("gitdir:"):].strip()
            dot = gitdir if os.path.isabs(gitdir) else os.path.join(tree, gitdir)
        with open(os.path.join(dot, "HEAD"), "r", encoding="utf-8") as f:
            head = f.readline().strip()
    except OSError:
        return None
    prefix = "ref: refs/heads/"
    return head[len(prefix):] if head.startswith(prefix) else None


def us_tree(root=None):
    """tools\\us_tree.cmd's rule: ..\\tekken4-fork-ps2recomp_usa when it exists, or ..\\tekken4-fork-ps2recomp when that
    one is free or on branch t4-us; else ..\\tekken4-fork-ps2recomp_usa. The plain name may hold the PAL cousin
    project's tree (branch master / gs-gl): a US build must never stage or build into it."""
    parent = os.path.dirname(os.path.abspath(root or ROOT))
    plain = os.path.join(parent, "tekken4-fork-ps2recomp")
    own = os.path.join(parent, "tekken4-fork-ps2recomp_usa")
    if os.path.exists(own):
        return own
    if not os.path.exists(os.path.join(plain, ".git")) or git_branch(plain) == "t4-us":
        return plain
    return own


def ps2recomp_tree():
    """Same rule as tools\\build_game.py: TEKKEN4_SRC, else a vendored deps\\ps2recomp (release), else us_tree()."""
    if bundled_toolchain() or IS_RELEASE:
        return os.path.join(ROOT, "deps", "ps2recomp")
    if os.environ.get("TEKKEN4_SRC"):
        return os.path.abspath(os.environ["TEKKEN4_SRC"])
    vendored = os.path.join(ROOT, "deps", "ps2recomp")
    if os.path.isdir(vendored):
        return vendored
    return us_tree()


def _current_runner(path):
    """After an update deps/ may still hold a previous release's program."""
    if not isinstance(_manifest, dict) or _manifest.get("runtime") != "prebuilt":
        return True
    for name in ("ps2EntryRunner.exe", "ps2EntryRunner-sse2.exe"):
        try:
            # filecmp caches comparisons while both files' size and time are unchanged.
            if filecmp.cmp(path, os.path.join(ROOT, "bin", "runtime", name), shallow=False):
                return True
        except OSError:
            continue
    return False


def find_runtime(s=None):
    """Path of ps2EntryRunner.exe to start, with a short note where it came from; (None, why) when there is none."""
    env = os.environ.get("T4_LAUNCHER_RUNTIME")            # test hook
    cands = []
    if env:
        cands.append((env, "T4_LAUNCHER_RUNTIME"))
    if s and s.get("runtime_exe"):
        cands.append((s["runtime_exe"], "settings"))
    st = read_json(BUILD_STATE) or {}
    exe = (st.get("runtime") or {}).get("exe") if isinstance(st.get("runtime"), dict) else None
    if exe:
        cands.append((exe, "last build"))
    build_dir = os.environ.get("TEKKEN4_BUILD_DIR") or "runtime"
    cands.append((os.path.join(ps2recomp_tree(), "out", build_dir, "ps2xRuntime", "ps2EntryRunner.exe"), "build tree"))
    cands.append((os.path.join(ROOT, "bin", "ps2EntryRunner.exe"), "bin folder"))
    for path, why in cands:
        if not path or not os.path.isfile(path):
            continue
        # A release folder only ever runs its own build. A settings.json / build state copied from another folder
        # (old install, dev tree, Pictures	ekken4) names an exe there: never start that one (0.1.3).
        if why != "T4_LAUNCHER_RUNTIME" and (IS_RELEASE or bundled_toolchain()) and not inside_root(path):
            continue
        if not _current_runner(path):
            continue
        return os.path.abspath(path), why
    return None, "the game is not built yet: use the Build tab"


def inside_root(path):
    """True when `path` is in this T4 folder (case-insensitive, after resolving links and ..)."""
    try:
        here = os.path.normcase(os.path.realpath(ROOT))
        there = os.path.normcase(os.path.realpath(path))
        return os.path.commonpath((here, there)) == here
    except ValueError:          # another drive
        return False


def find_isos():
    """Disc images (.iso, .bin) worth offering: the project root, its disc folder, Downloads, Desktop, Documents (top
    level only)."""
    home = os.path.expanduser("~")
    out = []
    for d in (ROOT, os.path.join(ROOT, "disc"), os.path.join(home, "Downloads"), os.path.join(home, "Desktop"),
              os.path.join(home, "Documents")):
        try:
            for n in sorted(os.listdir(d)):
                if n.lower().endswith((".iso", ".bin")) and os.path.isfile(os.path.join(d, n)):
                    out.append(os.path.join(d, n))
        except OSError:
            pass
    return out


TEKKEN4_DISC_ID = "SLUS_203.28"        # BOOT2 of Tekken 4 (USA), the only disc this port supports (tools\iso_extract.py)
OTHER_DISCS = {"SCES_508.78": "Tekken 4 (Europe, PAL)"}     # known discs that are not the supported one
_disc_cache = {}
_iso_reader = []
_disc_image = []


def _iso_module():
    """tools\\iso_extract.py of this folder, loaded once by path (it reads the disc; standard library only)."""
    if not _iso_reader:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_t4core_iso_extract", os.path.join(ROOT, "tools", "iso_extract.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _iso_reader.append(module)
    return _iso_reader[0]


def disc_image():
    """tools\\disc_image.py of this folder (a .cue or .bin becomes an ISO), loaded once by path."""
    if not _disc_image:
        import importlib.util
        spec = importlib.util.spec_from_file_location("_t4core_disc_image", os.path.join(ROOT, "tools", "disc_image.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _disc_image.append(module)
    return _disc_image[0]


def is_disc_copy(path):
    """True for a .cue or .bin: the game reads the ISO that usable_iso makes from it."""
    return os.fspath(path or "").lower().endswith((".cue", ".bin"))


def usable_iso(path, progress=None, cancelled=None):
    """The ISO of the file the player chose: a .cue or .bin becomes one in this folder's "disc" (an update keeps it).
    Another disc is refused before anything is written. The DiscImageError of disc_image() when it is not possible."""
    if not is_disc_copy(path):
        return path
    module = disc_image()
    found = module.probe(path)[0]
    if found and found != TEKKEN4_DISC_ID:
        raise module.DiscImageError("not_disc", boot=found)
    return module.to_iso(path, os.path.join(ROOT, "disc"), 0, progress, cancelled)


def drop_made_iso(iso, chosen):
    """The ISO made from a copy that was refused goes again; the player's own file never does."""
    try:
        if iso != chosen and os.path.isfile(iso) and disc_image().inside(iso, os.path.join(ROOT, "disc")):
            os.unlink(iso)
    except Exception:
        pass                    # in nobody's way; the next good copy replaces it


def _disc_probe(path):
    """(BOOT2 name or None, reason) of a disc image. Reads SYSTEM.CNF only (a few kB, no hashing). Cached by path, size
    and time. Never raises."""
    try:
        st = os.stat(path)
        key = (os.path.normcase(os.path.abspath(path)), st.st_size, st.st_mtime_ns)
    except (OSError, TypeError, ValueError):
        return None, "file not found"
    if key in _disc_cache:
        return _disc_cache[key]
    found, reason = None, "not a readable PS2 disc image"
    iso = None
    try:
        reader = _iso_module()
        iso = reader.Iso.__new__(reader.Iso)
        try:
            reader.Iso.__init__(iso, path)
        except BaseException:
            if getattr(iso, "f", None) is not None:
                iso.f.close()            # the reader opens the file before it checks it: never keep the image open
            iso = None
            raise
        if 0 < iso.root[1] <= (1 << 20):          # a sane root directory; random bytes never get this far
            entry = iso.find("SYSTEM.CNF")
            if entry is not None and 0 < entry[1] <= 64 * 1024:
                cnf = b"".join(iso.read(entry[0], entry[1])).decode("ascii", "replace")
                m = re.search(r"BOOT2\s*=\s*cdrom0:\\?([^;\s\r\n]+)", cnf, re.I)
                if m:
                    found, reason = m.group(1).upper(), ""
                else:
                    reason = "a disc image without a PS2 game on it (no BOOT2 line)"
            else:
                reason = "a disc image without a PS2 game on it (no SYSTEM.CNF)"
    except Exception as e:      # DiscError, OSError, a damaged image, a missing reader: never a crash
        msg = str(e).strip()
        if msg and type(e).__name__ == "DiscError":
            reason = "not a readable PS2 disc image: " + msg
    finally:
        try:
            if iso is not None:
                iso.f.close()
        except Exception:
            pass
    _disc_cache[key] = (found, reason)
    return found, reason


def iso_disc_id(path):
    """BOOT2 name from the image's SYSTEM.CNF, e.g. 'SLUS_203.28' for Tekken 4 (USA); None when it cannot be read."""
    return _disc_probe(path)[0]


def disc_serial(disc_id):
    """'SLUS_203.28' -> 'SLUS-20328' (the serial printed on the disc)."""
    return (disc_id or "").replace("_", "-").replace(".", "")


def is_tekken4_image(path):
    return iso_disc_id(path) == TEKKEN4_DISC_ID


CLOUD_ONLY_ATTRIBUTES = 0x1000 | 0x40000 | 0x400000   # OFFLINE, RECALL_ON_OPEN, RECALL_ON_DATA_ACCESS


def cloud_only(path):
    """True for a file whose data is not on this PC (a OneDrive 'online only' placeholder): reading it would download
    it. Browse / Check disc still read a file the player chose."""
    try:
        return bool(getattr(os.stat(path), "st_file_attributes", 0) & CLOUD_ONLY_ATTRIBUTES)
    except OSError:
        return False


def scan_isos():
    """(tekken4_images, other_images) of find_isos(): only an image proven to boot SLUS_203.28 counts as Tekken 4.
    Unreadable images and other discs are in the second list. For the Build tab's auto-fill (fail closed). A cloud-only
    file is not opened and not listed (Browse still takes it). A .bin counts only when it is Tekken 4 (other programs
    have .bin files too) and comes after every .iso: it becomes an ISO at the click."""
    tekken4, others, copies = [], [], []
    for path in find_isos():
        if cloud_only(path):
            continue
        if is_disc_copy(path):
            try:
                if disc_image().probe(path)[0] == TEKKEN4_DISC_ID:
                    copies.append(path)
            except Exception:       # a DiscImageError, an unreadable file, a missing tool: not offered
                pass
            continue
        (tekken4 if is_tekken4_image(path) else others).append(path)
    return tekken4 + copies, others


def other_disc_text(found):
    """The sentence for an image whose BOOT2 is `found`, not Tekken 4 (USA)."""
    name = OTHER_DISCS.get(found)
    what = "%s (%s)" % (name, disc_serial(found)) if name else "another disc (%s)" % disc_serial(found)
    return "This image is %s. Only Tekken 4 (USA), SLUS-20328, is supported." % what


def accept_iso(path):
    """(ok, message) for an image the player chose or that would be filled in: ok only for a proven Tekken 4 (USA) id.
    The full check (the game program's SHA-1) is verify_iso / the build's verify step."""
    if not path or not os.path.isfile(path):
        return False, "File not found: %s" % (path or "(no file chosen)")
    found, reason = _disc_probe(path)
    if found == TEKKEN4_DISC_ID:
        return True, "This is Tekken 4 (USA), SLUS-20328."
    if found:
        return False, other_disc_text(found)
    return False, "This file is %s. Choose the disc image of your Tekken 4 (USA) disc, SLUS-20328." % reason


def effective_iso(s):
    """The ISO the game will read: the chosen one, else an .iso in the project root (the runtime finds that one itself).
    A saved path that exists is returned unchanged (no disc check). The folder fallback skips an image proven to be
    another disc; an unreadable one is kept. Never raises."""
    try:
        iso = s.get("iso") or ""
        if iso and os.path.isfile(iso):
            return iso
    except Exception:
        pass
    try:
        for p in find_isos():
            if os.path.dirname(p).lower() == ROOT.lower() and not is_disc_copy(p):
                try:
                    found = iso_disc_id(p)
                except Exception:
                    found = None        # unknown: kept, as before the disc check existed
                if found is not None and found != TEKKEN4_DISC_ID:
                    continue
                return p
    except Exception:
        pass
    return ""


def verify_iso(path):
    """(ok, message). Runs tools\\iso_extract.py --check, the same check the build's verify step does."""
    script = os.path.join(ROOT, "tools", "iso_extract.py")
    if not os.path.isfile(path):
        return False, "File not found: %s" % path
    if not os.path.isfile(script):
        return False, "tools\\iso_extract.py is missing from this folder"
    try:
        r = subprocess.run([find_python(), "-I", script, path, "--check"], capture_output=True, text=True,
                           timeout=300, creationflags=NO_WINDOW, encoding="utf-8", errors="replace")
    except (OSError, subprocess.SubprocessError) as e:
        return False, "Could not run the check: %s" % e
    out = (r.stdout or "") + (r.stderr or "")
    if r.returncode == 0:
        return True, "This is Tekken 4 (USA), SLUS-20328. Good."
    err = next((l for l in out.splitlines() if l.startswith("ERROR")), "").strip()
    if r.returncode in (2, 3):
        return False, "Not the supported disc. %s\nOnly Tekken 4 (USA), serial SLUS-20328, is supported." % err
    return False, err or ("The check failed (exit %d)." % r.returncode)


# ------------------------------------------------------------------ prerequisites (Build tab)
def _first_ok(cmds):
    for c in cmds:
        try:
            r = subprocess.run(c + ["--version"], capture_output=True, text=True, timeout=20, creationflags=NO_WINDOW)
            if r.returncode == 0:
                return (r.stdout or r.stderr).strip().splitlines()[0]
        except (OSError, subprocess.SubprocessError):
            pass
    return None


def _which(name):
    for d in os.environ.get("PATH", "").split(os.pathsep):
        p = os.path.join(d.strip('"'), name + ".exe")
        if os.path.isfile(p):
            return p
    return None


def bundled_toolchain():
    """True when this folder carries its own compiler (release zip: toolchain/toolchain.json, docs/RELEASE_PLAN_T4.md)."""
    return os.path.isfile(os.path.join(ROOT, "toolchain", "toolchain.json"))


def prebuilt_release():
    """0.1.4 release folder: prebuilt game program (bin\\runtime) + bundled clang-cl for the code made from the disc.
    Nothing is downloaded and no Microsoft licence is involved (tools\\build_game_dll.py)."""
    return bundled_toolchain() and os.path.isfile(os.path.join(ROOT, "bin", "runtime", "ps2EntryRunner.exe"))


if prebuilt_release():
    STEPS = PREBUILT_STEPS


# ------------------------------------------------------------------ Wine / Proton (Linux, Steam Deck)
# docs/LINUX_STEAM_DECK.md. The build (tools\build_game.py) and Play by IP (tools\net_play.py) run on the Windows
# Python of this folder: nothing the launcher starts needs PowerShell, so nothing is refused under Wine or Proton.
_WINE = []


def wine_version(nt=None):
    """'Wine 10.0' when this process runs under Wine / Proton (ntdll exports wine_get_version only there), else
    None. `nt`: a stand-in ntdll (tests)."""
    if nt is None:
        if _WINE:
            return _WINE[0]
        if os.name != "nt":
            _WINE.append(None)
            return None
    try:
        get = (nt or ctypes.WinDLL("ntdll")).wine_get_version
        get.restype = ctypes.c_char_p
        found = "Wine " + (get() or b"?").decode("ascii", "replace")
    except (AttributeError, OSError, ValueError):
        found = None
    if nt is None:
        _WINE.append(found)
    return found


def wine_fonts():
    """Under Proton "Segoe UI" is drawn as Times New Roman. Arial is as wide; the game's loading page and the message
    boxes use it from the next program start on (the launcher's own pages: theme.py)."""
    import winreg
    names = ("Segoe UI", "Segoe UI Semibold", "Segoe UI Light", "Segoe UI Semilight")
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\Wine\Fonts\Replacements", 0, winreg.KEY_ALL_ACCESS) as key:
        for name in names:
            try:
                now = winreg.QueryValueEx(key, name)[0]
            except OSError:
                now = ""
            if now in ("", "Times New Roman"):
                winreg.SetValueEx(key, name, 0, winreg.REG_SZ, "Arial")


def linux_path(path, kernel=None):
    """The Linux name of a file: Wine's own answer, because its drive letters can lead anywhere. None without one."""
    ask = getattr(kernel or ctypes.WinDLL("kernel32"), "wine_get_unix_file_name", None)
    if ask is None:
        return None
    ask.argtypes, ask.restype = [ctypes.c_wchar_p], ctypes.c_void_p
    name = ask(os.path.abspath(path))
    return ctypes.string_at(name).decode("utf-8", "surrogateescape") if name else None


def linux_start(root=ROOT, run=subprocess.Popen):
    """Under Wine / Proton: tell play-on-linux.sh that the launcher came up (a file in its log folder), and give the
    script its execute bit again, which a file written by an update lacks. Under Windows: nothing. Nothing in here may
    keep the launcher from opening."""
    if not wine_version():
        return False
    logs = os.path.join(root, "logs", "launcher")
    try:
        wine_fonts()
    except OSError:
        pass                                    # only the look of a few texts
    try:
        os.makedirs(logs, exist_ok=True)
        with open(os.path.join(logs, "linux-opened"), "w"):
            pass
    except OSError:
        pass                                    # a read-only folder: the launcher says so itself
    script = os.path.join(root, "play-on-linux.sh")
    if os.path.isfile(script):
        try:                                    # its Linux name: a Linux program does not get the folder of its caller
            run(["start.exe", "/unix", "/bin/chmod", "755", linux_path(script) or "play-on-linux.sh"], cwd=root,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError:
            pass
    return True


def check_prereqs():
    """List of dicts {id, name, ok, detail, fix}. Mirrors the prereq step of tools\\build_game.py."""
    items = []

    def add(id_, name, ok, detail, fix=""):
        items.append({"id": id_, "name": name, "ok": bool(ok), "detail": detail, "fix": "" if ok else fix})

    if prebuilt_release():
        for id_, name, rel in (("python", "Python (included)", r"python\python.exe"),
                               ("clang", "clang-cl (included)", r"toolchain\llvm\bin\clang-cl.exe"),
                               ("lld", "lld-link (included)", r"toolchain\llvm\bin\lld-link.exe"),
                               ("program", "Tekken 4 program (included)", r"bin\runtime\ps2EntryRunner.exe"),
                               ("recompiler", "Recompiler (included)", r"bin\tools\ps2_recomp.exe")):
            p = os.path.join(ROOT, rel)
            add(id_, name, os.path.isfile(p), p if os.path.isfile(p) else "missing: " + p,
                "Extract the whole release zip again, or install Tekken 4 fresh from the launcher.")
        return items

    if bundled_toolchain():
        tc = os.path.join(ROOT, "toolchain")
        for id_, name, rel in (("python", "Python (bundled)", r"..\python\python.exe"),
                               ("clang", "clang-cl (bundled)", r"llvm\bin\clang-cl.exe"),
                               ("lld", "lld-link (bundled)", r"llvm\bin\lld-link.exe"),
                               ("cmake", "CMake (bundled)", r"cmake\bin\cmake.exe"),
                               ("ninja", "Ninja (bundled)", r"ninja\ninja.exe")):
            p = os.path.normpath(os.path.join(tc, rel))
            add(id_, name, os.path.isfile(p), p if os.path.isfile(p) else "missing: " + p,
                "Extract the whole release zip again (not from inside the zip viewer).")
        add("sysroot", "Microsoft headers and libraries", sysroot_ready(),
            "Ready" if sysroot_ready() else "Downloaded from Microsoft on the first build, after licence acceptance.",
            "Press BUILD GAME to review Microsoft's licence and download the build libraries.")
        return items

    py = None
    for c in ([find_python()], ["py", "-3"], ["python"]):
        py = _first_ok([c])
        if py:
            break
    add("python", "Python 3", py, py or "not found",
        "winget install Python.Python.3.12   (or python.org; tick 'Add python.exe to PATH')")
    git = _which("git")
    add("git", "Git", git, git or "not found", "winget install Git.Git   (or https://git-scm.com/download/win)")
    vsw = os.path.join(os.environ.get("ProgramFiles(x86)")
                       or os.path.join(os.environ.get("SystemDrive", "C:") + os.sep, "Program Files (x86)"),
                       "Microsoft Visual Studio", "Installer", "vswhere.exe")
    vs = None
    if os.path.isfile(vsw):
        try:
            r = subprocess.run([vsw, "-latest", "-products", "*", "-requires",
                                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                               capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
            vs = (r.stdout or "").strip().splitlines()[0].strip() if r.returncode == 0 and (r.stdout or "").strip() else None
        except (OSError, subprocess.SubprocessError):
            vs = None
    add("msvc", "Visual Studio 2022 Build Tools (C++)", vs and os.path.isdir(vs), vs or "not found",
        "winget install Microsoft.VisualStudio.2022.BuildTools --override \"--passive --wait --add "
        "Microsoft.VisualStudio.Workload.VCTools --includeRecommended\"  (about 6 GB)")
    extra = [os.path.join(os.environ.get("ProgramFiles", ""), "CMake", "bin"),
             os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links")]
    if vs:
        extra += [os.path.join(vs, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "CMake", "bin"),
                  os.path.join(vs, "Common7", "IDE", "CommonExtensions", "Microsoft", "CMake", "Ninja")]
    for name, label, fix in (("cmake", "CMake", "winget install Kitware.CMake"),
                             ("ninja", "Ninja", "winget install Ninja-build.Ninja")):
        found = _which(name)
        if not found:
            for d in extra:
                p = os.path.join(d, name + ".exe")
                if os.path.isfile(p):
                    found = p
                    break
        add(name, label, found, found or "not found", fix)
    return items


# ------------------------------------------------------------------ build script
def build_script():
    """The common entry point selects the bundled toolchain using its marker."""
    return os.path.join(ROOT, "tools", "build_game.py")


def player_python():
    """Console interpreter beside the launcher's pythonw, including the private release Python."""
    console = os.path.join(os.path.dirname(sys.executable), "python.exe")
    return console if os.path.isfile(console) else sys.executable


def sysroot_dir(env=None):
    """Microsoft's headers/libraries for this release, the same rule as tools/fetch_msvc_sysroot.py sysroot_dir:
    toolchain/ when an earlier 0.1.3 test build put them there, else the PC's shared cache
    (T4_MSVC_CACHE, OPENRECOMP_HOME/cache or %LOCALAPPDATA%/OpenRecomp/cache)/msvc-<16 hex of the lock's SHA-256>."""
    env = os.environ if env is None else env
    local = os.path.join(ROOT, "toolchain")
    lock = os.path.join(ROOT, "tools", "msvc_sysroot.lock.json")
    if os.path.isfile(os.path.join(local, "sysroot.json")) or not os.path.isfile(lock):
        return local
    if env.get("T4_MSVC_CACHE"):
        cache = env["T4_MSVC_CACHE"]
    elif env.get("OPENRECOMP_HOME"):
        cache = os.path.join(env["OPENRECOMP_HOME"], "cache")
    elif env.get("LOCALAPPDATA"):
        cache = os.path.join(env["LOCALAPPDATA"], "OpenRecomp", "cache")
    else:
        return local
    h = hashlib.sha256()
    with open(lock, "rb") as f:
        h.update(f.read())
    return os.path.join(cache, "msvc-" + h.hexdigest()[:16])


def sysroot_ready():
    if prebuilt_release():
        return True             # 0.1.4: no Microsoft files are needed on the player's PC
    tc = sysroot_dir()
    return all(os.path.isfile(os.path.join(tc, p)) for p in (
        "sysroot.json", "msvc/include/vector", "msvc/lib/x64/libcmt.lib",
        "winsdk/include/um/Windows.h", "winsdk/include/ucrt/stdio.h",
        "winsdk/lib/um/x64/kernel32.lib", "winsdk/lib/ucrt/x64/libucrt.lib"))


def microsoft_license_terms():
    lock = read_json(os.path.join(ROOT, "tools", "msvc_sysroot.lock.json")) or {}
    if lock.get("license_reviewed") is not True:
        raise ValueError("This release is missing owner-reviewed Microsoft licence texts. Contact the release owner.")
    texts = []
    for name in ("microsoft-build-tools", "microsoft-windows-sdk"):
        record = lock.get("license_terms", {}).get(name, {})
        relative = "LICENSES/" + name + ".txt"
        if record.get("path") != relative:
            raise ValueError("Missing Microsoft licence record: " + name)
        with open(os.path.join(ROOT, relative), "rb") as stream:
            data = stream.read()
        if hashlib.sha256(data).hexdigest() != record.get("sha256"):
            raise ValueError("Microsoft licence text has changed: " + name)
        texts.append(name + "\nSource: " + record.get("url", "") + "\n\n" + data.decode("utf-8-sig"))
    return "\n\n".join(texts)


def build_command(iso, dry_run=False, accept_microsoft_license=False):
    cmd = [player_python(), "-I", "-u", build_script()]
    if iso:
        cmd += ["-Iso", iso]
    if dry_run:
        cmd.append("-WhatIf")
    if accept_microsoft_license and not dry_run:
        cmd.append("-AcceptMicrosoftLicense")
    return cmd


RE_STEP = re.compile(r"^\[(\d+)/(\d+)\]\s+(\w+)\s+-\s+(.*)$")
RE_RESULT = re.compile(r"^\s{2,}(.+?)\s+\((\d+(?:\.\d+)?)s\)\s*$")
RE_NINJA = re.compile(r"^\[(\d+)/(\d+)\]\s")
RE_PERCENT = re.compile(r"\b(\d{1,3})%")


class LogTail(threading.Thread):
    """Follows logs\\build_game.log from a start offset and reports ninja's [done/total] counter."""

    def __init__(self, path, callback):
        super().__init__(daemon=True)
        self.path, self.callback = path, callback
        self.stop_flag = threading.Event()
        try:
            self.pos = os.path.getsize(path)
        except OSError:
            self.pos = 0

    def run(self):
        while not self.stop_flag.wait(0.7):
            try:
                with open(self.path, "rb") as f:
                    f.seek(self.pos)
                    data = f.read()
                    self.pos += len(data)
            except OSError:
                continue
            last = None
            for line in data.decode("utf-8", "replace").splitlines():
                m = RE_NINJA.match(line.strip())
                if m and int(m.group(2)) >= 5:
                    last = (int(m.group(1)), int(m.group(2)))
            if last:
                self.callback(*last)


def kill_tree(proc):
    try:
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=NO_WINDOW,
                       timeout=30, check=True)
    except (OSError, subprocess.SubprocessError):
        try:
            proc.kill()
        except OSError:
            pass


# ------------------------------------------------------------------ the game
def pid_alive(pid):
    try:
        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))     # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ok = ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return bool(ok) and code.value == 259                                # STILL_ACTIVE
    except Exception:
        return False


def run_lock_holder():
    """Text of logs\\run.lock when a live process holds it (dev checkouts share the PC between test runs), else ''."""
    try:
        with open(RUN_LOCK, "r", encoding="utf-8", errors="replace") as f:
            first = (f.readline() or "").strip()
    except OSError:
        return ""
    head = first.split(" ")[0]
    if head == os.environ.get("T4_RUN_LOCK_HELD_BY"):      # test hook: a wrapper script holds the lock for this launcher
        return ""
    if head.isdigit() and pid_alive(int(head)):
        return first
    return ""


def take_run_lock(what="launcher-play"):
    """Only where a dev checkout has tools\\run_lock.ps1. Released = emptied, never deleted (project rule)."""
    if not os.path.isfile(os.path.join(ROOT, "tools", "run_lock.ps1")):
        return False
    os.makedirs(LOG_DIR, exist_ok=True)
    with open(RUN_LOCK, "w", encoding="ascii") as f:
        f.write("%d %s\n" % (os.getpid(), what))
    return True


def release_run_lock():
    try:
        with open(RUN_LOCK, "r", encoding="utf-8", errors="replace") as f:
            first = (f.readline() or "").strip()
        if first.split(" ")[0] == str(os.getpid()):
            with open(RUN_LOCK, "w", encoding="ascii") as f:
                f.write("")
    except OSError:
        pass


_feature_cache = {}


def exe_knows(exe, name):
    """True when the runtime executable contains the environment variable name (so it will honour it)."""
    try:
        st = os.stat(exe)
    except OSError:
        return False
    key = (exe, st.st_size, st.st_mtime_ns, name)
    if key in _feature_cache:
        return _feature_cache[key]
    needle = name.encode("ascii")
    found, tail = False, b""
    try:
        with open(exe, "rb") as f:
            while True:
                chunk = f.read(8 << 20)
                if not chunk:
                    break
                if needle in tail + chunk:
                    found = True
                    break
                tail = chunk[-len(needle):]
    except OSError:
        pass
    _feature_cache[key] = found
    return found


def graphics_env_names():
    """Names of the anti-aliasing / progressive / fullscreen switches: TEKKEN4_AA, TEKKEN4_PROGRESSIVE and
    TEKKEN4_FULLSCREEN. A source checkout's docs\\GRAPHICS.md may name others (first TEKKEN4_* token that contains
    AA / PROGRESSIVE / FULLSCREEN); a release folder without that file uses these three."""
    names = {"aa": "TEKKEN4_AA", "progressive": "TEKKEN4_PROGRESSIVE", "fullscreen": "TEKKEN4_FULLSCREEN"}
    try:
        with open(DOCS_GRAPHICS, "r", encoding="utf-8", errors="replace") as f:
            text = f.read()
        for key, pat in (("aa", r"TEKKEN4_AA[A-Z0-9_]*|TEKKEN4_[A-Z0-9_]*ANTIALIAS[A-Z0-9_]*"),
                         ("progressive", r"TEKKEN4_[A-Z0-9_]*PROGRESSIVE[A-Z0-9_]*"),
                         ("fullscreen", r"TEKKEN4_[A-Z0-9_]*FULLSCREEN[A-Z0-9_]*")):
            m = re.search(pat, text)
            if m:
                names[key] = m.group(0)
    except OSError:
        pass
    return names


def graphics_support(exe):
    """{'aa': bool, 'progressive': bool, 'fullscreen': bool, 'widescreen': bool}: which switches this build knows."""
    names = graphics_env_names()
    out = {k: bool(exe) and exe_knows(exe, v) for k, v in names.items()}
    out["widescreen"] = bool(exe) and exe_knows(exe, "TEKKEN4_WIDESCREEN")
    return out


def game_env(s, exe=None):
    """Environment for Play offline, with the player's graphics and sound options."""
    env = dict(os.environ)
    # A shell used for an online or rollback test must not turn offline play
    # into another network session or replace human input with a test script.
    for name in list(env):
        if name.startswith(("TEKKEN4_NET", "TEKKEN4_RB_")) or name == "TEKKEN4_RAND_SEED":
            env.pop(name)
    env["PS2X_GS_BACKEND"] = "gl"
    env["PS2X_GS_THREADS"] = "auto"
    env["PS2X_DEBUG_PANEL"] = "1" if s.get("debug_panel") else "0"
    env["TEKKEN4_SOUND"] = "1" if s.get("sound") else "0"
    env["TEKKEN4_INTERNAL_RES"] = internal_res(s)
    env.pop("PS2X_GS_HW_SCALE", None)    # the raw override would win over the step
    iso = effective_iso(s)
    if iso:
        env["TEKKEN4_ISO"] = iso
    env["TEKKEN4_WINDOW_TITLE"] = "TEKKEN 4"
    names, sup = graphics_env_names(), graphics_support(exe)
    if RECOMPLAUNCHER:
        env.pop(names["fullscreen"], None)
        env.pop("TEKKEN4_ANISO", None)
    if sup["fullscreen"] and s.get("fullscreen"):
        env[names["fullscreen"]] = "exclusive" if s.get("fullscreen_exclusive") else "1"
    env["TEKKEN4_UNLOCK_ALL"] = "1" if s.get("unlock_all", True) else "0"
    low = s.get("resolution") == "low"
    if sup["aa"]:
        env[names["aa"]] = "fxaa" if s.get("aa") and not low else "off"
    if low:
        env["TEKKEN4_ANISO"] = "1"
    if sup["progressive"]:
        env[names["progressive"]] = "1" if s.get("progressive") else "0"
    env.pop("TEKKEN4_WIDESCREEN", None)  # the launcher's setting, never a value left in the shell
    if sup.get("widescreen"):
        # Only the picture: the simulation is the same with and without it, so it is the player's own choice online
        # too (docs/WIDESCREEN.md).
        env["TEKKEN4_WIDESCREEN"] = "1" if s.get("widescreen") else "0"
    return env


def play_problems(s):
    """List of sentences that stop Play (empty = ready), the first one is the main reason."""
    out = []
    exe, why = find_runtime(s)
    if not exe:
        out.append("The game is not built yet. Open the 'Build' tab and press BUILD GAME.")
    if not os.path.isfile(GAME_ELF):
        out.append("game\\disc\\SLUS_203.28 is missing: the build unpacks it from your ISO ('Build' tab).")
    iso = effective_iso(s)
    if not iso:
        iso = s.get("iso") or ""
        out.append("Your Tekken 4 ISO is needed for the game's data and sound: choose it in the 'Build' tab"
                   + (" (saved path not found: %s)." % iso if iso else "."))
    return out


def tail_lines(path, n=25):
    try:
        with open(path, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - 64 * 1024))
            data = f.read().decode("utf-8", "replace")
        return [l.rstrip() for l in data.splitlines() if l.strip()][-n:]
    except OSError:
        return []


def fight_performance(lines):
    """Summarize disjoint [fight-perf] windows, never boot/menu or net session averages.

    An end record covers only the tail after the last interval. Incomplete or older logs
    without these records return None rather than claiming a speed from startup timing.
    """
    seconds, frames = 0.0, 0
    limits = {}
    windows, slow_seconds = 0, 0.0
    for line in lines:
        if len(line) > 16384 or "[fight-perf] " not in line:
            continue
        fields = dict(re.findall(r"\b([a-z][a-z0-9_]*)=([^\s|]+)", line.split("[fight-perf] ", 1)[1]))
        try:
            if fields.get("event") not in ("interval", "end"):
                continue
            elapsed = float(fields["seconds"])
            count = int(fields["frames"])
            values = {key: float(fields[key]) for key in
                      ("game_fps", "game_speed", "present_fps", "over20_pct", "over33_pct", "max_ms")}
            if not math.isfinite(elapsed) or elapsed < 0.000001 or count <= 0 or count > 1000000000:
                continue
            if any(not math.isfinite(value) or value < 0 for value in values.values()):
                continue
            if values["over33_pct"] > values["over20_pct"] or values["over20_pct"] > 100:
                continue
            rate = count / elapsed
            if not math.isfinite(rate) or rate <= 0 or rate > 1000 or not math.isfinite(seconds + elapsed):
                continue
        except (KeyError, ValueError, OverflowError):
            continue
        seconds += elapsed
        frames += count
        windows += 1
        limit = fields.get("limit", "unknown")
        if rate < 59.94 * 0.97:
            slow_seconds += elapsed
            if limit in ("EE", "VU1", "GS", "GL"):
                limits[limit] = limits.get(limit, 0.0) + elapsed
    if not windows:
        return None
    speed = frames / seconds / 59.94 * 100
    limit = "none" if speed >= 97 else "unknown"
    if limit == "unknown" and slow_seconds:
        cpu_seconds = sum(limits.get(part, 0.0) for part in ("EE", "VU1", "GS"))
        if cpu_seconds >= slow_seconds * 0.6:
            limit = max(("EE", "VU1", "GS"), key=lambda part: limits.get(part, 0.0))
        elif limits.get("GL", 0.0) >= slow_seconds * 0.6:
            limit = "GL"
    return {"seconds": seconds, "frames": frames, "game_speed": round(speed), "windows": windows, "limit": limit}


def fight_performance_log(path=None):
    """Read the last run's fight windows; missing/unreadable logs have no measurement."""
    try:
        with open(path or LAST_RUN_LOG, "r", encoding="utf-8", errors="replace") as source:
            return fight_performance(source)
    except OSError:
        return None


def fight_performance_sentence(performance):
    """One plain sentence, keeping unmeasured runs and unclear limits honest."""
    if not performance:
        return "Fight speed was not recorded in this run."
    speed = performance["game_speed"]
    limit = performance.get("limit")
    if limit in ("EE", "VU1", "GS"):
        return "Fights ran at %d %% speed; processor work was the likely limit." % speed
    if limit == "GL":
        return "Fights ran at %d %% speed; graphics rendering was the likely limit." % speed
    if limit == "unknown":
        return "Fights ran at %d %% speed; no local performance limit was clear." % speed
    return "Fights ran at %d %% speed." % speed


def open_run_log():
    """Keep one previous normal run, for a report made after trying again."""
    if os.path.isfile(LAST_RUN_LOG):
        os.replace(LAST_RUN_LOG, os.path.join(os.path.dirname(LAST_RUN_LOG), "previous_run.log"))
    return open(LAST_RUN_LOG, "wb")


class GameRun:
    """One start of the game: process, log file, exit handling. wait() runs in a thread of the caller."""

    def __init__(self, s):
        self.s = s
        self.proc = None
        self.started = 0.0
        self.stopped_by_user = False
        self.exe, self.exe_why = find_runtime(s)

    def start(self):
        os.makedirs(SAVE_DIR, exist_ok=True)
        os.makedirs(LAUNCHER_LOG_DIR, exist_ok=True)
        env = game_env(self.s, self.exe)
        self.log = open_run_log()
        head = ("T4 launcher start %s\nexe: %s (%s)\ncwd: %s\nargs: %s\nres %s sound %s debug %s iso %s\n----\n"
                % (time.strftime("%Y-%m-%d %H:%M:%S"), self.exe, self.exe_why, SAVE_DIR, GAME_ELF,
                   env["TEKKEN4_INTERNAL_RES"], env["TEKKEN4_SOUND"], env["PS2X_DEBUG_PANEL"],
                   env.get("TEKKEN4_ISO", "-")))
        self.log.write(head.encode("utf-8", "replace"))
        self.log.flush()
        self.started = time.time()
        self.proc = subprocess.Popen([self.exe, GAME_ELF], cwd=SAVE_DIR, env=env, stdout=self.log,
                                     stderr=subprocess.STDOUT, creationflags=NO_WINDOW)

    def stop(self):
        self.stopped_by_user = True
        if self.proc and self.proc.poll() is None:
            kill_tree(self.proc)

    def wait(self):
        """Blocks until the game ends; returns the record stored in settings['last_run']."""
        code = self.proc.wait()
        secs = time.time() - self.started
        try:
            self.log.close()
        except OSError:
            pass
        code32 = code & 0xFFFFFFFF
        crashed = (not self.stopped_by_user) and code32 != 0
        if self.stopped_by_user:
            note = "stopped from the launcher"
        elif code32 == 0:
            note = "closed normally"
        else:
            note = "ended with error code 0x%08X" % code32
        performance = fight_performance_log(LAST_RUN_LOG)
        return {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "seconds": round(secs, 1), "exit": code32,
                "ok": not crashed, "log": LAST_RUN_LOG, "note": note,
                "fight_performance": performance, "fight_summary": fight_performance_sentence(performance)}


DEFAULT_ONLINE_PORT = 7400
PREFLIGHT_TIMEOUT_S = 300   # each PC hashes its game files before the UDP check starts waiting for the other one
PORT_TEXT = "The port must be a number from 1 to 65535."


def parse_port(port):
    """The UDP port as an int 1..65535; ValueError with a plain sentence otherwise."""
    if isinstance(port, bool):
        raise ValueError(PORT_TEXT)
    if isinstance(port, int):
        value = port
    else:
        text = str(port if port is not None else "").strip()
        if not text.isdigit() or not text.isascii():
            raise ValueError(PORT_TEXT)
        value = int(text)
    if not 1 <= value <= 65535:
        raise ValueError(PORT_TEXT)
    return value


def parse_peer(text, port=DEFAULT_ONLINE_PORT):
    """(ipv4, port) from what the joining player typed: 'a.b.c.d' or 'a.b.c.d:port' (a port in the text wins over
    `port`). Host names and IPv6 are refused with a plain sentence (ValueError)."""
    text = (text or "").strip()
    if not text:
        raise ValueError("Enter the host's address, for example 203.0.113.5 or 203.0.113.5:7400.")
    if text.startswith("[") or text.count(":") > 1:
        raise ValueError("IPv6 addresses do not work here. Enter the host's IPv4 address (four numbers with dots).")
    address, sep, port_text = text.partition(":")
    address = address.strip()
    if sep:
        port = port_text.strip()
    try:
        ip = ipaddress.IPv4Address(address)
    except ipaddress.AddressValueError:
        if re.fullmatch(r"[0-9.]+", address):
            raise ValueError("'%s' is not a valid IPv4 address. It has four numbers from 0 to 255 with dots, for "
                             "example 203.0.113.5." % address)
        raise ValueError("Enter the host's IPv4 address (four numbers with dots, for example 203.0.113.5), not a "
                         "name. The host sees it in the line 'Your address for the other player'.")
    if ip.is_unspecified or ip.is_multicast or ip == ipaddress.IPv4Address("255.255.255.255"):
        raise ValueError("'%s' cannot be the host's address. Enter the address the host gave you." % ip)
    return str(ip), parse_port(port)


def online_command(s, role, peer="", port=7400, rounds=None):
    """Use the selected local build with the existing identity/UDP preflight. Join: `peer` is 'a.b.c.d' or
    'a.b.c.d:port' (parse_peer)."""
    if role not in ("host", "join"):
        raise ValueError("Choose Host or Join.")
    if role == "join":
        peer, port = parse_peer(peer, port)     # a port after the colon wins; the field is checked only without one
    else:
        port = parse_port(port)
    if rounds is not None and (isinstance(rounds, bool) or not isinstance(rounds, int) or not 1 <= rounds <= 5):
        raise ValueError("Rounds to win must be 1..5.")
    problems = play_problems(s)
    if problems:
        raise ValueError("\n".join(problems))
    iso = effective_iso(s)
    found = iso_disc_id(iso) if iso else None
    if found is not None and found != TEKKEN4_DISC_ID:
        # The game reads the disc image itself and the check between the PCs does not cover it: never go online
        # with an image that is proven to be another disc.
        raise ValueError(other_disc_text(found) + " Choose your Tekken 4 image in the 'Build' tab.")
    exe = find_runtime(s)[0]
    exe_dir = os.path.dirname(exe)
    build_dir = os.path.dirname(exe_dir)
    out_dir = os.path.dirname(build_dir)
    if os.path.basename(exe_dir).lower() != "ps2xruntime" or os.path.basename(out_dir).lower() != "out":
        raise ValueError("Online needs a local build under <source>/out/<build>/ps2xRuntime. Select that runtime first.")
    if not os.path.isfile(os.path.join(exe_dir, "t4net_build.json")):
        raise ValueError("The online build identity (t4net_build.json) is missing. Build the game again in the "
                         "'Build' tab.")
    cmd = [player_python(), "-I", "-u", os.path.join(ROOT, "tools", "net_play.py"), "-Port", str(port), "-Iso", iso,
           "-Src", os.path.dirname(out_dir), "-BuildDir", os.path.basename(build_dir), "-Delay", "auto", "-Sound", "1",
           "-PreflightTimeoutSeconds", str(PREFLIGHT_TIMEOUT_S)]
    if not s.get("auto_vs", True):
        cmd.append("-NoAutoVs")    # both PCs must agree: the game refuses a peer with the other setting
    if rounds is not None:
        cmd += ["-Rounds", str(rounds)]
    return cmd + (["-Host"] if role == "host" else ["-Join", peer])


def local_ipv4_addresses():
    """IPv4 addresses this PC can give the other player, best first. Sends no packet: a UDP connect only picks the
    route. Loopback, link-local, multicast and 0.0.0.0 are left out; [] when nothing is found."""
    found = []
    try:
        route = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            route.connect(("192.0.2.1", 9))         # TEST-NET-1: never reached, only routed
            found.append(route.getsockname()[0])
        finally:
            route.close()
    except OSError:
        pass
    try:
        found += [info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)]
    except OSError:
        pass
    keep = []
    for text in found:
        try:
            addr = ipaddress.IPv4Address(text)
        except (ipaddress.AddressValueError, ValueError, TypeError):
            continue
        if addr.is_loopback or addr.is_unspecified or addr.is_link_local or addr.is_multicast or str(addr) in keep:
            continue
        keep.append(str(addr))
    return keep


# Lines that tools/net_play.py and tools/net_preflight.py print into the online log (contract with those files), and the
# state each one means. The first matching mark of a line decides that line; online_state() keeps the most severe state
# of the whole log. net_* lines come from the helper following the game's net.log.
ONLINE_MARKS = (
    ("net_desync:", "desync"), ("NETDESYNC", "desync"), ("net_sync: not in sync", "desync"),
    ("net_peer_lost:", "peer_lost"),
    ("net_no_session:", "offline"),
    ("net_connected:", "playing"),
    ("DIFFERENT auto_vs", "settings"),
    ("DIFFERENT ", "mismatch"), ("build_mismatch:", "mismatch"),
    ("udp_timeout:", "timeout"),
    ("udp_bind_failed:", "port_busy"),
    ("invalid_identity:", "identity"), ("Build identity check failed", "identity"),
    ("invalid_bind:", "config"), ("invalid_local_port:", "config"),
    ("invalid_peer:", "peer"),
    ("MATCH:", "check_passed"), ("UDP OK:", "check_passed"), ("Starting the game.", "check_passed"),
    ("Peer build:", "checking"), ("Hashing your game files", "checking"), ("Build id:", "checking"),
    ("UDP check:", "waiting"),
    ("Game exit code:", "exit"),
)
# Most severe first. A run shows the most severe state it reached, never a calmer later line.
ONLINE_SEVERITY = ("desync", "peer_lost", "offline", "mismatch", "settings", "timeout", "port_busy", "identity",
                   "config", "peer", "playing", "check_passed", "waiting", "checking", "starting")
ONLINE_STATES = ONLINE_SEVERITY + ("ended",)


def online_state(lines):
    """State of one online run from its log lines (tools/net_play.py output): the most severe state seen.
    'playing' only after the helper's net_connected: line; 'ended' only when 'Game exit code:' follows a clean
    'playing'. 'starting' for an empty log or one without any known line."""
    rank = {name: i for i, name in enumerate(ONLINE_SEVERITY)}
    best = "starting"
    different = set()           # fields of the DIFFERENT lines seen so far
    last = None                 # kind of the last line that carried a mark
    for line in lines or ():
        line = str(line)
        state = next((kind for text, kind in ONLINE_MARKS if text in line), None)
        if state is None:
            continue
        last = state
        if state == "exit":
            continue
        if state in ("mismatch", "settings") and "DIFFERENT " in line:
            different.add(line.split("DIFFERENT ", 1)[1].split(":", 1)[0].strip())
        elif state == "mismatch" and different == {"auto_vs"}:
            state = "settings"      # build_mismatch: after a DIFFERENT auto_vs line and nothing else
        if rank[state] < rank[best]:
            best = state
    if best == "playing" and last == "exit":
        return "ended"
    return best


def online_crashed(state, exit_code, stopped=False):
    """True when an online run's game died: not stopped from the launcher, a non-zero exit code and a calm state in
    which the game had started (check passed, playing, ended). The helper returns the game's own exit code; a normal
    close and a lost peer end with 0, a failed check ends with 1 and a severe state."""
    return bool(not stopped and (exit_code or 0) & 0xFFFFFFFF and state in ("check_passed", "playing", "ended"))


def version_info(s=None):
    """{'version': the release's version or 'source checkout', 'build_id': the online build id of the game program
    the launcher would start, or ''}. Both players need the same two."""
    rel = read_json(os.path.join(ROOT, "release.json"))
    version = rel.get("version") if isinstance(rel, dict) else None
    build_id = ""
    try:
        exe = find_runtime(s)[0]
        if exe:
            stamp = read_json(os.path.join(os.path.dirname(exe), "t4net_build.json"))
            if isinstance(stamp, dict) and isinstance(stamp.get("id"), str):
                build_id = stamp["id"]
    except Exception:
        build_id = ""
    return {"version": version if isinstance(version, str) and version else "source checkout", "build_id": build_id}


def online_log_state(path=None):
    """online_state() of an online run's log file (the launcher's last_run.log by default). Never raises."""
    try:
        with open(path or LAST_RUN_LOG, "rb") as f:
            f.seek(0, os.SEEK_END)
            size = f.tell()
            f.seek(max(0, size - (4 << 20)))         # the helper's log is a few kB; the whole run, not only its tail
            data = f.read().decode("utf-8", "replace")
        return online_state(data.splitlines())
    except Exception:
        return "starting"


class OnlineRun(GameRun):
    """One cold online process, including the existing preflight; no lobby."""

    def __init__(self, s, role, peer="", port=7400, rounds=None):
        super().__init__(s)
        self.command = online_command(s, role, peer, port, rounds)
        # the port the run uses (Join: a port typed after the address wins over the field)
        self.port = int(self.command[self.command.index("-Port") + 1]) if "-Port" in self.command else None

    def start(self):
        os.makedirs(LAUNCHER_LOG_DIR, exist_ok=True)
        self.log = open_run_log()
        self.started = time.time()
        try:
            self.proc = subprocess.Popen(self.command, cwd=ROOT, env=game_env(self.s, self.exe),
                                         stdout=self.log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        except OSError:
            self.log.close()
            raise

    def wait(self):
        """The GameRun record plus 'online_state' (online_state() of the log) and 'crash' (online_crashed()). A failed
        online run (no answer, different builds, ...) is a connection result, not a game crash."""
        record = super().wait()
        state = online_log_state(LAST_RUN_LOG)
        record["online_state"] = state
        record["crash"] = online_crashed(state, record["exit"], self.stopped_by_user)
        if self.stopped_by_user:
            pass
        elif record["crash"]:
            record["note"] = "online game stopped unexpectedly (error code 0x%08X, last state: %s)" % (record["exit"], state)
        elif record["ok"]:
            record["note"] = "online helper finished (%s); see the log for connection and game results" % state
        else:
            record["note"] = "online, last state: %s (helper exit %d)" % (state, record["exit"])
        return record


# ------------------------------------------------------------------ window screenshot (PrintWindow -> PNG)
def capture_window(hwnd, path):
    """Saves the window (also when covered) as PNG with PrintWindow(PW_RENDERFULLCONTENT). Returns (w, h)."""
    check_output_path(path)
    user32, gdi32 = ctypes.windll.user32, ctypes.windll.gdi32

    class RECT(ctypes.Structure):
        _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]

    class BIH(ctypes.Structure):
        _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", ctypes.c_int32), ("biHeight", ctypes.c_int32),
                    ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16), ("biCompression", ctypes.c_uint32),
                    ("biSizeImage", ctypes.c_uint32), ("biXPelsPerMeter", ctypes.c_int32),
                    ("biYPelsPerMeter", ctypes.c_int32), ("biClrUsed", ctypes.c_uint32),
                    ("biClrImportant", ctypes.c_uint32)]

    rc = RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rc))
    w, h = rc.r - rc.l, rc.b - rc.t
    hdc = user32.GetWindowDC(hwnd)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    gdi32.SelectObject(mdc, bmp)
    user32.PrintWindow(hwnd, mdc, 2)
    bih = BIH(ctypes.sizeof(BIH), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bih), 0)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(hwnd, hdc)
    raw = bytearray()
    row = w * 4
    data = buf.raw
    for y in range(h):
        raw.append(0)
        line = data[y * row:(y + 1) * row]
        rgb = bytearray(w * 3)               # BGRA -> RGB
        rgb[0::3], rgb[1::3], rgb[2::3] = line[2::4], line[1::4], line[0::4]
        raw += rgb

    def chunk(tag, body):
        c = tag + body
        return len(body).to_bytes(4, "big") + c + (zlib.crc32(c) & 0xFFFFFFFF).to_bytes(4, "big")

    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", w.to_bytes(4, "big") + h.to_bytes(4, "big") + b"\x08\x02\x00\x00\x00")
           + chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b""))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(png)
    return w, h


def check_output_path(path):
    """Also constrain explicit exports such as --screenshot and Save problem report."""
    if not RECOMPLAUNCHER or inside_root(path):
        return
    data = os.path.normcase(os.path.realpath(os.environ.get("RECOMPLAUNCHER_DATA") or ROOT))
    try:
        if os.path.commonpath((data, os.path.normcase(os.path.realpath(path)))) == data:
            return
    except ValueError:   # another drive
        pass
    raise ValueError("Choose a file inside the Tekken 4 installation or its RecompLauncher data folder.")


def configure_recomplauncher():
    """Keep both launcher entry points and the tools they spawn in this install or its data folder."""
    data = os.path.abspath(os.environ.get("RECOMPLAUNCHER_DATA") or ROOT)
    cache = os.path.join(data, "cache")
    # Prepare gets a private temp folder. Play normally inherits the system's temp instead.
    temp = os.environ.get("TEMP")
    if not temp or not inside_root(temp):
        temp = os.path.join(cache, "tmp")
    profile = os.path.join(cache, "profile")
    paths = dict(OPENRECOMP_HOME=data, APPDATA=os.path.join(profile, "Roaming"),
                 LOCALAPPDATA=os.path.join(profile, "Local"), HOME=profile, USERPROFILE=profile,
                 TEMP=temp, TMP=temp, TMPDIR=temp)
    for path in set(paths.values()):
        os.makedirs(path, exist_ok=True)
    os.environ.update(paths)
    if os.name == "nt":
        os.environ["HOMEDRIVE"], os.environ["HOMEPATH"] = os.path.splitdrive(profile)
    # A development shell must not send output, build tools or the runner to a different tree.
    for name in ("T4_MSVC_CACHE", "TEKKEN4_BUILD_DIR", "TEKKEN4_SRC", "T4_LAUNCHER_RUNTIME", "PS2X_GAME_DLL",
                 "GOW_VU1N_RECORD", "PS2X_GS_FRAME_DUMP", "TEKKEN4_STATE_PROBE_FILE",
                 "TEKKEN4_HUD_BADGE_SHEET", "TEKKEN4_FRAME_SHOTS", "TEKKEN4_HUD_SHOTS", "TEKKEN4_NET_SHOTS"):
        os.environ.pop(name, None)


if RECOMPLAUNCHER:
    configure_recomplauncher()
