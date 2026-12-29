"""Tekken 4's local adapter for the generated Tk lobby client."""
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import time

import t4core as core
from t4lobby import BuildInfo, nat, padmap, servers, tk_tab
from t4lobby.i18n import t
from t4lobby.match_driver import MatchDriver

online_dir = tk_tab.online_dir
GAME_FILES = ("SLUS_203.28", "TEKKEN/DATA.BIN", "IRX/IOPRP243.IMG")


def lobby_code(code_id, compiler, files_sha):
    fields = (str(code_id).lower(), str(compiler), str(files_sha).lower())
    return hashlib.sha1(b"t4-lobby-code-v1:" + b":".join(field.encode() for field in fields)).hexdigest()


def _object(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def game_files_sha256(root):
    game = Path(root) / "game"
    recorded = _object(game / "t4-game-files.json").get("files")
    h = hashlib.sha256(b"t4-game-files-v1\n")
    for name in GAME_FILES:
        path = game / "disc" / name
        info = path.stat()
        entry = recorded.get(name) if isinstance(recorded, dict) else None
        if (isinstance(entry, dict) and entry.get("size") == info.st_size and entry.get("mtime_ns") == info.st_mtime_ns
                and isinstance(entry.get("sha256"), str) and re.fullmatch("[0-9a-f]{64}", entry["sha256"])):
            digest = entry["sha256"]
        else:
            file_hash = hashlib.sha256()
            with path.open("rb") as stream:
                for chunk in iter(lambda: stream.read(1 << 20), b""):
                    file_hash.update(chunk)
            digest = file_hash.hexdigest()
        h.update(name.encode() + b"\0" + digest.encode() + b"\n")
    return h.hexdigest()


def stamp_compiler(path):
    lines = _object(path).get("toolchain")
    if not isinstance(lines, list) or not all(isinstance(line, str) for line in lines):
        raise ValueError("toolchain")
    compiler, = [line[7:] for line in lines if line.startswith("CXX_ID=")]
    version, = [line[12:] for line in lines if line.startswith("CXX_VERSION=")]
    label = compiler + " " + version
    if not re.fullmatch("[A-Za-z0-9_.+ -]{1,100}", label):
        raise ValueError("compiler")
    return label


def build_info(settings):
    exe, _ = core.find_runtime(settings)
    if not exe:
        raise ValueError("runtime")
    root, out = Path(core.ROOT), Path(exe).parent
    version = _object(root / "release.json").get("version") or "dev"
    info = BuildInfo.from_stamp(out / "t4net_build.txt", version, core.GAME_ELF)
    compiler = stamp_compiler(out / "t4net_build.json")
    return BuildInfo(info.elf_sha1, lobby_code(info.code_id, compiler, game_files_sha256(root)), version, info.net)


def shared_login(selected, entries):
    """Offer only to named, operator-approved TLS destinations. Never trust a typed address."""
    if core.RECOMPLAUNCHER:
        # APPDATA is private here. Never borrow a token from a redirected profile.
        return None
    shipped = _object(servers.shipped_path()).get("servers") or []
    approved = next((row for row in shipped if isinstance(row, dict) and row.get("name") == selected
                     and row.get("shared_login")), None)
    if not approved:
        return None
    try:
        destination = servers.ServerEntry.from_json(approved)
        if destination.tls not in ("pin", "ca") or servers.resolve(selected, entries) != destination:
            return None
    except (ValueError, TypeError):
        return None
    host = approved["shared_login"] if isinstance(approved["shared_login"], str) else destination.host
    folder = Path(os.environ.get("T5_ONLINE_DIR") or Path(os.environ.get("APPDATA") or "~") / "T5DROnline")
    sessions = _object(folder / "online.json").get("sessions")
    if not isinstance(sessions, dict):
        return None
    listed, _ = servers.load_file(str(folder / "servers.json"))
    peers = {e.name.lower(): e for e in listed}
    best, timestamp = None, -1
    for name, row in sessions.items():
        if not isinstance(row, dict) or not isinstance(row.get("token"), str) or not row["token"]:
            continue
        key = name.strip().lower()
        if key == "t5dr online" and key not in peers:
            # T5DR's built-in pinned entry shares the official T4 host.
            peer = destination.host
        else:
            try:
                entry = peers.get(key) or servers.parse_address(key)
            except (ValueError, TypeError):
                continue
            if entry.tls not in ("pin", "ca"):
                continue
            peer = entry.host
        when = row.get("saved")
        when = when if isinstance(when, (int, float)) else 0
        if peer.lower() == host.lower() and when > timestamp:
            best, timestamp = row, when
    return best


class LobbyGame(core.GameRun):
    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def stop(self):
        # This is the runner itself, without a helper process. Wait for its
        # files and socket to close before starting another game in the set.
        self.stopped_by_user = True
        if self.running():
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass

    @staticmethod
    def fresh_cards():
        """Online matches use the memory cards save/mc0 and mc1 (offline play keeps its own beside the game program).
        Both PCs must start with empty ones; a card that holds something is moved aside, never deleted."""
        for name in ("mc0", "mc1"):
            card = os.path.join(core.SAVE_DIR, name)
            if os.path.isdir(card) and os.listdir(card):
                stem = aside = card + time.strftime("-%Y%m%d-%H%M%S")
                number = 2
                while os.path.exists(aside):
                    aside, number = "%s-%d" % (stem, number), number + 1
                os.replace(card, aside)

    def start_match(self, match):
        if not self.exe:                    # it was there at the login: a virus scanner can take it away
            raise RuntimeError(t("The game is not built."))
        env = core.game_env(self.s, self.exe)
        if not core.IS_RELEASE:
            # Same optional netplay switches as the OpenRecomp-FGC T4 source build.
            env.update(TEKKEN4_NET_COALESCE="1", TEKKEN4_NET_DIAG="1",
                       TEKKEN4_RB_AUDIO_TIMELINE="0", TEKKEN4_NET_REFRESH_RC="0",
                       TEKKEN4_NET_TIMESYNC="1", TEKKEN4_NET_MAXPRED="8", TEKKEN4_NET_EARLY="1",
                       TEKKEN4_NET_LAZY="1", TEKKEN4_NET_LOCALPAD="1")
        # The sound driver's answers are part of the game state both PCs compare: it always runs online.
        # With Sound off only this PC's speakers stay silent.
        env["TEKKEN4_SOUND"] = "1"
        if not self.s.get("sound"):
            env["TEKKEN4_AUDIO_MUTE"] = "1"
        env.update(match)
        self.fresh_cards()
        os.makedirs(core.LAUNCHER_LOG_DIR, exist_ok=True)
        self.started = time.time()
        flags = core.NO_WINDOW
        if self.s.get("background") and os.name == "nt":
            flags |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
        with core.open_run_log() as log:
            self.proc = subprocess.Popen([self.exe, core.GAME_ELF], cwd=core.SAVE_DIR, env=env,
                                         stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
        return self


class LobbyControls(padmap.Controls):
    """Translate player one's T4 bindings back into padnav's physical sources."""

    def __init__(self, path):
        from t4_controls_ini import Controls
        super().__init__()
        try:
            self.t4 = Controls.load(path)
        except (OSError, UnicodeError, ValueError):
            self.t4 = Controls()

    def face_sources(self, kind, port=-1, vid=0, pid=0):
        sony = padmap.is_ps_pad(kind, vid, pid)
        if not sony and kind != padmap.XINPUT:
            return super().face_sources(kind, port, vid, pid)
        from t4_pads import HID
        faces = {}
        for name, slot in (("cross", "3"), ("circle", "4"), ("triangle", "2")):
            buttons = self.t4.plain_sources(0, "pad", slot)
            faces[name] = [b for b, source in HID.items() if source in buttons] if sony else list(buttons)
        return faces


class OnlineTab(tk_tab.OnlineTab):
    @staticmethod
    def pad_controls():
        return padmap.ControlsFile(lambda: os.path.join(core.SAVE_DIR, "controls.ini"), loader=LobbyControls)

    def outside_busy(self):
        game = getattr(self.app, "game", None)
        return bool(getattr(self.app, "build_busy", False) or
                    (game is not None and game is not getattr(self, "_lobby_game", None)))

    def _session_endpoint(self):
        try:
            entry = servers.resolve(self.server_var.get(), getattr(self, "server_list", []))
        except ValueError:
            return None
        pin = entry.fingerprint if entry.tls == "pin" else servers.clean_fingerprint(self.fp_var.get())
        return [entry.host.lower(), entry.port, entry.tls == "ca" or bool(pin), pin]

    def _saved_session(self):
        saved = super()._saved_session()
        endpoint = self._session_endpoint()
        if saved and endpoint and saved.get("endpoint") == endpoint:
            return saved
        return None

    def _remember_session(self, name, token, server_key=None):
        # Bind the token to the endpoint that actually authenticated the player.
        # A server list edit or a case-only name collision must never redirect it.
        if not token:
            return super()._remember_session(name, token, server_key)
        client = getattr(self, "client", None)
        endpoint = ([client.host.lower(), client.port, bool(client.tls), client.tls_fingerprint or ""]
                    if client else self._session_endpoint())
        if endpoint:
            key = server_key or self._server_key()
            self.cfg.setdefault("sessions", {})[key] = dict(name=name, token=token, saved=time.time(),
                                                             endpoint=endpoint)
            self._save_cfg()

    def do_logout(self, *, prompt=True):
        super().do_logout(prompt=prompt)
        if not prompt:
            self._auto_tried = False  # restore a saved login when returning from offline play

    def on_show(self):
        self._set_actions()
        if not self.outside_busy():
            super().on_show()

    def do_login(self, mode, session=None):
        if not self.outside_busy():
            super().do_login(mode, session)

    def _game_exe(self):
        return core.find_runtime(self.app.settings)[0] or ""

    def game_ready(self):
        return not core.play_problems(self.app.settings)

    def _build_info(self):
        if not self.game_ready():
            return None, t("The game is not built.")
        try:
            return build_info(self.app.settings), None
        except (OSError, ValueError):
            return None, t("The game is not built.")

    def supports_watch(self):
        # A watch needs a compatible game, never assume a T5 replay reader on a T4 peer.
        return callable(getattr(self.app, "start_watch_game", None))

    def refresh_shared_login(self, *_):
        if shared_login(self.server_var.get().strip(), self.server_list):
            self.shared_button.grid()
        else:
            self.shared_button.grid_remove()

    def use_shared_login(self):
        saved = shared_login(self.server_var.get().strip(), self.server_list)
        if saved:
            self.name_var.set(str(saved.get("name") or ""))
            self.do_login("session", session=saved["token"])

    def check_connection(self):
        server = self.server_var.get().strip()
        client = self._new_client(server, BuildInfo("0" * 40, "0" * 40))
        self.status(t("Connecting to {server}...", server=server))

        def check():
            try:
                welcome = client.connect()
                return asyncio.run(nat.server_rtt((client.server_ip, int(welcome["udp_port"]))))
            finally:
                client.close()

        def done(ms):
            if ms is None:
                self.status(t("The server answered, but UDP is blocked."), error=True)
            else:
                self.status(t("Connection OK. Ping {ms} ms.", ms=round(ms)))

        self.call(check, then=done)

    def busy(self):
        me = self.client.me if self.client else None
        return bool(self._login_busy or self._queue_pending or self.match or self.set_bar or self.spec.active or
                    (me and me.get("status") in ("queue", "match", "playing", "room")) or
                    (self.driver and (self.driver.ticket or self.driver.game_running())))

    def _make_driver(self):
        if self.driver:
            self.driver.close()
        self.driver = MatchDriver(self, self._launch, core.SAVE_DIR)
        self._features()

    def _launch(self, env):
        active = getattr(self.app, "game", None)
        if getattr(self.app, "build_busy", False) or (
                active and getattr(active, "proc", None) is not None and active.proc.poll() is None):
            raise RuntimeError(t("Close the running game first (Stop game on the Play tab)."))
        hook = getattr(self.app, "start_lobby_game", None)
        game = hook(env) if hook else LobbyGame(self.app.settings).start_match(env)
        if game:
            self._lobby_game = self.app.game = game
            refresh = getattr(self.app, "refresh_play", None)
            if refresh:
                refresh()
            self._refresh_game(game)
        return game

    def _refresh_game(self, game):
        if self._closed or self.app.game is not game:
            return
        if game.running():
            self.parent.after(300, self._refresh_game, game)
        else:
            self._lobby_game = self.app.game = None
            refresh = getattr(self.app, "refresh_play", None)
            if refresh:
                refresh()

    @staticmethod
    def _shown(widget, on):
        if not hasattr(widget, "_t4_layout"):
            method = widget.winfo_manager()
            if method not in ("pack", "grid"):
                return
            widget._t4_layout = method, getattr(widget, method + "_info")()
        method, layout = widget._t4_layout
        if on and not widget.winfo_manager():
            getattr(widget, method)(**layout)
        elif not on and widget.winfo_manager():
            getattr(widget, method + "_forget")()

    def _features(self):
        c = self.client
        welcome = c.welcome or {}
        features, caps = set(welcome.get("features") or ()), set(welcome.get("caps") or ())
        ranked = bool(welcome.get("ranked_queue"))
        # Quick, rooms, challenge and public chat are baseline operations in protocol 1.
        for page, enabled in ((self.friends_page, c.has_friends()),
                              (self.tours_page, "tournaments" in features and "tournaments" in caps),
                              (self.stats_page, "stats" in features), (self.prof_page, "profile" in features),
                              (self.board_page, "ranks" in features)):
            if enabled:
                self.nb.add(page)
            else:
                self.nb.hide(page)
        for widget in self.private_chat.buttons:
            self._shown(widget, self.private_chat.available())
        for widget, enabled in ((self.actions["ranked"], ranked), (self.view.ranked_sub, ranked),
                                (self.view.profile_button, "profile" in features),
                                (self.view.search_options_button, "mm_filters" in features),
                                (self.view.search_opts_label, "mm_filters" in features),
                                (self.strict_check, ranked and "strict" in features),
                                (self.b_passwd, "passwd" in features), (self.b_codes, "recovery" in features),
                                (self.b_blocked, "blocks" in features), (self.b_myprofile, "profile" in features),
                                (self.actions["watch_room"], self.spec.ok()),
                                (self.friend_actions["watch"], self.spec.ok()),
                                (self.tours.page["watch"], self.spec.ok())):
            self._shown(widget, enabled)
        self.actions["quick"].grid_configure(column=1 if ranked else 0, columnspan=1 if ranked else 2)

    def _set_actions(self):
        super()._set_actions()
        blocked = self.outside_busy() or self._login_busy or self.client is not None
        for button in (self.b_direct, self.b_guest, self.b_login, self.b_register, self.shared_button):
            button.configure(state="disabled" if blocked else "normal")
        if self._queue_pending or self.outside_busy():
            for action in ("quick", "ranked", "room", "join", "challenge"):
                self.actions[action].configure(state="disabled")
        if self.client and not self.client.has_feature("mm_filters"):
            self.view.search_opts_label.grid_remove()
        if self.client and not (self.client.welcome or {}).get("ranked_queue"):
            self.actions["ranked"].configure(state="disabled")
            self.view.ranked_sub.grid_remove()
