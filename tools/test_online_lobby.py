"""Offline contracts for the public lobby client, match protocol and profile isolation."""
import ast
import contextlib
import hashlib
import importlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
CLIENT = ROOT / "online" / "t4lobby"
sys.path[:0] = [str(ROOT / name) for name in ("tools", "online", "launcher")]
import sync_lobby_client as sync
import t4_online as online
from t4lobby import BuildInfo, MatchTicket, i18n, servers, t4game, theme
from t4lobby.match_driver import MatchDriver


@contextlib.contextmanager
def isolated():
    with tempfile.TemporaryDirectory() as tmp:
        with patch.dict(os.environ, {key: tmp for key in ("APPDATA", "LOCALAPPDATA", "OPENRECOMP_HOME",
                                                        "TEMP", "TMP", "T5_ONLINE_DIR")}):
            for key in ("TEKKEN4_ONLINE_DIR", "RECOMPLAUNCHER", "RECOMPLAUNCHER_DATA"):
                os.environ.pop(key, None)
            yield Path(tmp)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class PublicTree(unittest.TestCase):
    def test_generated_tree(self):
        sync.check()
        checkout = Path(os.environ.get("T5DR_SOURCE", ROOT.parent / "padreader"))
        if checkout.is_dir():
            sync.check(sync.generate(checkout.resolve()))

    def test_only_public_client(self):
        self.assertFalse(any(p.name.lower() == "server" for p in CLIENT.rglob("*")))
        self.assertFalse((ROOT / "online" / "server").exists())
        for path in CLIENT.glob("*.py"):
            importlib.import_module("t4lobby." + path.stem)
            for node in ast.walk(ast.parse(sync.read(path))):
                if isinstance(node, ast.ImportFrom):
                    self.assertNotIn("server", (node.module or "").split("."))
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn("server", alias.name.split("."))

    def test_languages(self):
        import string
        keys = set()
        for path in [*CLIENT.glob("*.py"), ROOT / "launcher" / "t4_online.py"]:
            if path.name.startswith("i18n_"):
                continue
            for node in ast.walk(ast.parse(sync.read(path))):
                if (isinstance(node, ast.Call) and getattr(node.func, "id", "") in ("t", "N_") and node.args
                        and isinstance(node.args[0], ast.Constant)):
                    keys.add(node.args[0].value)
        def fields(text):
            return {name for _, name, _, _ in string.Formatter().parse(text) if name}
        for lang, name in i18n.CATALOGS.items():
            messages = importlib.import_module("t4lobby." + name).MESSAGES
            with self.subTest(language=lang):
                self.assertEqual(keys - messages.keys(), set())
                for key in keys:
                    self.assertTrue(messages[key], key)
                    self.assertEqual(fields(key), fields(messages[key]), key)


