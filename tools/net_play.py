"""Start one host/join game with the player profile, build identity and UDP check."""
import datetime
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
sys.path.insert(0, str(Path(__file__).resolve().parent))
from player_common import ROOT, NO_WINDOW, PlayerParser, configure_output, digest, integer_range, option, read_json, resolve_us_tree, write_json
from net_preflight import new_identity, preflight, resolve_peer


def parser():
    ap = PlayerParser(description=__doc__)
    option(ap, "AsHost", action="store_true")
    ap.add_argument("-Host", "--host", dest="AsHost", action="store_true")
    for name, default in (("Join", ""), ("Delay", "auto"), ("Sim", ""), ("RunDir", ""),
                          ("Src", os.environ.get("TEKKEN4_SRC", "")),
                          ("BuildDir", os.environ.get("TEKKEN4_BUILD_DIR", ""))):
        option(ap, name, default=default)
    option(ap, "Iso", default=os.environ.get("TEKKEN4_ISO", ""))
    ap.add_argument("-IsoPath", "--iso-path", dest="Iso", default=__import__('argparse').SUPPRESS)
    option(ap, "Port", type=integer_range(1, 65535), default=7400)
    option(ap, "Pad", type=int, default=0)
    option(ap, "Sound", type=int, default=1)
    option(ap, "Rounds", type=integer_range(1, 5), default=None)
    option(ap, "PreflightTimeoutSeconds", type=integer_range(5, 600), default=90)
    for name in ("NoDiagnostics", "SkipPreflight", "UseInheritedProfile", "NoAutoVs"):
        option(ap, name, action="store_true")
    return ap


def player_environment(a, inherited):
    env = dict(inherited)
    if not a.UseInheritedProfile:
        off = "STRICT_HELLO DELAY_MATCH COST_PROFILE HASH_PROFILE SIM_SAFE_WAIT REFRESH_RC".split()
        env.update({"TEKKEN4_NET_" + name: "0" for name in off})
        env.update({"TEKKEN4_NET_" + name: "1" for name in "TIMESYNC EARLY LAZY LOCALPAD".split()})
        env.update(TEKKEN4_RB_AUDIO_TIMELINE="0", TEKKEN4_NET_MAXPRED="8", TEKKEN4_NET_AUTO_VS="1")
        if env.get("TEKKEN4_NET_COALESCE") != "0":
            env["TEKKEN4_NET_COALESCE"] = "1"
        clear = {"TEKKEN4_NET_" + name for name in "SIM SEED END SHOTS DESYNC_DUMP RBSTART EARLY_MS LOCKDELAY HASH_EVERY AUTO_VS_END RESULT ROUNDS".split()}
        clear.add("TEKKEN4_RAND_SEED")
        for name in list(env):
            if name in clear or (name.startswith("TEKKEN4_RB_") and name != "TEKKEN4_RB_AUDIO_TIMELINE"):
                env.pop(name, None)
    if a.NoAutoVs:
        env["TEKKEN4_NET_AUTO_VS"] = "0"
    if a.NoDiagnostics:
        env["TEKKEN4_NET_DIAG"] = "0"
    elif (not a.UseInheritedProfile and env.get("TEKKEN4_NET_DIAG") != "0") or not env.get("TEKKEN4_NET_DIAG"):
        env["TEKKEN4_NET_DIAG"] = "1"
    env.update(TEKKEN4_NET=f"host:{a.Port}" if a.AsHost else f"join:{a.Join}:{a.Port}",
               TEKKEN4_NET_DELAY=a.Delay, TEKKEN4_NET_PAD=str(a.Pad), TEKKEN4_SOUND=str(a.Sound))
    if a.Rounds is not None:
        env["TEKKEN4_NET_ROUNDS"] = str(a.Rounds)
    if a.Sim:
        env["TEKKEN4_NET_SIM"] = a.Sim
    if not env.get("PS2X_GS_BACKEND"):
        env["PS2X_GS_BACKEND"] = "gl"
    return env


# --- live lines from the game's net.log -------------------------------------------------------------------------
# The game writes net.log in the run folder and flushes it per line (runtime/tekken4_net.cpp note()); rb_frames.log is
# buffered and complete only after the game exits. A daemon thread follows net.log while the game runs and prints one
# line per kind, once each: net_connected:, net_no_session:, net_peer_lost:, net_desync:. The launcher reads them.
NO_SESSION_TEXTS = {
    "no_peer": "The other game did not answer in {seconds} seconds. Check the address, the port, that "
               "'Start at VS character select' is the same on both PCs, and that Windows Firewall allows the game "
               "(ps2EntryRunner.exe) on the host: its question can be hidden behind the game window.",
    "build_mismatch": "The other game is a different build. Both players need the same Tekken 4 version: "
                      "update both, then build the game again.",
    "auto_vs_mismatch": "The two games are set up differently. The box 'Start at VS character select' must be the "
                        "same on both PCs, and both players need the same Tekken 4 version.",
}
PEER_LOST_TEXTS = {
    "peer_quit": "The other player closed the game.",
    "peer_timeout": "Nothing came from the other game for {seconds} seconds: it was closed, it stopped, or the "
                    "connection dropped.",
    "peer_restarted": "The other player's game was restarted. Close this game and start again on both PCs.",
}
OFFLINE_TAIL = " This game now runs offline: close it and start again on both PCs."


