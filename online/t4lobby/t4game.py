"""Tekken 4: where the lobby ends and the T4 game begins (docs/LOBBY.md).

T5DR's handover.MatchTicket is kept as it is (the client library makes it); game_env() below turns it into the
T4 port's netplay environment, read by runtime/tekken4_rollback_overrides.cpp npConfigure() and runtime/tekken4_net.cpp
(docs/ROLLBACK_PHASE3.md):

    TEKKEN4_NET          host:<local port>      host = P1 (slot 0): binds the punched port ...
    TEKKEN4_NET_PEER     <ip:port>              ... and calls the peer at once (the opponent's punched endpoint, the
                                                lobby server's relay, or 127.0.0.1:<port> of the launcher's relay
                                                bridge); it follows the peer to the address its HELLO comes from
    TEKKEN4_NET          join:<ip:port>         join = P2 (slot 1): calls the peer (same three kinds) ...
    TEKKEN4_NET_PORT     <local port>           ... from exactly the punched port (relay bridge: the bridge's game port)
    TEKKEN4_NET_BUILD    16 hex digits          the build id the lobby paired on (= t4net_build.txt); another one in
                                                the peer's HELLO -> build_mismatch
    TEKKEN4_NET_KEY      hex secret             the match secret from the server (TCP only): SipHash-2-4 tag on every
                                                packet, so only the opponent's game takes part (and is followed after
                                                a NAT rebinding)
    TEKKEN4_NET_SEED     32-bit                 the host's session seed (mixed into the game's srand)
    TEKKEN4_NET_ROUNDS   1..5                   server-owned rounds to win (ranked: 3)
    TEKKEN4_NET_DELAY    auto | 0..4            rollback input delay: a ranked match's fixed value (match_start
                                                input_delay), else the player's setting; the host's value wins
    TEKKEN4_NET_TIMEOUT  seconds                the peer silent this long = lost
    TEKKEN4_NET_BIND     ip                     only when the lobby tools bind the game socket somewhere special
                                                (T5_NET_BIND=127.0.0.1 in tests)
    TEKKEN4_NET_MATCH    the lobby's match id   written into the game's result file (a file of another match
                                                is never reported)
    TEKKEN4_NET_RESULT   path                   the game writes its result there (read_game_result): winner, round
                                                score, fighters, stage, the compared state hash -- decided on frames
                                                both games had confirmed (the T4 port's docs/MATCH_RESULT_T4.md)
    TEKKEN4_NET_PATH / _RTT_MS                  informational (in the run dir's env file)
    TEKKEN4_HUD_NAMES    "<P1>|<P2>"            the players' lobby names for the game's name plates (hud_env; the T4
    TEKKEN4_HUD_RANKS    "<P1 tier>,<P2 tier>"  port's runtime/tekken4_hud_overrides.cpp): P1 = the host's side on both
                                                PCs; tiers of t4lobby/ranks.py (Tekken 5 DR's names), -1 = none (guest)
    TEKKEN4_HUD_PLATES   0                      no name plates (the player's setting)

Not passed (the T4 game has no use for them yet): T5_NET_DELAY (T5DR's lockstep delay), T5_FIGHT / T5_CTL_DIR
(direct fight, persistent game), T5_NET_UNLOCKS. Without a proven result in the file (older T4 builds, a match left
before its end) the result comes from the player, or "no result".

The T4 game logs to its run dir (the working directory): net.log (transport: "connected (host, P1), peer ...",
"cannot connect (<reason>): ...", "peer lost (<reason>): ...") and rb_frames.log ("NETSUMMARY ...", "NETDESYNC",
"NETEND f=<frame>"). GameWatch reads both.
"""
import json
import os
import re

from . import proto

GAME_EXE = "ps2EntryRunner.exe"
ELF_NAME = "SLUS_203.28"