class Sessions(unittest.TestCase):
    def test_bundle_settings_survive_launcher_replacement(self):
        with isolated() as root:
            target = root / "launcher/t4core.py"
            target.parent.mkdir()
            shutil.copyfile(ROOT / "launcher/t4core.py", target)
            old, new = target.with_name("settings.json"), root / "settings.json"
            write_json(old, {"resolution": "low", "other_launcher": {"layout": [1, 2]}})
            for package, expected in (("bundle", new), ("standalone", old)):
                write_json(root / "release.json", {"version": "0.1.7", "package": package})
                spec = importlib.util.spec_from_file_location("_t4_install", target)
                core = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(core)
                self.assertEqual(Path(core.SETTINGS_PATH), expected)
                self.assertEqual(core.load_settings()["resolution"], "low")
                if package == "bundle":
                    core.save_settings({"resolution": "1080p"})
                    self.assertEqual(core.load_settings()["resolution"], "1080p")
                    self.assertEqual(json.loads(old.read_text())["resolution"], "low")
                    self.assertEqual(json.loads(new.read_text())["other_launcher"], {"layout": [1, 2]})

    def test_migrated_settings_round_trip(self):
        with isolated() as root:
            old, new = root / "launcher/settings.json", root / "settings.json"
            write_json(old, {"resolution": "low", "legacy": True})
            # The manager copies this 0.1.6 file before replacing launcher/.
            legacy = dict(iso="test.iso", resolution="1440p", fullscreen=True, sound=False,
                          debug_panel=True, fullscreen_exclusive=True, unlock_all=False, aa=False,
                          progressive=False, auto_vs=False, widescreen=True, runtime_exe="runner.exe",
                          last_run={"seconds": 45}, last_build={"ok": True})
            extra = {"custom": {"layout": [1, None]}, "another": "unknown"}
            new.write_text(json.dumps({**legacy, **extra}), encoding="utf-8-sig")
            with patch.multiple(online.core, BUNDLE=True, HERE=str(old.parent), SETTINGS_PATH=str(new)):
                loaded = online.core.load_settings()
                self.assertEqual(loaded, {**online.core.DEFAULTS, **legacy})
                loaded["resolution"] = "1080p"
                online.core.save_settings(loaded)
                self.assertEqual(json.loads(new.read_text()), {**loaded, **extra})
                self.assertEqual(online.core.load_settings(), loaded)
                self.assertEqual(json.loads(old.read_text()), {"resolution": "low", "legacy": True})

    def test_damaged_migrated_settings_backed_up(self):
        with isolated() as root:
            new = root / "settings.json"
            with patch.multiple(online.core, BUNDLE=True, HERE=str(root / "launcher"), SETTINGS_PATH=str(new)):
                for raw in (b'{"resolution":', b'[]', b'\xff', b'[' * 2000 + b']' * 2000):
                    with self.subTest(raw=raw):
                        new.write_bytes(raw)
                        loaded = online.core.load_settings()
                        self.assertTrue(loaded.pop("_warning"))
                        self.assertEqual(loaded, online.core.DEFAULTS)
                        self.assertFalse(new.exists())
                        self.assertEqual((root / "settings.json.bad").read_bytes(), raw)
                        online.core.save_settings(loaded)
                        self.assertEqual(online.core.load_settings(), online.core.DEFAULTS)

    def test_managed_login_hidden_without_profile_read(self):
        with isolated() as root, patch.object(online.core, "RECOMPLAUNCHER", True):
            os.environ.update(RECOMPLAUNCHER="1", RECOMPLAUNCHER_DATA=str(root / "managed"))
            online.core.configure_recomplauncher()
            tab = object.__new__(online.OnlineTab)
            tab.shared_button = Mock()
            tab.server_var = Mock()
            tab.server_list = []
            with patch.object(online, "_object", side_effect=AssertionError("profile read")):
                tab.refresh_shared_login()
                tab.shared_button.grid_remove.assert_called_once()
                tab.use_shared_login()

    def test_profiles(self):
        with isolated() as root:
            self.assertEqual(Path(online.online_dir()), root / "Tekken4Online")
            os.environ["TEKKEN4_ONLINE_DIR"] = str(root / "owner")
            self.assertEqual(Path(online.online_dir()), root / "owner")
            os.environ.update(RECOMPLAUNCHER="1", RECOMPLAUNCHER_DATA=str(root / "managed"))
            self.assertEqual(Path(online.online_dir()), root / "managed/online")
            self.assertEqual(Path(theme.cache_dir()), root / "managed/online/cache")
            tab = object.__new__(online.OnlineTab)
            tab.cfg_path = str(Path(online.online_dir()) / "online.json")
            tab.cfg = {}
            for var in ("remember", "strict", "pad", "server", "name", "pw", "fp"):
                obj = Mock()
                obj.get.return_value = var
                setattr(tab, var + "_var", obj)
            tab.pw_var.get.return_value = "never-save-this"
            tab._remember_session("dummy", "dummy-token")
            self.assertEqual(tab._load_cfg()["sessions"]["server"]["token"], "dummy-token")
            self.assertNotIn("never-save-this", sync.read(Path(tab.cfg_path)))
            self.assertEqual(list(root.iterdir()), [root / "managed"])
            self.assertEqual(tab._saved_session()["token"], "dummy-token")
            tab.server_list = [servers.ServerEntry("server", "127.0.0.1", 9998, "ca")]
            self.assertIsNone(tab._saved_session())
            tab.fp_var.get.return_value = ""
            tab._remember_session("dummy", "other-token")
            self.assertEqual(tab._saved_session()["token"], "other-token")
            tab.server_list[0].port += 1
            self.assertIsNone(tab._saved_session())
            tab.server_list[0].port -= 1
            tab.fp_var.get.return_value = "1" * 64
            self.assertIsNone(tab._saved_session())
            tab._remember_session(None, None)
            self.assertEqual(tab._load_cfg()["sessions"], {})

    def test_shared_login_trust_boundary(self):
        with isolated() as root:
            entries, _ = servers.load()
            target = servers.default_entry(entries)
            write_json(root / "online.json", {"sessions": {
                "t5dr online": {"token": "older", "saved": 1},
                "tls://" + target.host + ":7781": {"token": "latest", "saved": 2},
                target.host: {"token": "plain", "saved": 3},
                "tls://127.0.0.1:7777": {"token": "other", "saved": 4}}})
            self.assertEqual(online.shared_login(target.name, entries)["token"], "latest")
            self.assertIsNone(online.shared_login(target.share_string(), entries))
            self.assertIsNone(online.shared_login(target.address, entries))
            spoof = servers.ServerEntry(target.name, "127.0.0.1", target.port, "ca")
            self.assertIsNone(online.shared_login(target.name, [spoof]))
            self.assertIsNone(online.shared_login("other", entries))