def _game_text(line):
    """A net.log line without its '[   12.345] ' time stamp."""
    return re.sub(r"^\[\s*[0-9.]+\]\s*", "", line.strip())


def net_log_event(line):
    """(kind, helper line) for the four net.log lines the player must see, else None."""
    text = _game_text(line)
    m = re.match(r"connected \(([^)]*)\)(?:, peer ([^,\s]+))?", text)
    if m:
        where = f", the other game at {m.group(2)}" if m.group(2) else ""
        return "connected", f"net_connected: Connected to the other game ({m.group(1)}{where})."
    m = re.match(r"cannot connect \(([A-Za-z0-9_]+)\)", text)
    if m:
        reason = m.group(1)
        seconds = re.search(r"within (\d+) s", text)
        plain = NO_SESSION_TEXTS.get(reason, "The game could not connect to the other game.")
        return "no_session", f"net_no_session: {reason}: " + plain.format(seconds=seconds.group(1) if seconds else 120) + OFFLINE_TAIL
    m = re.match(r"peer lost \(([A-Za-z0-9_]+)\)", text)
    if m:
        reason = m.group(1)
        seconds = re.search(r"for (\d+) s", text)
        plain = PEER_LOST_TEXTS.get(reason, "The connection to the other game was lost.")
        return "peer_lost", f"net_peer_lost: {reason}: " + plain.format(seconds=seconds.group(1) if seconds else 20)
    m = re.match(r"DESYNC at frame (\d+)", text)
    if m:
        return "desync", desync_line(m.group(1))
    return None


def desync_line(frame=None):
    where = f" (first at frame {frame})" if frame else ""
    return f"net_desync: The two games went out of sync{where}. Close both games and send us the logs of both PCs."


class FightLogTail:
    """Incremental fight-only forwarding, driven by the existing net follower thread."""

    def __init__(self, run_dir, emit, skip_existing=False):
        self.emit = emit
        self.streams = {}
        for name in ("stdout.txt", "stderr.txt"):
            path = Path(run_dir) / name
            stale = None
            if skip_existing:
                try:
                    info = path.stat()
                    stale = (info.st_size, info.st_mtime_ns)
                except OSError:
                    pass
            self.streams[path] = {"offset": 0, "pending": b"", "stale": stale}

    def feed(self, raw):
        if len(raw) <= 16384 and b"[fight-perf] " in raw:
            line = raw.decode("utf-8", errors="replace")
            self.emit(line[line.index("[fight-perf] "):].rstrip())

    def poll(self, final=False):
        for path, state in self.streams.items():
            try:
                info = path.stat()
                if state["stale"] is not None:
                    if (info.st_size, info.st_mtime_ns) == state["stale"]:
                        continue
                    state.update(stale=None, offset=0, pending=b"")
                if info.st_size < state["offset"]:
                    state.update(offset=0, pending=b"")
                if info.st_size == state["offset"]:
                    if final and state["pending"]:
                        self.feed(state["pending"])
                        state["pending"] = b""
                    continue
                with path.open("rb") as stream:
                    stream.seek(state["offset"])
                    data = stream.read(info.st_size - state["offset"])
            except OSError:
                continue
            state["offset"] += len(data)
            parts = (state["pending"] + data).split(b"\n")
            state["pending"] = parts.pop()
            for raw in parts:
                self.feed(raw)
            if final and state["pending"]:
                self.feed(state["pending"])
                state["pending"] = b""