def game_env(ticket, delay="auto", bind=None, result_file=None):
    """The TEKKEN4_* environment for one side of a lobby match (ticket: handover.MatchTicket). result_file: where
    the game writes its result (TEKKEN4_NET_RESULT; read it with read_game_result)."""
    peer = f"{ticket.peer[0]}:{int(ticket.peer[1])}"
    env = {}
    if ticket.role == "host":
        env["TEKKEN4_NET"] = f"host:{int(ticket.local_port)}"
        env["TEKKEN4_NET_PEER"] = peer
    else:
        env["TEKKEN4_NET"] = f"join:{peer}"
        env["TEKKEN4_NET_PORT"] = str(int(ticket.local_port))
    if ticket.build:
        env["TEKKEN4_NET_BUILD"] = ticket.build
    if ticket.key:
        env["TEKKEN4_NET_KEY"] = ticket.key
    env["TEKKEN4_NET_SEED"] = str(int(ticket.seed) & 0xFFFFFFFF)
    env["TEKKEN4_NET_TIMEOUT"] = str(int(ticket.timeout))
    rounds = ticket.rounds
    if isinstance(rounds, bool) or not isinstance(rounds, int) or not 1 <= rounds <= 5:
        raise ValueError("T4 rounds to win must be an integer from 1 to 5")
    env["TEKKEN4_NET_ROUNDS"] = str(rounds)
    d = ticket.input_delay if ticket.input_delay is not None else delay
    env["TEKKEN4_NET_DELAY"] = "auto" if d in (None, "", "auto") else str(max(0, min(4, int(d))))
    if bind is None:
        b = os.environ.get("T5_NET_BIND", "").strip()      # the lobby tools' own bind (tests): the game binds the same
        bind = b or None
    if bind:
        env["TEKKEN4_NET_BIND"] = bind
    env["TEKKEN4_NET_MATCH"] = ticket.match_id
    env["TEKKEN4_NET_PATH"] = ticket.path
    env["TEKKEN4_NET_RTT_MS"] = f"{ticket.rtt_ms:.1f}"
    if result_file:
        env["TEKKEN4_NET_RESULT"] = str(result_file)
    return env


def hud_env(slot, you, opponent, plates=True):
    """The game's name plates (docs/T4_RANKED.md): who is P1 and P2 with their lobby names and T4 rank tiers, the same
    on both PCs (slot: this PC's side, 0 = P1 = host; you / opponent: the lobby's player briefs, match_start "you" /
    "opponent"). A guest has no rank (-1). plates False: TEKKEN4_HUD_PLATES=0 (off)."""
    if not plates:
        return {"TEKKEN4_HUD_PLATES": "0"}

    def name(p):
        text = "".join(ch for ch in str((p or {}).get("name") or "") if ch.isprintable() and ch != "|")
        return text.strip()[:16] or "?"

    def tier(p):
        t = (p or {}).get("tier")
        if (p or {}).get("guest") or isinstance(t, bool) or not isinstance(t, int) or not 0 <= t < 64:
            return -1
        return t
    sides = [you, opponent] if slot == 0 else [opponent, you]
    return {"TEKKEN4_HUD_NAMES": "|".join(name(p) for p in sides),
            "TEKKEN4_HUD_RANKS": ",".join(str(tier(p)) for p in sides)}


# ------------------------------------------------------------------------------------------------ the game's result
RESULT_FILE = "t4_result.json"
RESULT_SCHEMA = "tekken4-online-session-v2"
T4_FIGHTER_IDS = range(0, 19)     # the game's fighter ids (data/fighters.json "id")


def read_game_result(path, match_id=None):
    """The T4 game's own result of the session's first match (TEKKEN4_NET_RESULT), or None while there is none.

    Only a proven result is returned: the game decided it on frames whose inputs both games had (no rollback can
    change them), and its round wins agree with the game's own match decision. A file naming another match is
    ignored. -> {"winner": 0 | 1 | None (draw), "score": [p1, p2], "chars": [id, id] | None, "stage": id | None,
    "desync": n, "hash": hex | None, "hash_agreed": True | False | None, "frames": n}"""
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("schema") != RESULT_SCHEMA or d.get("match_result_proven") is not True:
        return None
    if match_id is not None and d.get("match") != match_id:
        return None
    winner, draw = d.get("winner"), d.get("draw") is True
    if not ((winner in (0, 1) and not draw) or (winner is None and draw)) or isinstance(winner, bool):
        return None
    score = d.get("score")
    if not (isinstance(score, list) and len(score) == 2
            and all(isinstance(x, int) and not isinstance(x, bool) and 0 <= x <= 9 for x in score)):
        return None
    if (winner == 0 and score[0] <= score[1]) or (winner == 1 and score[1] <= score[0]) or \
            (winner is None and score[0] != score[1]):
        return None
    chars = d.get("chars")
    if not (isinstance(chars, list) and len(chars) == 2
            and all(isinstance(x, int) and not isinstance(x, bool) and x in T4_FIGHTER_IDS for x in chars)):
        chars = None
    stage = d.get("stage")
    if not (isinstance(stage, int) and not isinstance(stage, bool) and 0 <= stage < 64):
        stage = None
    desync = d.get("desync")
    desync = desync if isinstance(desync, int) and not isinstance(desync, bool) and desync >= 0 else 0
    agreed = d.get("hash_agreed")
    h = d.get("hash")
    h = h.lower() if isinstance(h, str) and h and all(c in "0123456789abcdefABCDEF" for c in h) else None
    frames = d.get("frames")
    frames = frames if isinstance(frames, int) and not isinstance(frames, bool) and frames >= 0 else None
    if agreed is False:
        desync = max(desync, 1)          # the two games' state hashes differ at the deciding frame
    return {"winner": winner, "score": list(score), "chars": chars, "stage": stage, "desync": desync,
            "hash": h, "hash_agreed": agreed if agreed in (True, False) else None, "frames": frames}