class StartMatch(unittest.TestCase):
    def start(self, root, **settings):
        game = object.__new__(online.LobbyGame)
        game.s, game.exe = settings, str(root / "ps2EntryRunner.exe")
        with patch.multiple(online.core, SAVE_DIR=str(root / "save"), LAUNCHER_LOG_DIR=str(root / "logs"),
                            LAST_RUN_LOG=str(root / "logs/last_run.log"), GAME_ELF="elf"), \
                patch.object(online.core, "exe_knows", return_value=False), \
                patch.object(online.subprocess, "Popen") as popen:
            game.start_match({"TEKKEN4_NET": "join:127.0.0.1:14000"})
        return popen.call_args.kwargs["env"]

    def test_sound_always_runs_online(self):
        # Both PCs compare the sound driver's answers: Sound off must not change the game state.
        with isolated() as root, patch.dict(os.environ):
            os.environ.pop("TEKKEN4_AUDIO_MUTE", None)
            (root / "save").mkdir()
            silent, loud = self.start(root, sound=False), self.start(root, sound=True)
            self.assertEqual((silent["TEKKEN4_SOUND"], silent["TEKKEN4_AUDIO_MUTE"]), ("1", "1"))
            self.assertEqual(loud["TEKKEN4_SOUND"], "1")
            self.assertNotIn("TEKKEN4_AUDIO_MUTE", loud)
            self.assertEqual(silent["TEKKEN4_NET"], "join:127.0.0.1:14000")

    def test_online_memory_card_starts_empty(self):
        with isolated() as root:
            card = root / "save/mc0/BASLUS-20328"
            card.mkdir(parents=True)
            (card / "data").write_bytes(b"saved")
            (root / "save/mc1").mkdir()
            self.start(root, sound=True)
            self.start(root, sound=True)
            self.assertFalse((root / "save/mc0").exists() and os.listdir(root / "save/mc0"))
            kept = [p for p in (root / "save").glob("mc0-*") if (p / "BASLUS-20328/data").read_bytes() == b"saved"]
            self.assertEqual(len(kept), 1)
            self.assertTrue((root / "save/mc1").is_dir())       # an empty one stays where it is