class NetLogFollower:
    """Follows <run dir>/net.log in a daemon thread. A missing or late file never blocks; finish() stops it."""

    def __init__(self, path, emit=None, interval=0.25):
        self.path, self.interval = Path(path), interval
        self.emit = emit or (lambda text: print(text, flush=True))
        self.fights = FightLogTail(self.path.parent, self.emit, skip_existing=True)
        self.printed = set()
        self.offset, self.pending = 0, b""
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.thread = None
        try:                                      # a net.log left from an earlier start in this folder
            info = self.path.stat()
            self.stale = (info.st_size, info.st_mtime_ns)
        except OSError:
            self.stale = None

    def start(self):
        self.thread = threading.Thread(target=self._run, name="net.log follower", daemon=True)
        self.thread.start()
        return self

    def _run(self):
        while not self.done.wait(self.interval):
            self.poll()

    def poll(self):
        with self.lock:
            # Also run without net.log or a new session event. Already-written
            # fight intervals then survive Stop killing the helper process.
            self.fights.poll()
            try:
                info = self.path.stat()
            except OSError:
                return
            if self.stale is not None:
                if (info.st_size, info.st_mtime_ns) == self.stale:
                    return
                self.stale, self.offset, self.pending = None, 0, b""
            if info.st_size < self.offset:        # the game opened it again ("w")
                self.offset, self.pending = 0, b""
            if info.st_size == self.offset:
                return
            try:
                with self.path.open("rb") as stream:
                    stream.seek(self.offset)
                    data = stream.read(info.st_size - self.offset)
            except OSError:
                return
            self.offset += len(data)
            parts = (self.pending + data).split(b"\n")
            self.pending = parts.pop()
            for raw in parts:
                self.feed(raw.decode("utf-8", errors="replace"))

    def feed(self, line):
        event = net_log_event(line)
        if event and event[0] not in self.printed:
            self.printed.add(event[0])
            self.emit(event[1])

    def finish(self, timeout=2.0):
        """At game exit: stop the thread, then read what the game wrote last."""
        self.done.set()
        if self.thread is not None:
            self.thread.join(timeout)
        self.poll()
        with self.lock:
            self.fights.poll(final=True)
            if self.pending and self.stale is None:
                self.feed(self.pending.decode("utf-8", errors="replace"))
            self.pending = b""


def _lines(path):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def sync_verdict(run_dir):
    """One line after the game. "in sync" only from a summary that compared hashes and found no mismatch."""
    net_lines = [_game_text(line) for line in _lines(Path(run_dir) / "net.log")]
    rb_lines = _lines(Path(run_dir) / "rb_frames.log")
    bad = [line for line in net_lines if line.startswith("DESYNC at frame")]
    bad += [line for line in rb_lines if line.startswith(("NETDESYNC", "DESYNC"))]
    if bad:
        return False, "net_sync: not in sync. The two games went out of sync in this match. Close both games and send us the logs of both PCs."
    summaries = [m for m in (re.search(r"hashes compared (\d+) mismatches (\d+)", line)
                             for line in rb_lines if line.startswith("NETSUMMARY")) if m]
    if summaries:
        compared, mismatches = int(summaries[-1].group(1)), int(summaries[-1].group(2))
        if mismatches:
            return False, f"net_sync: not in sync ({mismatches} of {compared} checks differ). Close both games and send us the logs of both PCs."
        if compared:
            return True, f"net_sync: in sync ({compared} checks)."
    return None, "net_sync: no sync summary for this match (the game wrote none; nothing was checked)."


def select_build(root, src, build_dir):
    if not src:
        candidates = [(root.parent / "tekken4-fork-net", "net"), (root / "deps/ps2recomp", "runtime")]
        try:
            candidates.append((resolve_us_tree(root), "runtime"))
        except ValueError as ex:
            print("WARNING: " + str(ex), flush=True)
        for candidate, default in candidates:
            selected = build_dir or default
            if (candidate / "out" / selected / "ps2xRuntime/ps2EntryRunner.exe").is_file():
                src, build_dir = candidate, selected
                break
        if not src:
            vendored = root / "deps/ps2recomp"
            src = vendored if (vendored / ".t4-vendored.json").is_file() else resolve_us_tree(root)
    src = Path(src).resolve()
    if not build_dir:
        build_dir = "net" if (src / "out/net/ps2xRuntime/ps2EntryRunner.exe").is_file() else "runtime"
    return src, build_dir


