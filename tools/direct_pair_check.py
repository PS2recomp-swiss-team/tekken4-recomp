#!/usr/bin/env python3
"""Direct Host/Join pair check through the standalone launcher's own command builder (the method of gate G4).

    python -I tools/direct_pair_check.py --t4 <built release folder> --port P --out DIR
        [--phases A,B,C] [--intro-early host|join] [--iso <Tekken 4 (USA).iso>] [--budget SECONDS] [--dry-run]

Two games on this PC over 127.0.0.1, one Host and one Join, both started with the command that
<t4>\\launcher\\t4core.py's online_command() builds (tools\\net_play.py: build identity, UDP check, then the game),
environment = game_env(settings) of that same t4core.py plus the mute / background set and
TEKKEN4_NET_BIND=127.0.0.1, priority BelowNormal.

  A  the launcher's commands unchanged (player profile, automatic VS): both helpers print MATCH: and UDP OK:, both
     net.log files hold "connected (", both games reach VS character select by themselves; after both windows are
     closed normally every NETHASH of the common frames is equal and there is no DESYNC / NETDESYNC line.
  B  the same commands plus -UseInheritedProfile, the helper's own profile values set by hand except scripted pads
     (the session of tools/net_smooth_pair.py: VS Battle, Kazuya vs Paul, both pads fuzzed from frame 2700) and
     TEKKEN4_NET_END: the final NETSUMMARY says hashes compared > 0 and mismatches 0 on both sides, no NETDESYNC, and
     docs/rollback/net_compare.py agrees. This is "launcher command + test profile", not the player profile.
  C  a second match on the same port with B's profile: the fight is reached, the joiner's window is closed normally
     in the middle of it; the host's net.log says "peer lost (peer_quit)"; then the host is closed; no process of
     ours is left and the port is free again.

Live state is read from net.log (the game flushes it per line) and from the two rb_frames.log lines the game flushes
itself (NETAUTO_VS); everything else in rb_frames.log is read only after the game has exited. The windows open
unfocused (PS3_WINDOW_BACKGROUND=1); a window is closed with WM_CLOSE, the way a player closes it. The tool takes no
lock (wrap it in the heavy slot), prints every path it writes to before it starts, refuses a T4 folder outside
D:\\night-1205\\t4 and ends only processes it started. Exit code 0 = every selected phase passed, 1 = a phase failed
or was skipped, 2 = refused before anything started.
"""
import argparse
import ctypes
import ctypes.wintypes as W
import importlib.util
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(TOOL_DIR)
T4_ROOTS = (r"D:\night-1205\t4",)                         # a T4 folder must be inside one of these
OUT_ROOTS = (r"D:\night-1205\t4", r"C:\T5DROnline\build\coordination\night-1205")
DEFAULT_ISO = r"D:\tekken4-us\Tekken 4 (USA).iso"
NET_COMPARE = os.path.join(REPO, "docs", "rollback", "net_compare.py")

MUTE_ENV = {"TEKKEN4_AUDIO_MUTE": "1", "PS3_AUDIO_MUTE": "1", "TEKKEN4_MOVIE_GAIN": "0", "PS3_WINDOW_BACKGROUND": "1",
            "PS2X_NO_MESSAGE_BOX": "1", "PS2X_DEBUG_PANEL": "0", "TEKKEN4_NET_BIND": "127.0.0.1"}

# tools/net_smooth_pair.py lines 100-105: the scripted session (VS Battle, Kazuya vs Paul, laboratory = 4 x Left).
SCRIPT_LEFT = ",".join("%d:Left" % (1900 + 60 * i) for i in range(4))
SCRIPT_ENV = {
    "TEKKEN4_RAND_SEED": "1", "TEKKEN4_NET_LOCALPAD": "0", "TEKKEN4_NET_AUTO_VS": "0",
    "TEKKEN4_RB_INPUT": "500:Start,800:Start,1100:Down,1140:Down,1180:Cross,1500:Cross,1700:Cross",
    "TEKKEN4_RB_INPUT2": "1560:Cross,1700:Cross,%s,2500:Cross" % SCRIPT_LEFT,
    "TEKKEN4_RB_FUZZ": "2700", "TEKKEN4_RB_FUZZ2": "2700",
}
# tools/net_play.py player_environment(): the player profile, set by hand because -UseInheritedProfile skips it.
# LOCALPAD and AUTO_VS come from SCRIPT_ENV instead (scripted pads; the script walks the menus itself).
PROFILE_ENV = dict({"TEKKEN4_NET_" + n: "0" for n in
                    "STRICT_HELLO DELAY_MATCH COST_PROFILE HASH_PROFILE SIM_SAFE_WAIT REFRESH_RC".split()},
                   **{"TEKKEN4_NET_" + n: "1" for n in "TIMESYNC EARLY LAZY COALESCE DIAG".split()},
                   TEKKEN4_RB_AUDIO_TIMELINE="0", TEKKEN4_NET_MAXPRED="8")