class ControlsAndActivity(unittest.TestCase):
    def test_lobby_stop_waits_for_process(self):
        game = object.__new__(online.LobbyGame)
        with subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(10)"],
                              creationflags=online.core.NO_WINDOW) as child:
            game.proc = child
            game.stop()
            self.assertIsNotNone(child.returncode)
            game.stop()

    def test_lobby_stop_outlives_a_stuck_process(self):
        game = object.__new__(online.LobbyGame)
        game.proc = Mock()
        game.proc.poll.return_value = None
        game.proc.wait.side_effect = subprocess.TimeoutExpired("game", 5)
        game.stop()
        game.proc.kill.assert_called_once()

    def test_missing_game_program_is_said(self):
        game = object.__new__(online.LobbyGame)
        game.s, game.exe = {}, None
        with patch.object(online.subprocess, "Popen", side_effect=AssertionError), self.assertRaises(RuntimeError):
            game.start_match({})

    def test_taskkill_failure_uses_process_handle(self):
        proc = Mock(pid=123)
        with patch.object(subprocess, "run", side_effect=subprocess.CalledProcessError(1, "taskkill")) as run:
            online.core.kill_tree(proc)
        self.assertTrue(run.call_args.kwargs["check"])
        proc.kill.assert_called_once()

    def test_player_one_pad_bindings(self):
        with isolated() as root, patch.object(online.core, "SAVE_DIR", str(root)):
            files = online.OnlineTab.pad_controls()
            pad = files.refresh()
            self.assertEqual(pad.face_sources("xinput")["cross"], ["A"])
            (root / "controls.ini").write_text(
                "[player1.pad]\n3 = B LB\n4 = A LB\n[player2.pad]\n3 = Y\n", encoding="utf-8")
            pad = files.refresh()
            self.assertEqual(pad.face_sources("xinput")["cross"], ["B"])
            self.assertEqual(pad.face_sources("xinput")["circle"], ["A"])
            faces = pad.face_sources("dinput", vid=0x054C, pid=0x0CE6)
            self.assertEqual(faces["cross"], ["B3"])
            self.assertEqual(faces["circle"], ["B2"])

    def test_mutual_exclusion(self):
        tab = object.__new__(online.OnlineTab)
        tab.app = Mock(game=None, build_busy=False)
        tab.client, tab.driver, tab.match, tab.set_bar = None, None, None, None
        tab.spec = Mock(active=False)
        tab._login_busy = tab._queue_pending = False
        self.assertFalse(tab.busy())
        tab._queue_pending = True
        self.assertTrue(tab.busy())
        tab.app.build_busy = True
        self.assertTrue(tab.outside_busy())
        tab.app.game, tab.app.build_busy = object(), False
        self.assertTrue(tab.outside_busy())
        tab._lobby_game = tab.app.game
        self.assertFalse(tab.outside_busy())