def run(a, root=ROOT):
    root = Path(root)
    if a.AsHost and a.Join:
        raise ValueError("Give either -Host or -Join <host>, not both.")
    if not a.AsHost and not a.Join:
        raise ValueError("Give -Host or -Join <host>.")
    side = "host" if a.AsHost else "join"
    if a.Sim and not a.UseInheritedProfile:
        raise ValueError("-Sim is a test switch outside the online player profile. It works only together with -UseInheritedProfile.")
    src, build_dir = select_build(root, a.Src, a.BuildDir)
    exe_dir = src / "out" / build_dir / "ps2xRuntime"
    exe, elf = exe_dir / "ps2EntryRunner.exe", root / "game/disc/SLUS_203.28"
    if not exe.is_file():
        raise ValueError(f"The game is not built yet ({exe} is missing). Build it first with BUILD GAME and your own USA disc image (SLUS-20328).")
    if not elf.is_file():
        raise ValueError("The game files are missing (game\\disc\\SLUS_203.28). Build the game first with BUILD GAME and your own USA disc image (SLUS-20328).")
    run_dir = Path(a.RunDir or root / "logs/net" / (f"play_{side}_" + datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3])).resolve()
    run_dir.mkdir(parents=True, exist_ok=True)
    iso = a.Iso
    if not iso:
        isos = sorted(root.glob("*.iso"))
        if len(isos) > 1:
            raise ValueError("More than one disc image in the Tekken 4 folder. Choose yours in the launcher (or with -Iso <path>).")
        if isos:
            iso = str(isos[0])
    if not iso:
        iso = (read_json(root / "logs/build_game_state.json", {}) or {}).get("verify", {}).get("iso", "")
    if a.Join:
        a.Join = resolve_peer(a.Join)
    env = player_environment(a, os.environ)
    if iso:
        iso = str(Path(iso).resolve())
        env["TEKKEN4_ISO"] = iso
    if a.UseInheritedProfile:
        print("WARNING: -UseInheritedProfile: the settings of this shell are used, not the online player profile. For test runs only.", flush=True)
    local = None
    try:
        if not iso:
            raise ValueError("Disc image missing. Choose your own USA disc image (SLUS-20328) in the launcher, build the game, then try again.")
        local = new_identity(exe_dir / "t4net_build.json", iso, env)
        if digest(elf) != local["elf_sha1"]:
            raise ValueError("The game files do not match this build. Build the game again (BUILD GAME) from your own USA disc image (SLUS-20328).")
        write_json(run_dir / "build_identity.json", local)
        env["TEKKEN4_NET_BUILD"] = local["build_id"]
        print(f"Build id: {local['build_id']}\nC++ compiler version: {local['compiler']}\nISO SHA-256: {local['iso_sha256']}", flush=True)
    except (OSError, ValueError) as ex:
        if not a.SkipPreflight:
            print(f"Build identity check failed: {ex}\nBuild the game again (BUILD GAME), then try again on both PCs.", flush=True)
            raise
        print(f"WARNING: Identity could not be checked: {ex}", flush=True)
        stamp = exe_dir / "t4net_build.txt"
        env["TEKKEN4_NET_BUILD"] = stamp.read_text(encoding="utf-8-sig").split()[0] if stamp.is_file() and stamp.read_text(encoding="utf-8-sig").strip() else ""
    info = dict(started_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(), side=side, port=a.Port,
                pad=a.Pad, delay=a.Delay, sound=a.Sound, diagnostics=env["TEKKEN4_NET_DIAG"] == "1", exit_code=None,
                profile="inherited-experiment" if a.UseInheritedProfile else "sunday-beta",
                coalesce=env.get("TEKKEN4_NET_COALESCE"), auto_vs=env.get("TEKKEN4_NET_AUTO_VS"))
    write_json(run_dir / "run_info.json", info)
    print(f"{side}: build {env['TEKKEN4_NET_BUILD']}, diagnostics={env['TEKKEN4_NET_DIAG']}, logs: {run_dir}", flush=True)
    if a.SkipPreflight:
        print("WARNING: -SkipPreflight: the two games were NOT compared and the connection was NOT checked.", flush=True)
    else:
        print("Both players must start now (one Host, one Join). Checking that both games are the same and can reach each other.", flush=True)
        print("Windows Firewall may ask twice (Python for this check, then the game): allow both.", flush=True)
        preflight(a.AsHost, a.Join, a.Port, local, a.PreflightTimeoutSeconds, run_dir / "preflight.json", env)
    for name in ("TEKKEN4_NET_END", "TEKKEN4_NET_SHOTS", "TEKKEN4_NET_DESYNC_DUMP", "TEKKEN4_NET_SIM"):
        if env.get(name):
            print(f"WARNING: Test setting {name}={env[name]} is set. For a normal match start without it.", flush=True)
    print("Starting the game. Close its window when you are done.", flush=True)
    follower = NetLogFollower(run_dir / "net.log").start()
    try:
        with (run_dir / "stdout.txt").open("wb") as stdout, (run_dir / "stderr.txt").open("wb") as stderr:
            process = subprocess.Popen([str(exe), str(elf)], cwd=run_dir, env=env, stdout=stdout, stderr=stderr, creationflags=NO_WINDOW)
            code = process.wait()
    finally:
        follower.finish()
    info["exit_code"] = code
    write_json(run_dir / "run_info.json", info)
    in_sync, verdict = sync_verdict(run_dir)
    if in_sync is False and "desync" not in follower.printed:
        print(desync_line(), flush=True)
    print(verdict, flush=True)
    print(f"Game exit code: {code}. Logs: {run_dir}", flush=True)
    return code


def forward_fight_performance(run_dir, emit=print):
    """Read a closed run once; live runs reuse NetLogFollower's per-file offsets."""
    FightLogTail(run_dir, lambda line: emit(line, flush=True)).poll(final=True)


def main(argv=None):
    configure_output()
    a = parser().parse_args(argv)
    try:
        return run(a)
    except (OSError, ValueError) as ex:
        print(str(ex), file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