GAME_EXE = "ps2entryrunner.exe"
REPOST_SECONDS = 2.0
PHASE_NAMES = {"A": "launcher command, player profile", "B": "launcher command + test profile (scripted fight)",
               "C": "second match on the same port, joiner leaves mid-fight"}


# ------------------------------------------------------------------ paths
def norm(path):
    return os.path.normcase(os.path.abspath(path))


def inside(path, roots):
    """True when `path` is one of `roots` or below one (case-insensitive, after making it absolute)."""
    p = norm(path)
    for root in roots:
        r = norm(root)
        try:
            if os.path.commonpath((p, r)) == r:
                return True
        except ValueError:              # another drive
            pass
    return False


# ------------------------------------------------------------------ log readers (pure: text in, facts out)
def read_text(path):
    """Whole file as text ('' when missing); opened shared, so a file the game still writes can be read."""
    try:
        with open(path, "rb") as f:
            return f.read().decode("utf-8", "replace")
    except OSError:
        return ""


RE_LOGS = re.compile(r"^(host|join): build (\S*), diagnostics=\S+, logs: (.+?)\s*$", re.M)
RE_EXIT = re.compile(r"^Game exit code: (-?\d+)\.", re.M)


def helper_facts(text):
    """Facts from the helper's (tools/net_play.py) console output."""
    m = RE_LOGS.search(text)
    e = RE_EXIT.search(text)
    return {
        "match": "MATCH:" in text,
        "udp_ok": "UDP OK:" in text,
        "run_dir": m.group(3) if m else "",
        "build": m.group(2) if m else "",
        "starting": "Starting the game." in text,
        "game_exit": int(e.group(1)) if e else None,
        "identity_failed": "Build identity check failed" in text,
        "different": [l.strip() for l in text.splitlines() if l.startswith("DIFFERENT ")],
        "failure_lines": [l.strip() for l in text.splitlines()
                          if l.split(":", 1)[0] in ("build_mismatch", "udp_timeout", "udp_bind_failed", "invalid_bind",
                                                    "invalid_local_port", "invalid_peer", "invalid_identity")],
        "net_lines": [l.strip() for l in text.splitlines()
                      if l.startswith(("net_connected:", "net_no_session:", "net_peer_lost:", "net_desync:"))],
        "peer_lost_line": any(l.startswith("net_peer_lost:") for l in text.splitlines()),
    }


RE_CONNECTED = re.compile(r"\bconnected \((host|join)[^)]*\)")
RE_CANNOT = re.compile(r"\bcannot connect \(([a-z_]+)\)")
RE_LOST = re.compile(r"\bpeer lost \(([a-z_]+)\)")
RE_DIAG = re.compile(r"\bNETDIAG local=(\d+)")
RE_NETEND = re.compile(r"\bNETEND at frame (\d+)")
RE_MATCH_END = re.compile(r"\bmatch ended at frame (\d+): (.*)$", re.M)


def net_facts(text):
    """Facts from a game's net.log (flushed per line, so this also works while the game runs)."""
    diag = RE_DIAG.findall(text)
    end = RE_NETEND.search(text)
    m = RE_MATCH_END.search(text)
    return {
        "connected": bool(RE_CONNECTED.search(text)),
        "cannot_connect": RE_CANNOT.findall(text),
        "peer_lost": RE_LOST.findall(text),
        "desync_lines": [l.strip() for l in text.splitlines() if "DESYNC at frame" in l],
        "local_frame": int(diag[-1]) if diag else 0,
        "netend": int(end.group(1)) if end else None,
        "match_end": (int(m.group(1)), m.group(2).strip()) if m else None,
    }


RE_HASH = re.compile(r"^NETHASH f=(\d+) h=([0-9a-f]+) ram=([0-9a-f]+) iop=([0-9a-f]+) cyc=(\d+)", re.M)
RE_SUMMARY = re.compile(r"^(NETSUMMARY(?: final)?)\b.*?hashes compared (\d+) mismatches (\d+)", re.M)
RE_AUTOVS = re.compile(r"^NETAUTO_VS (select|timeout) f=(\d+)", re.M)
RE_SCENE = re.compile(r"^NETSCENE f=(\d+) scene=(\d+) type=(\d+)", re.M)