def game_result_report(res):
    """read_game_result's result -> the keyword arguments of client.report_result (source "game")."""
    kw = {"source": "game", "desync": res["desync"]}
    for k in ("hash", "frames", "chars", "stage"):
        if res.get(k) is not None:
            kw[k] = res[k]
    return kw


# ------------------------------------------------------------------------------------------------ the game's logs
RE_CONNECTED = re.compile(r"connected \((host|join), P([12])\)")
RE_FAIL = re.compile(r"cannot connect \((\w+)\)")
RE_LOST = re.compile(r"peer lost \((\w+)\)")
RE_SUMMARY = re.compile(r"^NETSUMMARY( final)? live (\d+) logical (\d+): fps window ([\d.]+) run ([\d.]+);.*?"
                        r"rtt (-?\d+) ms \(\d+\) delay (-?\d+); hashes compared (\d+) mismatches (\d+); "
                        r"packets out (\d+) in (\d+)")
RE_DESYNC = re.compile(r"^NETDESYNC")
RE_END = re.compile(r"^NETEND f=(\d+)")


def parse_summary(line):
    m = RE_SUMMARY.search(line)
    if not m:
        return None
    return {"final": bool(m.group(1)), "live": int(m.group(2)), "logical": int(m.group(3)),
            "fps_window": float(m.group(4)), "fps_run": float(m.group(5)), "rtt_ms": int(m.group(6)),
            "delay": int(m.group(7)), "hashes": int(m.group(8)), "mismatches": int(m.group(9)),
            "packets_out": int(m.group(10)), "packets_in": int(m.group(11))}


class _Tail:
    def __init__(self, path):
        self.path = path
        self.buf = b""
        self.pos = 0
        self.before = None
        # The save folder persists. Skip an old NETEND until the runner rewrites the log.
        try:
            with open(path, "rb") as f:
                previous = os.fstat(f.fileno())
                self.before = previous.st_mtime_ns, f.read(4096)
                self.pos = previous.st_size
        except OSError:
            pass

    def lines(self):
        try:
            with open(self.path, "rb") as f:
                stat = os.fstat(f.fileno())
                if self.before is not None:
                    stamp, prefix = self.before
                    if (stamp, self.pos) == (stat.st_mtime_ns, stat.st_size):
                        return []
                    if stat.st_size <= self.pos or f.read(len(prefix)) != prefix:
                        self.pos = 0
                    self.before = None
                if stat.st_size < self.pos:
                    self.pos, self.buf = 0, b""
                f.seek(self.pos)
                data = f.read(256 * 1024)
        except OSError:
            return []
        self.pos += len(data)
        data = self.buf + data
        parts = data.split(b"\n")
        self.buf = parts.pop()
        return [p.decode("utf-8", "replace").rstrip("\r") for p in parts]


class GameWatch:
    """What one T4 game's run dir says about its netplay session."""

    def __init__(self, run_dir):
        self.net = _Tail(os.path.join(run_dir, "net.log"))
        self.frames = _Tail(os.path.join(run_dir, "rb_frames.log"))
        self.connected = False
        self.fail = None          # cannot connect (reason)
        self.lost = None          # peer lost (reason)
        self.summary = None       # the latest NETSUMMARY (dict)
        self.summaries = 0
        self.desync_lines = 0
        self.ended = None         # NETEND frame

    def poll(self):
        for ln in self.net.lines():
            if RE_CONNECTED.search(ln):
                self.connected = True
            m = RE_FAIL.search(ln)
            if m and self.fail is None:
                self.fail = m.group(1)
            m = RE_LOST.search(ln)
            if m and self.lost is None:
                self.lost = m.group(1)
        for ln in self.frames.lines():
            if ln.startswith("NETSUMMARY"):
                s = parse_summary(ln)
                if s:
                    self.summary = s
                    self.summaries += 1
            elif RE_DESYNC.match(ln):
                self.desync_lines += 1
            else:
                m = RE_END.match(ln)
                if m:
                    self.ended = int(m.group(1))
        return self

    @property
    def reason(self):
        return self.fail or self.lost

