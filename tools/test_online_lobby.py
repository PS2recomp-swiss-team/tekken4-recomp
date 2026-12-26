"""Offline contracts for the public lobby client, match protocol and profile isolation."""
import ast
import contextlib
import hashlib
import importlib
import json
import os
from pathlib import Path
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


class ControlsAndActivity(unittest.TestCase):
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
            write_json(root / "release.json", {"version": "0.1.7-beta"})
            info = BuildInfo(hashlib.sha1(b"synthetic").hexdigest(), "a" * 40)
            exe.with_name("t4net_build.txt").write_text(
                f"{info.build_id} {info.elf_sha1} {info.code_id} {info.net}", encoding="ascii")
            with patch.multiple(online.core, ROOT=str(root), GAME_ELF=str(elf),
                                find_runtime=lambda s: (str(exe), "")):
                actual = online.build_info({})
                self.assertEqual(actual.release, "0.1.7-beta")
                self.assertEqual(actual.game, "t4")
                h = hashlib.sha256(b"t4-game-files-v1\n")
                for name in ("SLUS_203.28", "TEKKEN/DATA.BIN", "IRX/IOPRP243.IMG"):
                    h.update(name.encode() + b"\0" + hashlib.sha256(b"synthetic").hexdigest().encode() + b"\n")
                expected = hashlib.sha1(b"t4-lobby-code-v1:" + b"a" * 40 + b":MSVC 19.42:" +
                                        h.hexdigest().encode()).hexdigest()
                self.assertEqual(actual.code_id, expected)
                self.assertEqual(BuildInfo.wire_id(actual.as_wire()), actual.build_id)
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


if __name__ == "__main__":
    unittest.main(verbosity=2)