def rb_facts(text):
    """Facts from a game's rb_frames.log. Only the NETAUTO_VS line is flushed at once; read the rest after exit."""
    hashes = {int(m.group(1)): (m.group(2), m.group(3), m.group(4), int(m.group(5))) for m in RE_HASH.finditer(text)}
    summaries = [(m.group(1), int(m.group(2)), int(m.group(3))) for m in RE_SUMMARY.finditer(text)]
    finals = [s for s in summaries if s[0] == "NETSUMMARY final"]
    autovs = RE_AUTOVS.findall(text)
    scenes = [(int(f), int(s), int(t)) for f, s, t in RE_SCENE.findall(text)]
    return {
        "hashes": hashes,
        "netdesync": len(re.findall(r"^NETDESYNC\b", text, re.M)),
        "summaries": summaries,
        "final": finals[-1] if finals else None,
        "autovs": (autovs[-1][0], int(autovs[-1][1])) if autovs else None,
        "fight_scene": next((f for f, s, t in scenes if s == 4 and t == 3), None),     # VS fight (game type 3)
        "netend": bool(re.search(r"^NETEND\b", text, re.M)),
    }


def compare_hashes(a, b):
    """(frames compared, list of differing frames) over the frames both sides hashed."""
    common = sorted(set(a) & set(b))
    return len(common), [f for f in common if a[f] != b[f]]


# ------------------------------------------------------------------ verdicts (pure)
def _common_checks(side_facts, reasons):
    for side in ("host", "join"):
        h, n = side_facts[side]["helper"], side_facts[side]["net"]
        if not h["match"]:
            reasons.append("%s helper printed no MATCH: line%s" % (side, (" (" + "; ".join(h["different"] + h["failure_lines"]) + ")")
                                                                      if h["different"] or h["failure_lines"] else ""))
        if not h["udp_ok"]:
            reasons.append("%s helper printed no UDP OK: line" % side)
        if not n["connected"]:
            reasons.append("%s net.log has no 'connected (' line%s" % (side, (" (cannot connect: %s)" % ", ".join(n["cannot_connect"]))
                                                                            if n["cannot_connect"] else ""))
        if n["desync_lines"]:
            reasons.append("%s net.log: %s" % (side, n["desync_lines"][0]))
        if side_facts[side]["rb"]["netdesync"]:
            reasons.append("%s rb_frames.log: %d NETDESYNC line(s)" % (side, side_facts[side]["rb"]["netdesync"]))


def _hash_check(side_facts, reasons, need_frames=True):
    count, bad = compare_hashes(side_facts["host"]["rb"]["hashes"], side_facts["join"]["rb"]["hashes"])
    if bad:
        reasons.append("NETHASH differs at %d of %d common frames (first f=%d)" % (len(bad), count, bad[0]))
    elif need_frames and not count:
        reasons.append("no common NETHASH frame to compare")
    return count, len(bad)


def verdict_a(side_facts, closes):
    """Phase A. side_facts[side] = {'helper':..., 'net':..., 'rb':...}; closes[side] = how the game ended."""
    reasons = []
    _common_checks(side_facts, reasons)
    for side in ("host", "join"):
        av = side_facts[side]["rb"]["autovs"]
        if not av or av[0] != "select":
            reasons.append("%s did not reach VS character select by itself (%s)" % (side, "NETAUTO_VS %s f=%d" % av if av else "no NETAUTO_VS line"))
        if closes.get(side) != "window":
            reasons.append("%s game was not ended by a normal window close (%s)" % (side, closes.get(side)))
    count, bad = _hash_check(side_facts, reasons)
    return {"ok": not reasons, "reasons": reasons, "hash_frames": count, "hash_bad": bad}


def verdict_b(side_facts, closes, compare_rc):
    """Phase B: scripted fight to TEKKEN4_NET_END; final NETSUMMARY on both sides; net_compare.py exit 0."""
    reasons = []
    _common_checks(side_facts, reasons)
    for side in ("host", "join"):
        rb, n = side_facts[side]["rb"], side_facts[side]["net"]
        fin = rb["final"]
        if not fin:
            reasons.append("%s rb_frames.log has no 'NETSUMMARY final' line" % side)
        elif fin[1] <= 0 or fin[2] != 0:
            reasons.append("%s final NETSUMMARY: hashes compared %d mismatches %d" % (side, fin[1], fin[2]))
        if n["netend"] is None:
            reasons.append("%s net.log has no NETEND (the scripted end frame was not reached)" % side)
        if rb["fight_scene"] is None:
            reasons.append("%s rb_frames.log shows no fight (no NETSCENE scene=4)" % side)
        if closes.get(side) != "window":
            reasons.append("%s game was not ended by a normal window close (%s)" % (side, closes.get(side)))
    count, bad = _hash_check(side_facts, reasons)
    if compare_rc != 0:
        reasons.append("docs/rollback/net_compare.py exit code %s" % compare_rc)
    return {"ok": not reasons, "reasons": reasons, "hash_frames": count, "hash_bad": bad}