class Compatibility(unittest.TestCase):
    def test_rebuild_after_runner_update(self):
        with isolated() as root, patch.multiple(online.core, ROOT=str(root), IS_RELEASE=True,
                                                _manifest={"runtime": "prebuilt"},
                                                BUILD_STATE=str(root / "state.json")):
            runner = root / "deps/ps2recomp/out/runtime/ps2xRuntime/ps2EntryRunner.exe"
            runner.parent.mkdir(parents=True)
            runner.write_bytes(b"old")
            packaged = root / "bin/runtime"
            packaged.mkdir(parents=True)
            (packaged / runner.name).write_bytes(b"new")
            (packaged / "ps2EntryRunner-sse2.exe").write_bytes(b"baseline")
            settings = {"runtime_exe": str(runner)}
            self.assertIsNone(online.core.find_runtime(settings)[0])
            for version in (b"baseline", b"new"):
                runner.write_bytes(version)
                self.assertEqual(online.core.find_runtime(settings)[0], str(runner))

    def test_old_peer_queue_shows_update(self):
        tab = object.__new__(online.OnlineTab)
        build = BuildInfo("a" * 40, "b" * 40, "0.1.7")
        other = BuildInfo("a" * 40, "c" * 40, "0.1.6-beta")
        tab.client = Mock(me={"id": 1, "status": "queue"})
        tab.client.compatible.side_effect = lambda p: p["build"] == build.build_id
        tab.status = Mock()
        peer = dict(id=2, status="queue", build=other.build_id)
        tab._last_lobby = {"players": [peer]}
        language = i18n.language()
        self.addCleanup(i18n.set_language, language)
        i18n.set_language("en")
        tab._queue_status()
        self.assertIn("update", tab.status.call_args.args[0])
        peer["build"] = build.build_id
        tab._queue_status()
        self.assertNotIn("update", tab.status.call_args.args[0])

    def test_wire_identity(self):
        with isolated() as root:
            elf = root / "game/disc/SLUS_203.28"
            for name in online.GAME_FILES:
                path = root / "game/disc" / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(b"synthetic")
            exe = root / "bin/runtime/run.exe"
            compiler = ["CXX_ID=MSVC", "CXX_VERSION=19.42"]
            write_json(exe.with_name("t4net_build.json"), {"toolchain": compiler})
            write_json(root / "release.json", {"version": "0.1.7"})
            info = BuildInfo(hashlib.sha1(b"synthetic").hexdigest(), "a" * 40)
            exe.with_name("t4net_build.txt").write_text(
                f"{info.build_id} {info.elf_sha1} {info.code_id} {info.net}", encoding="ascii")
            with patch.multiple(online.core, ROOT=str(root), GAME_ELF=str(elf),
                                find_runtime=lambda s: (str(exe), "")):
                actual = online.build_info({})
                self.assertEqual(actual.release, "0.1.7")
                self.assertEqual(actual.game, "t4")
                h = hashlib.sha256(b"t4-game-files-v1\n")
                for name in ("SLUS_203.28", "TEKKEN/DATA.BIN", "IRX/IOPRP243.IMG"):
                    h.update(name.encode() + b"\0" + hashlib.sha256(b"synthetic").hexdigest().encode() + b"\n")
                expected = hashlib.sha1(b"t4-lobby-code-v1:" + b"a" * 40 + b":MSVC 19.42:" +
                                        h.hexdigest().encode()).hexdigest()
                self.assertEqual(actual.code_id, expected)
                self.assertEqual(BuildInfo.wire_id(actual.as_wire()), actual.build_id)
                write_json(root / "release.json", {"version": "0.1.8-beta"})
                self.assertEqual(online.build_info({}).build_id, actual.build_id)
                path.write_bytes(b"changed")
                self.assertNotEqual(online.build_info({}).build_id, actual.build_id)
                elf.write_bytes(b"stale")
                with self.assertRaises(ValueError):
                    online.build_info({})

    def test_ticket_and_proven_result(self):
        with isolated() as root:
            tab = Mock()
            tab.app.settings = {}
            tab.client.me = dict(name="Local", guest=True)
            tab.call.side_effect = lambda fn, *args: fn(*args)
            game = Mock()
            game.running.return_value = True
            launch = Mock(return_value=game)
            driver = MatchDriver(tab, launch, root)
            ticket = MatchTicket("abcd", "join", 1, 13000, ("127.0.0.1", 14000), "lan", 12, 0, 2,
                                 ranked=True, opponent=dict(name="Other", guest=True), build="b" * 16,
                                 key="f" * 32, seed=100)
            driver.on_event({"t": "match_start", "ticket": ticket})
            env = launch.call_args.args[0]
            self.assertEqual(env["TEKKEN4_NET"], "join:127.0.0.1:14000")
            self.assertEqual(env["TEKKEN4_NET_PORT"], "13000")
            self.assertEqual(env["TEKKEN4_NET_KEY"], ticket.key)
            self.assertEqual(env["TEKKEN4_NET_AUTO_VS"], "1")
            self.assertEqual(driver.delay, None if env["TEKKEN4_NET_DELAY"] == "auto"
                             else int(env["TEKKEN4_NET_DELAY"]))
            self.assertEqual(env["TEKKEN4_NET_BUILD"], ticket.build)
            path = Path(env["TEKKEN4_NET_RESULT"])
            data = dict(schema=t4game.RESULT_SCHEMA, match="other", match_result_proven=True, score=[3, 1], winner=0)
            write_json(path, data)
            driver.poll()
            tab.client.report_result.assert_not_called()
            write_json(path, dict(data, match=ticket.match_id))
            driver.poll()
            driver.poll()
            tab.client.report_result.assert_called_once()
            report = tab.client.report_result.call_args.kwargs
            self.assertEqual((report["source"], report["winner"], report["score"]), ("game", 0, [3, 1]))
            driver.on_event(dict(t="match_result", match=ticket.match_id, set={"next": {"in": 3}}))
            tab.client.set_next.assert_called_once_with(ticket.match_id, False)
            driver.rematch(None, True)
            tab.client.rematch.assert_called_once_with(ticket.match_id, True, False, False)
            driver.close()
            game.stop.assert_called_once()

    def ended(self, code, *, connected=True, log="", ranked=True, stopped=False, last_line="", session="", result=False):
        """The report of a match whose game ended without a result. last_line: written just before it ended.
        session: why the game closed its session report ("": it was killed, the report is still open). result: the
        report holds a finished match."""
        with isolated() as root:
            tab = Mock()
            tab.app.settings = {}
            tab.client.me = dict(name="Local", guest=True)
            tab.call.side_effect = lambda fn, *args: fn(*args)
            net = root / "net.log"

            def running():
                if session:
                    data = dict(schema=t4game.RESULT_SCHEMA, match="abcd", reporting_finished=True, reason=session)
                    if result:
                        data.update(match_result_proven=True, winner=1, draw=False, score=[1, 3], hash_agreed=None)
                    (root / "t4_result-abcd.json").write_text(json.dumps(data), encoding="utf-8")
                if last_line:
                    with net.open("a", encoding="ascii") as out:
                        out.write(last_line)
                return code is None
            game = Mock(stopped_by_user=stopped, proc=Mock(returncode=code))
            game.running.side_effect = running

            def launch(env):
                net.write_text(("[tekken4-net] connected (join, P2), peer x\n" if connected else "") + log,
                               encoding="ascii")
                return game
            driver = MatchDriver(tab, launch, root)
            ticket = MatchTicket("abcd", "join", 1, 13000, ("127.0.0.1", 14000), "lan", 12, 0, 2, ranked=ranked,
                                 opponent=dict(name="Other", guest=True), build="b" * 16, key="f" * 32, seed=100)
            driver.on_event({"t": "match_start", "ticket": ticket})
            notes = driver.poll()
            if not tab.client.report_result.called:
                return [n["kind"] for n in notes if n["kind"] == "ask_result"]
            driver.poll()
            tab.client.report_result.assert_called_once()
            report = tab.client.report_result.call_args.kwargs
            if result:
                return report["source"], report["winner"], report["score"]
            self.assertEqual((report["winner"], report["score"], report["match_id"]), (None, None, "abcd"))
            self.assertEqual(bool(report["desync"]), report["reason"] == "desync")
            return report["source"], report["reason"]

    def test_closed_game_is_a_quit_and_a_crash_is_a_crash(self):
        # The server's rules need the difference: closing a ranked fight is a loss, a crash is not.
        self.assertEqual(self.ended(0), ("quit", "quit"))
        self.assertEqual(self.ended(1, stopped=True), ("quit", "quit"))
        self.assertEqual(self.ended(0xC0000005), ("crash", "exit 3221225477"))
        self.assertEqual(self.ended(None), [])

    def test_lost_opponent_is_never_this_players_quit(self):
        lost = "[tekken4-net] peer lost (peer_quit): the opponent left (its game was closed)\n"
        self.assertEqual(self.ended(0, log=lost), ("disconnect", "peer_quit"))
        self.assertEqual(self.ended(None, log=lost, session="peer_lost"), ("disconnect", "peer_quit"))
        self.assertEqual(self.ended(0, last_line=lost), ("disconnect", "peer_quit"))

    def test_closing_a_frozen_game_is_not_a_quit(self):
        # The opponent's game crashed: this one stands still until the 20 s timeout, and its player closes it first.
        line = "[  61.200] goodbye: the last packet from the opponent came %d ms ago\n"
        self.assertEqual(self.ended(0, last_line=line % 8400, session="process_exit"), ("disconnect", "peer_silent"))
        self.assertEqual(self.ended(0, last_line=line % 1300, session="process_exit"), ("disconnect", "peer_silent"))
        self.assertEqual(self.ended(0, last_line=line % 14, session="process_exit"), ("quit", "quit"))
        self.assertEqual(self.ended(0xC0000005, last_line=line % 8400), ("crash", "exit 3221225477"))
        # The opponent's game hangs, but its connection still answers: after 20 s that is no quit either. A short wait
        # (a slow PC, a bad connection) is no way out of a match.
        stood = line % 14 + "[  61.200] goodbye: this game had stood still for %d ms, waiting for the opponent's next input\n"
        self.assertEqual(self.ended(0, last_line=stood % 25000, session="process_exit"), ("disconnect", "peer_silent"))
        self.assertEqual(self.ended(0, last_line=stood % 4000, session="process_exit"), ("quit", "quit"))

    def test_a_session_that_was_over_is_not_a_quit(self):
        # After a desync the fight goes on without a result. Ranked: said at once, the lobby plays the game again.
        # Whoever closes it first must not lose. A casual game goes on until the players close it.
        self.assertEqual(self.ended(None, session="desync"), ("manual", "desync"))
        self.assertEqual(self.ended(None, session="desync", ranked=False), [])
        self.assertEqual(self.ended(0, session="desync"), ("manual", "desync"))
        self.assertEqual(self.ended(1, stopped=True, session="desync"), ("manual", "desync"))
        self.assertEqual(self.ended(0, session="rematch_declined"), ("manual", "rematch_declined"))

    def test_winner_who_closes_at_once_keeps_the_win(self):
        self.assertEqual(self.ended(0, session="process_exit", result=True), ("game", 1, [1, 3]))

    def test_goodbye_waits_for_the_last_inputs(self):
        # The other game's goodbye is here, but this game still plays the inputs it has: they can decide the match.
        lost = "[  90.100] peer lost (peer_quit): the opponent left (its game was closed)\n"
        with isolated() as root:
            tab, game = Mock(), Mock(stopped_by_user=False, proc=Mock(returncode=None))
            tab.app.settings, tab.client.me = {}, dict(name="Local", guest=True)
            tab.call.side_effect = lambda fn, *args: fn(*args)
            game.running.return_value = True

            def launch(env):
                (root / "net.log").write_text("connected (join, P2), peer x\n" + lost, encoding="ascii")
                return game
            driver = MatchDriver(tab, launch, root)
            driver.on_event({"t": "match_start", "ticket": MatchTicket(
                "abcd", "join", 1, 13000, ("127.0.0.1", 14000), "lan", 12, 0, 2, ranked=True,
                opponent=dict(name="Other", guest=True), build="b" * 16, key="f" * 32, seed=100)})
            now = 1000.0
            with patch("t4lobby.match_driver.time.monotonic", side_effect=lambda: now):
                driver.poll()
                now += 1
                driver.poll()
                tab.client.report_result.assert_not_called()
                now += 3                                        # never longer than this
                driver.poll()
            self.assertEqual(tab.client.report_result.call_args.kwargs["source"], "disconnect")

    def test_unconnected_and_casual_games_as_before(self):
        fail = "[tekken4-net] cannot connect (build_mismatch): other build\n"
        self.assertEqual(self.ended(0, connected=False), ("manual", "no_peer"))
        self.assertEqual(self.ended(0, connected=False, log=fail), ("manual", "build_mismatch"))
        self.assertEqual(self.ended(0, ranked=False), ["ask_result"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
