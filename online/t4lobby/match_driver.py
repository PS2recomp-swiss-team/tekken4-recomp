"""T4 uses a new process and punched socket for each game, including sets and rematches."""
import json
import os
from pathlib import Path
import re
import time

from . import t4game
from .i18n import t

RE_SILENT = re.compile(r"goodbye: the last packet from the opponent came (\d+) ms ago")
SILENT_MS = 1000        # packets come 60 times a second: after this long the opponent's game is gone
RE_STOOD = re.compile(r"goodbye: this game had stood still for (\d+) ms")
STOOD_MS = 20000        # its connection still answers but its game hangs: as long as the game's own timeout


class MatchDriver:
    mode = "process"
    last_fps = None
    ctl_failures = 0

    def __init__(self, tab, launch, save_dir):
        self.tab, self.client = tab, tab.client
        self.launch, self.folder = launch, Path(save_dir)
        self.game = self.ticket = self.session_ticket = None
        self.game_state = self.stop_at = self.pending = None
        self.history, self.notes = [], []
        self.closed = False

    def game_running(self):
        return self.game is not None and self.game.running()

    def stop_game(self):
        if self.game_running():
            self.game.stop()
        self.game = self.stop_at = None

    def close(self):
        self.closed = True
        self.ticket = self.pending = None
        self.stop_game()

    def note(self, kind, **kw):
        self.notes.append(dict(kind=kind, **kw))

    def on_event(self, ev):
        if self.closed:
            return
        kind = ev["t"]
        if kind == "match_start":
            self.stop_game()
            self.ticket = self.session_ticket = ev["ticket"]
            self.pending = None
            try:
                self._start(ev)
            except (OSError, RuntimeError, ValueError) as exc:
                self.note("status", text=t("Cannot start the game. {error}", error=str(exc)))
                self.tab.call(self.client.leave_match, self.ticket.match_id)
                self.ticket = None
        elif kind in ("match_cancel", "disconnected"):
            self.ticket = self.pending = None
            self.stop_game()
        elif kind == "match_result":
            self.ticket = self.pending = None
            self.game_state = "over"
            self.stop_game()
            if (ev.get("set") or {}).get("next"):
                self.tab.call(self.client.set_next, ev["match"], False)
        elif kind == "rematch" and ev.get("state") == "offered":
            opponent = self.session_ticket.opponent if self.session_ticket else None
            self.note("rematch_offer", opponent=(opponent or {}).get("name", "?"), match=ev["match"])

    def _start(self, ev):
        ticket = self.ticket
        self.folder.mkdir(parents=True, exist_ok=True)
        safe_id = re.sub("[^A-Za-z0-9_-]", "_", ticket.match_id)[:64]
        self.path = self.folder / ("t4_result-" + safe_id + ".json")
        for file in (self.path, Path(str(self.path) + ".tmp")):
            file.unlink(missing_ok=True)
        self.watch = t4game.GameWatch(self.folder)
        env = t4game.game_env(ticket, delay=self.tab.app.settings.get("input_delay", "auto"),
                              result_file=self.path)
        env.update(TEKKEN4_NET_AUTO_VS="1", TEKKEN4_NET_DELAY_MATCH="0", TEKKEN4_NET_STRICT_HELLO="0")
        env.update(t4game.hud_env(ticket.slot, ev.get("you") or self.client.me, ticket.opponent,
                                  self.tab.app.settings.get("t4_name_plates", True)))
        self.delay = None if env["TEKKEN4_NET_DELAY"] == "auto" else int(env["TEKKEN4_NET_DELAY"])
        self.game = self.launch(env)
        if self.game is None:
            raise RuntimeError(t("The game is not built."))
        self.t0 = time.monotonic()
        self.game_state = "loading"
        self.started = self.playing = self.fallback = self.sent = self.question = False
        self.lost_at = None

    def poll(self):
        now = time.monotonic()
        if self.stop_at is not None and now >= self.stop_at:
            self.stop_game()
            if self.session_ticket:
                self.tab._come_forward(("result", self.session_ticket.match_id))
        if self.ticket is not None and not self.sent and not self.question:
            self._poll_game(now)
        notes, self.notes = self.notes, []
        return notes

    def _poll_game(self, now):
        ticket = self.ticket
        mid = ticket.match_id
        running = self.game_running()       # before the logs: they hold all that an ended game wrote
        watch = self.watch.poll()
        ended = self._session_end()        # before the result: a closed report holds all that can still come
        result = t4game.read_game_result(self.path, mid)
        if (watch.connected or result) and not self.started:
            self.started = True
            self.tab.call(self.client.game_started, mid)
            self.game_state = "pick"
            self.note("game_state", state="pick", match=mid)
        if watch.summary:
            self.last_fps = watch.summary["fps_run"]
            if watch.summary["delay"] != self.delay:
                self.delay = watch.summary["delay"]
                self.note("delay", frames=self.delay)
        if watch.summaries and not self.playing:
            self.playing = True
            self.tab.call(self.client.game_playing, mid)
            self.game_state = "fight"
            self.note("game_state", state="fight", match=mid)
        if result:
            details = t4game.game_result_report(result)
            details["desync"] = max(details["desync"], (watch.summary or {}).get("mismatches", 0))
            self._report(result["winner"], result["score"], **details)
        elif watch.lost and running and not ended and now - self._lost_since(now) < 3:
            pass            # the game still plays the inputs it already has: they can decide the match
        elif watch.reason or watch.ended is not None or not running or (ended == "desync" and ticket.ranked):
            # (a ranked desync at once, with the game still running: the lobby plays that game of the set again)
            if watch.reason or ticket.ranked or not watch.connected:
                source, reason = "manual", watch.reason
                if watch.lost:
                    source = "disconnect"
                elif not watch.connected:
                    reason = reason or "no_peer"
                elif not reason and (not running or ended == "desync"):
                    source, reason = self._closed(ended)
                desync = (watch.summary or {}).get("mismatches")
                if reason == "desync":
                    desync = max(1, desync or 0)
                self._report(None, None, source=source, reason=reason, desync=desync)
            else:
                self.question = True
                self.stop_game()
                self.game_state = "over"
                self.note("ask_result", opponent=ticket.opponent.get("name", "?"), match=mid)
        elif not self.started and not self.fallback and ticket.path != "relay" and now - self.t0 >= 20:
            self.fallback = True
            self.tab.call(self.client.nat_fallback, mid)

    def _lost_since(self, now):
        self.lost_at = self.lost_at or now
        return self.lost_at

    def _session_end(self):
        """Why the game closed its session report ("peer_lost", "desync", "process_exit" ...), or "" while it is open."""
        try:
            with open(self.path, encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            return ""
        if not isinstance(data, dict) or data.get("reporting_finished") is not True:
            return ""
        return str(data.get("reason") or "ended")

    def _silent(self):
        """This game stood still when it was closed: the opponent's game was gone, or hung."""
        try:
            text = (self.folder / "net.log").read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        for line, limit in ((RE_SILENT, SILENT_MS), (RE_STOOD, STOOD_MS)):
            ms = line.findall(text)
            if ms and int(ms[-1]) >= limit:
                return True
        return False

    def _closed(self, end):
        """A connected ranked game ended without a result, with the opponent still there. T5DR's rule: the player
        who closes the game loses, a crash does not count (the server decides, also about games not begun)."""
        code = getattr(getattr(self.game, "proc", None), "returncode", None)
        if end == "desync":
            return "manual", "desync"
        if code != 0 and not getattr(self.game, "stopped_by_user", False):
            return "crash", "exit %s" % code
        if end not in ("", "process_exit"):
            return "manual", end                # its session was over already
        if self._silent():
            return "disconnect", "peer_silent"  # it stood still: the opponent's game was gone
        return "quit", "quit"

    def _report(self, winner, score, **kw):
        ticket = self.ticket
        if ticket is None or self.sent:
            return
        self.sent = True
        self.game_state = "over"
        self.stop_at = time.monotonic() + 5  # the peer may still need the last confirmed inputs
        details = dict(kw, winner=winner, score=score, match_id=ticket.match_id)
        self.history.append((ticket.match_id, details))
        self.note("status", text=t("Result sent; waiting for your opponent's report..."))
        client = self.client
        self.tab.call(lambda: client.report_result(**details))

    def answer(self, what):
        if self.ticket and self.question:
            mine = self.ticket.slot
            winner = {"won": mine, "lost": 1 - mine}.get(what)
            self._report(winner, None, source="quit" if what == "quit" else "manual")

    def rematch(self, mid, accept, swap=False):
        if self.session_ticket:
            mid = mid or self.session_ticket.match_id
            self.tab.call(self.client.rematch, mid, accept, False, swap)