def verdict_c(side_facts, closes, fight_frame, peer_quit_line_expected, leftovers, port_free):
    """Phase C: fight reached, joiner closed mid-fight, host saw peer_quit, nothing left, port free."""
    reasons = []
    _common_checks(side_facts, reasons)
    host = side_facts["host"]
    if not fight_frame:
        reasons.append("the host did not reach the frame where the joiner was to leave")
    if host["rb"]["fight_scene"] is None:
        reasons.append("host rb_frames.log shows no fight (no NETSCENE scene=4)")
    if closes.get("join") != "window":
        reasons.append("joiner was not ended by a normal window close (%s)" % closes.get("join"))
    if "peer_quit" not in host["net"]["peer_lost"]:
        reasons.append("host net.log has no 'peer lost (peer_quit)' (peer lost: %s)" % (", ".join(host["net"]["peer_lost"]) or "none"))
    if peer_quit_line_expected and not host["helper"]["peer_lost_line"]:
        reasons.append("host helper printed no net_peer_lost: line (this folder's helper has that line)")
    if closes.get("host") != "window":
        reasons.append("host was not ended by a normal window close (%s)" % closes.get("host"))
    count, bad = _hash_check(side_facts, reasons, need_frames=False)
    if leftovers:
        reasons.append("still running after the phase: %s" % ", ".join(leftovers))
    if not port_free:
        reasons.append("the UDP port is still in use after the phase")
    return {"ok": not reasons, "reasons": reasons, "hash_frames": count, "hash_bad": bad}


# ------------------------------------------------------------------ Windows process helpers (our own processes only)
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", W.DWORD), ("cntUsage", W.DWORD), ("th32ProcessID", W.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", W.DWORD), ("cntThreads", W.DWORD),
                ("th32ParentProcessID", W.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", W.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = W.HANDLE
    k.CreateToolhelp32Snapshot.argtypes = [W.DWORD, W.DWORD]
    k.Process32FirstW.argtypes = k.Process32NextW.argtypes = [W.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    k.OpenProcess.restype = W.HANDLE
    k.OpenProcess.argtypes = [W.DWORD, W.BOOL, W.DWORD]
    k.CloseHandle.argtypes = [W.HANDLE]
    k.GetExitCodeProcess.argtypes = [W.HANDLE, ctypes.POINTER(W.DWORD)]
    k.TerminateProcess.argtypes = [W.HANDLE, W.UINT]
    k.SetPriorityClass.argtypes = [W.HANDLE, W.DWORD]
    k.QueryFullProcessImageNameW.argtypes = [W.HANDLE, W.DWORD, W.LPWSTR, ctypes.POINTER(W.DWORD)]
    return k


def processes():
    """[(pid, parent pid, exe name lower-case)] of every process."""
    k = _k32()
    snap = k.CreateToolhelp32Snapshot(2, 0)            # TH32CS_SNAPPROCESS
    out = []
    if not snap or snap == W.HANDLE(-1).value:
        return out
    e = PROCESSENTRY32W()
    e.dwSize = ctypes.sizeof(e)
    ok = k.Process32FirstW(snap, ctypes.byref(e))
    while ok:
        out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile.lower()))
        ok = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def image_path(pid):
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)              # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    buf = ctypes.create_unicode_buffer(1024)
    size = W.DWORD(1024)
    ok = k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size))
    k.CloseHandle(h)
    return buf.value if ok else ""


def pid_alive(pid):
    k = _k32()
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    code = W.DWORD()
    ok = k.GetExitCodeProcess(h, ctypes.byref(code))
    k.CloseHandle(h)
    return bool(ok) and code.value == 259


_ENUM_PROC = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)


def _u32():
    u = ctypes.WinDLL("user32", use_last_error=True)
    u.EnumWindows.argtypes = [_ENUM_PROC, W.LPARAM]
    u.GetWindowThreadProcessId.argtypes = [W.HWND, ctypes.POINTER(W.DWORD)]
    u.IsWindowVisible.argtypes = [W.HWND]
    u.PostMessageW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]
    return u


def window_handles(pid):
    """Visible top-level windows of a process."""
    u = _u32()
    found = []
    def cb(hwnd, _):
        owner = W.DWORD()
        u.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value == pid and u.IsWindowVisible(hwnd):
            found.append(hwnd)
        return True
    u.EnumWindows(_ENUM_PROC(cb), 0)
    return found


def close_windows(pid):
    """WM_CLOSE to every visible window of the process: what the window's close button does. Returns the count."""
    u = _u32()
    hwnds = window_handles(pid)
    for hwnd in hwnds:
        u.PostMessageW(hwnd, 0x0010, 0, 0)
    return len(hwnds)


def terminate(pid):
    k = _k32()
    h = k.OpenProcess(0x0001 | 0x1000, False, pid)     # PROCESS_TERMINATE
    if h:
        k.TerminateProcess(h, 1)
        k.CloseHandle(h)


def below_normal(pid):
    k = _k32()
    h = k.OpenProcess(0x0200 | 0x1000, False, pid)     # PROCESS_SET_INFORMATION
    if h:
        k.SetPriorityClass(h, 0x4000)
        k.CloseHandle(h)


def port_free(port):
    """True when UDP <port> can be bound on 0.0.0.0 and 127.0.0.1 (nothing of ours or anyone else's holds it)."""
    for addr in ("0.0.0.0", "127.0.0.1"):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            s.bind((addr, port))
        except OSError:
            return False
        finally:
            s.close()
    return True


# ------------------------------------------------------------------ the launcher's own core
def load_core(t4):
    """<t4>\\launcher\\t4core.py loaded by path under its own module name (the way OpenRecomp-FGC loads it)."""
    path = os.path.join(t4, "launcher", "t4core.py")
    spec = importlib.util.spec_from_file_location("t4core_direct_pair_check", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def clean_process_env(home):
    """This process's environment without test switches; the profile folders point into `home` (find_isos lists the
    home folder's Downloads / Desktop / Documents)."""
    for name in list(os.environ):
        if name.upper().startswith(("TEKKEN4_", "PS2X_", "PS3_", "T4_LAUNCHER_", "OPENRECOMP_", "GOW_")):
            os.environ.pop(name)
    for key in ("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA"):
        p = os.path.join(home, key)
        os.makedirs(p, exist_ok=True)
        os.environ[key] = p


class Side:
    def __init__(self, name, cmd, env, folder, t4):
        self.name, self.cmd, self.env, self.folder, self.t4 = name, cmd, env, folder, t4
        self.proc = None
        self.game = None                    # pid of ps2EntryRunner.exe started by this helper
        self.close = "running"
        self.close_seconds, self.closed_at, self.close_posts = None, None, 0
        self.log_path = os.path.join(folder, "helper.txt")

    def start(self):
        os.makedirs(self.folder, exist_ok=True)
        with open(os.path.join(self.folder, "command.json"), "w", encoding="utf-8") as f:
            json.dump({"cmd": self.cmd, "env": {k: v for k, v in sorted(self.env.items())
                                                if k.startswith(("TEKKEN4_", "PS2X_", "PS3_"))}}, f, indent=1)
        self.out = open(self.log_path, "wb")
        self.proc = subprocess.Popen(self.cmd, cwd=self.t4, env=self.env, stdout=self.out, stderr=subprocess.STDOUT,
                                     creationflags=0x08000000 | 0x4000)     # CREATE_NO_WINDOW | BELOW_NORMAL

    def helper(self):
        return helper_facts(read_text(self.log_path))

    def run_dir(self):
        d = self.helper()["run_dir"]
        return d if d and inside(d, (self.t4,)) else ""

    def net(self):
        d = self.run_dir()
        return net_facts(read_text(os.path.join(d, "net.log"))) if d else net_facts("")

    def rb(self):
        d = self.run_dir()
        return rb_facts(read_text(os.path.join(d, "rb_frames.log"))) if d else rb_facts("")

    def find_game(self):
        if self.game is None and self.proc:
            for pid, parent, exe in processes():
                if parent == self.proc.pid and exe == GAME_EXE:
                    self.game = pid
                    below_normal(pid)        # it inherits BelowNormal from the helper; set again in case it rose
                    break
        return self.game

    def game_alive(self):
        return bool(self.find_game()) and pid_alive(self.game)

    def helper_alive(self):
        return bool(self.proc) and self.proc.poll() is None

    def close_window(self, wait_s):
        """WM_CLOSE to the game window; waits for the game and the helper. Records how the game ended."""
        if not self.game_alive():
            self.close = "already ended" if self.game else "never started"
            return
        t0 = time.time()
        posted = 0
        while time.time() - t0 < wait_s and self.game_alive():
            # A player whose click did not close the window clicks again: one WM_CLOSE every REPOST_SECONDS. The
            # rehearsal on 0.1.5-beta needed several (the runtime's second PollInputEvents per frame can drop the
            # close request), so the count is recorded.
            if not posted or time.time() - posted >= REPOST_SECONDS:
                if close_windows(self.game):
                    posted = time.time()
                    self.close_posts += 1
            time.sleep(0.25)
        if self.game_alive():
            self.close = "killed after %d s without exit" % wait_s
            terminate(self.game)
        else:
            self.close = "window" if posted else "ended without a window"
        self.close_seconds = round(time.time() - t0, 1)         # from the first WM_CLOSE to the game's exit
        self.closed_at = time.strftime("%H:%M:%S")
        try:
            self.proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            pass

    def stop(self):
        """End whatever of ours still runs (game first, then its helper)."""
        if self.find_game() and pid_alive(self.game):
            terminate(self.game)
            if self.close == "running":
                self.close = "killed by the tool"
        if self.helper_alive():
            self.proc.kill()
            try:
                self.proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                pass
        try:
            self.out.close()
        except (OSError, AttributeError):
            pass

    def keep_logs(self):
        d = self.run_dir()
        if not d:
            return
        dst = os.path.join(self.folder, "game")
        os.makedirs(dst, exist_ok=True)
        for n in ("net.log", "rb_frames.log", "run_info.json", "preflight.json", "build_identity.json", "stdout.txt",
                  "stderr.txt"):
            if os.path.isfile(os.path.join(d, n)):
                shutil.copy2(os.path.join(d, n), os.path.join(dst, n))

    def facts(self):
        return {"helper": self.helper(), "net": self.net(), "rb": self.rb()}


def leftovers(t4, sides):
    """Our processes still alive, plus any ps2EntryRunner.exe whose image is inside the T4 folder."""
    out = []
    for s in sides:
        if s.helper_alive():
            out.append("%s helper pid %d" % (s.name, s.proc.pid))
        if s.game and pid_alive(s.game):
            out.append("%s game pid %d" % (s.name, s.game))
    for pid, _, exe in processes():
        if exe == GAME_EXE and inside(image_path(pid) or "C:\\", (t4,)) and not any(s.game == pid for s in sides):
            out.append("game pid %d from this folder" % pid)
    return out


# ------------------------------------------------------------------ one phase
class Phase:
    def __init__(self, a, core, settings, phase, say):
        self.a, self.core, self.s, self.phase, self.say = a, core, settings, phase, say
        self.folder = os.path.join(a.out, "phase_" + phase)
        self.sides = []

    def command(self, role):
        cmd = self.core.online_command(self.s, role, "127.0.0.1" if role == "join" else "", self.a.port)
        own_python = os.path.join(self.a.t4, "python", "python.exe")
        if os.path.isfile(own_python) and norm(cmd[0]) != norm(own_python):
            # The launcher runs on the folder's own pythonw.exe, so its player_python() is <t4>\python\python.exe.
            cmd = [own_python] + cmd[1:]
        if self.phase in ("B", "C"):
            cmd.append("-UseInheritedProfile")
        return cmd

    def environment(self, role):
        env = self.core.game_env(self.s, self.core.find_runtime(self.s)[0])
        env.update(MUTE_ENV)
        for key in ("APPDATA", "LOCALAPPDATA", "OPENRECOMP_HOME"):
            p = os.path.join(self.folder, role, "profile", key)
            os.makedirs(p, exist_ok=True)
            env[key] = p
        if self.phase in ("B", "C"):
            env.update(PROFILE_ENV)
            env.update(SCRIPT_ENV)
            env["TEKKEN4_NET_END"] = str(self.a.end if self.phase == "B" else self.a.end_c)
        if self.a.intro_early == role:
            env["TEKKEN4_INTRO_EARLY"] = "1"
        return env

    def wait_for(self, what, test, seconds, need=None):
        """Polls `test` once a second; gives up early when a helper of `need` (default: both) has ended."""
        t0 = time.time()
        while time.time() - t0 < seconds:
            if test():
                self.say("  %s after %.0f s" % (what, time.time() - t0))
                return True
            if not all(s.helper_alive() for s in (need or self.sides)):
                self.say("  a helper ended while waiting for %s" % what)
                return test()
            time.sleep(1)
        self.say("  no %s within %d s" % (what, seconds))
        return False

    def run(self):
        a = self.a
        self.say("phase %s: %s (port %d)" % (self.phase, PHASE_NAMES[self.phase], a.port))
        if not port_free(a.port):
            return {"ok": False, "reasons": ["UDP port %d is in use before the phase" % a.port]}
        for role in ("host", "join"):
            self.sides.append(Side(role, self.command(role), self.environment(role), os.path.join(self.folder, role), a.t4))
        host, join = self.sides
        result = {}
        try:
            host.start()
            time.sleep(1.0)
            join.start()
            connected = self.wait_for("both connected", lambda: host.net()["connected"] and join.net()["connected"],
                                      a.connect_seconds)
            fight_frame = 0
            if connected and self.phase == "A":
                self.wait_for("VS select on both sides",
                              lambda: (host.rb()["autovs"] or ("", 0))[0] == "select"
                              and (join.rb()["autovs"] or ("", 0))[0] == "select", a.select_seconds)
                time.sleep(a.dwell)
            elif connected and self.phase == "B":
                self.wait_for("NETEND on both sides",
                              lambda: host.net()["netend"] is not None and join.net()["netend"] is not None,
                              a.fight_seconds)
            elif connected and self.phase == "C":
                if self.wait_for("host at frame %d (mid-fight)" % a.leave_frame,
                                 lambda: host.net()["local_frame"] >= a.leave_frame, a.fight_seconds):
                    fight_frame = host.net()["local_frame"]
            if self.phase == "C":
                if fight_frame:
                    join.close_window(a.close_seconds)
                    self.say("  joiner closed: %s" % join.close)
                    self.wait_for("host notices the peer has left", lambda: bool(host.net()["peer_lost"]), 30, need=[host])
                    time.sleep(3)                 # the helper's own line, when it has one
                host.close_window(a.close_seconds)
                if not fight_frame:
                    join.close_window(a.close_seconds)
            else:
                for side in (host, join):
                    side.close_window(a.close_seconds)
            self.say("  closed: host %s (%s s, %d WM_CLOSE, %s), join %s (%s s, %d WM_CLOSE, %s)"
                     % (host.close, host.close_seconds, host.close_posts, host.closed_at,
                        join.close, join.close_seconds, join.close_posts, join.closed_at))
        finally:
            for side in self.sides:
                side.stop()
        time.sleep(2)
        rest = leftovers(a.t4, self.sides)
        free = port_free(a.port)
        for side in self.sides:
            side.keep_logs()
        facts = {s.name: s.facts() for s in self.sides}
        closes = {s.name: s.close for s in self.sides}
        compare_rc, compare_out = None, ""
        if self.phase == "B":
            compare_rc, compare_out = run_net_compare(*(os.path.join(s.run_dir(), "rb_frames.log") for s in self.sides))
            with open(os.path.join(self.folder, "net_compare.txt"), "w", encoding="utf-8") as f:
                f.write(compare_out)
        if self.phase == "A":
            result = verdict_a(facts, closes)
        elif self.phase == "B":
            result = verdict_b(facts, closes, compare_rc)
        else:
            expect = "net_peer_lost:" in read_text(os.path.join(a.t4, "tools", "net_play.py"))
            result = verdict_c(facts, closes, fight_frame, expect, rest, free)
            result["leave_frame"] = fight_frame
            result["helper_has_peer_lost_line"] = expect
        if self.phase != "C" and rest:
            result["reasons"].append("still running after the phase: %s" % ", ".join(rest))
            result["ok"] = False
        if self.phase != "C" and not free:
            result["reasons"].append("the UDP port is still in use after the phase")
            result["ok"] = False
        result.update(leftovers=rest, port_free=free, closes=closes,
                      close_seconds={s.name: s.close_seconds for s in self.sides},
                      close_posts={s.name: s.close_posts for s in self.sides},
                      peer_lost={s.name: facts[s.name]["net"]["peer_lost"] for s in self.sides}, net_compare_rc=compare_rc,
                      sides={n: summary(f) for n, f in facts.items()},
                      run_dirs={s.name: s.run_dir() for s in self.sides},
                      commands={s.name: s.cmd for s in self.sides})
        self.say("  phase %s: %s%s" % (self.phase, "PASS" if result["ok"] else "FAIL",
                                       "" if result["ok"] else " -- " + "; ".join(result["reasons"])))
        return result


def summary(f):
    """What the report needs of one side's facts (the hash table itself is too long)."""
    rb = dict(f["rb"])
    rb["hash_count"] = len(rb.pop("hashes"))
    rb["summaries"] = rb["summaries"][-3:]
    return {"helper": f["helper"], "net": f["net"], "rb": rb}


def run_net_compare(host_log, join_log):
    if not (os.path.isfile(NET_COMPARE) and os.path.isfile(host_log) and os.path.isfile(join_log)):
        return None, "net_compare.py or a log is missing\n"
    r = subprocess.run([sys.executable, "-I", NET_COMPARE, host_log, join_log], capture_output=True, text=True,
                       timeout=300)
    return r.returncode, (r.stdout or "") + (r.stderr or "")


# ------------------------------------------------------------------ main
def parse_args(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--t4", required=True, help="built release folder (launcher\\t4core.py, deps\\ps2recomp\\out\\...)")
    ap.add_argument("--port", type=int, required=True)
    ap.add_argument("--out", required=True, help="new folder for the evidence")
    ap.add_argument("--phases", default="A,B,C")
    ap.add_argument("--intro-early", choices=("host", "join"), default=None)
    ap.add_argument("--iso", default=DEFAULT_ISO)
    ap.add_argument("--budget", type=int, default=0, help="seconds for all phases; a phase that cannot fit is skipped")
    ap.add_argument("--end", type=int, default=6300, help="TEKKEN4_NET_END of phase B")
    ap.add_argument("--end-c", type=int, default=12000, help="TEKKEN4_NET_END of phase C (never reached)")
    ap.add_argument("--leave-frame", type=int, default=3600, help="phase C: host frame at which the joiner leaves")
    ap.add_argument("--connect-seconds", type=int, default=300)
    ap.add_argument("--select-seconds", type=int, default=240)
    ap.add_argument("--fight-seconds", type=int, default=420)
    ap.add_argument("--close-seconds", type=int, default=60)
    ap.add_argument("--dwell", type=int, default=20, help="phase A: seconds at VS select before the windows close")
    ap.add_argument("--dry-run", action="store_true", help="build and write the commands, start nothing")
    a = ap.parse_args(argv)
    a.phases = [p.strip().upper() for p in a.phases.split(",") if p.strip()]
    return a


PHASE_COST = {"A": 420, "B": 480, "C": 480}       # rough seconds a phase may take, for --budget


def problems(a):
    out = []
    if any(p not in PHASE_NAMES for p in a.phases):
        out.append("--phases takes A, B, C")
    if not inside(a.t4, T4_ROOTS):
        out.append("refused: the T4 folder %s is outside %s" % (a.t4, ", ".join(T4_ROOTS)))
    if not inside(a.out, OUT_ROOTS):
        out.append("refused: the output folder %s is outside %s" % (a.out, ", ".join(OUT_ROOTS)))
    if os.path.exists(a.out):
        out.append("refused: the output folder %s exists (give a new name)" % a.out)
    if not os.path.isfile(os.path.join(a.t4, "launcher", "t4core.py")):
        out.append("no launcher\\t4core.py in %s" % a.t4)
    if not 1024 <= a.port <= 65535 or a.port in (7400, 7460, 47731):
        out.append("choose another UDP port (not 7400, 7460, 47731)")
    if not os.path.isfile(a.iso):
        out.append("disc image not found: %s" % a.iso)
    return out


def main(argv=None):
    a = parse_args(argv)
    a.t4, a.out = os.path.abspath(a.t4), os.path.abspath(a.out)
    print("direct_pair_check: T4 folder %s, port %d, phases %s" % (a.t4, a.port, ",".join(a.phases)), flush=True)
    print("writes to: %s (evidence, profiles, home)" % a.out, flush=True)
    print("writes to: %s (the helpers' run folders)" % os.path.join(a.t4, "logs", "net"), flush=True)
    print("reads: %s, %s" % (os.path.join(a.t4, "launcher", "t4core.py"), a.iso), flush=True)
    bad = problems(a)
    if bad:
        for line in bad:
            print(line, flush=True)
        return 2
    os.makedirs(a.out)
    log = open(os.path.join(a.out, "check.log"), "w", encoding="utf-8")

    def say(text):
        line = time.strftime("%H:%M:%S ") + text
        print(line, flush=True)
        log.write(line + "\n")
        log.flush()

    clean_process_env(os.path.join(a.out, "home"))
    core = load_core(a.t4)
    s = core.load_settings(os.path.join(a.out, "settings.json"))     # no file: the launcher's defaults
    s["iso"] = a.iso
    s["resolution"] = "native"
    report = {"t4": a.t4, "port": a.port, "phases": {}, "core": core.__file__, "tool_python": sys.executable,
              "started": time.strftime("%Y-%m-%d %H:%M:%S"), "intro_early": a.intro_early,
              "build_id": (core.read_json(os.path.join(a.t4, "deps", "ps2recomp", "out", "runtime", "ps2xRuntime",
                                                       "t4net_build.json")) or {}).get("id")}
    say("settings: launcher defaults, iso %s, resolution native, auto_vs %s" % (a.iso, s.get("auto_vs")))
    if a.dry_run:
        plan = {}
        for phase in a.phases:
            ph = Phase(a, core, s, phase, say)
            plan[phase] = {role: {"cmd": ph.command(role), "env": {k: v for k, v in sorted(ph.environment(role).items())
                                                                  if k.startswith(("TEKKEN4_", "PS2X_", "PS3_"))}}
                           for role in ("host", "join")}
        report["dry_run"] = plan
        with open(os.path.join(a.out, "dry_run.json"), "w", encoding="utf-8") as f:
            json.dump(report, f, indent=1, default=str)
        say("dry run: commands in %s; nothing started" % os.path.join(a.out, "dry_run.json"))
        log.close()
        return 0
    t0 = time.time()
    ok = True
    for phase in a.phases:
        if a.budget and time.time() - t0 + PHASE_COST[phase] > a.budget:
            say("phase %s skipped: %d s of the %d s budget left" % (phase, a.budget - (time.time() - t0), a.budget))
            report["phases"][phase] = {"ok": False, "skipped": True, "reasons": ["skipped: budget"]}
            ok = False
            continue
        try:
            res = Phase(a, core, s, phase, say).run()
        except Exception as ex:                  # report it, end our processes (Phase.run's finally), go on
            res = {"ok": False, "reasons": ["error: %r" % ex]}
            say("phase %s error: %r" % (phase, ex))
        report["phases"][phase] = res
        ok = ok and res.get("ok", False)
    report["seconds"] = round(time.time() - t0)
    report["verdict"] = "PASS" if ok else "FAIL"
    with open(os.path.join(a.out, "result.json"), "w", encoding="utf-8") as f:
        json.dump(report, f, indent=1, default=str)
    say("verdict: %s (%s) in %d s; result.json in %s" % (
        report["verdict"], ", ".join("%s %s" % (p, "pass" if r.get("ok") else ("skipped" if r.get("skipped") else "FAIL"))
                                     for p, r in report["phases"].items()), report["seconds"], a.out))
    log.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
