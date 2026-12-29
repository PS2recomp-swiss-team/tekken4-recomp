"""Mocked launcher online checks. No processes, game files or network traffic.

Run only in an owner-authorized validation session:
python -B -m unittest discover -s tools -p test_launcher_online.py -v
"""
from contextlib import ExitStack
import importlib.util
import os
from pathlib import Path
import unittest
from unittest.mock import mock_open, patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("t4core_online_tests", ROOT / "launcher" / "t4core.py")
core = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)


class OnlineCommandTests(unittest.TestCase):
    def ready(self, runtime=None):
        stack = ExitStack()
        self.addCleanup(stack.close)
        runtime = runtime or os.path.join(core.ROOT, "deps", "ps2recomp", "out", "runtime", "ps2xRuntime", "ps2EntryRunner.exe")
        stack.enter_context(patch.object(core, "find_runtime", return_value=(runtime, "selected")))
        stack.enter_context(patch.object(core, "play_problems", return_value=[]))
        stack.enter_context(patch.object(core, "effective_iso", return_value="own game.iso"))
        stack.enter_context(patch.object(core.os.path, "isfile", return_value=True))
        return runtime

    def test_host_and_join_use_selected_build_and_mandatory_preflight(self):
        self.ready()
        for role in ("host", "join"):
            with self.subTest(role=role):
                command = core.online_command({}, role, "127.0.0.1", 7401)
                self.assertEqual(core.player_python(), command[0])
                self.assertEqual(["-I", "-u"], command[1:3])
                self.assertTrue(command[3].endswith("net_play.py"))
                self.assertFalse(any("powershell" in arg.lower() for arg in command))
                self.assertEqual("own game.iso", command[command.index("-Iso") + 1])
                self.assertEqual("7401", command[command.index("-Port") + 1])
                self.assertEqual("runtime", command[command.index("-BuildDir") + 1])
                self.assertEqual("auto", command[command.index("-Delay") + 1])
                self.assertEqual("1", command[command.index("-Sound") + 1])
                self.assertNotIn("-SkipPreflight", command)
                self.assertEqual(["-Host"] if role == "host" else ["-Join", "127.0.0.1"], command[-1:] if role == "host" else command[-2:])

    def test_auto_vs_is_default_and_can_be_turned_off(self):
        self.ready()
        self.assertTrue(core.DEFAULTS["auto_vs"])
        self.assertNotIn("-NoAutoVs", core.online_command({}, "host"))
        self.assertNotIn("-NoAutoVs", core.online_command({"auto_vs": True}, "host"))
        command = core.online_command({"auto_vs": False}, "join", "127.0.0.1")
        self.assertIn("-NoAutoVs", command)
        self.assertEqual(["-Join", "127.0.0.1"], command[-2:])

    def test_rounds_are_explicit_and_identical_for_host_and_join(self):
        self.ready()
        self.assertNotIn("-Rounds", core.online_command({}, "host"))
        for role in ("host", "join"):
            command = core.online_command({}, role, "127.0.0.1", rounds=3)
            self.assertEqual("3", command[command.index("-Rounds") + 1])
        for rounds in (0, 6, True, "3", 3.5):
            with self.subTest(rounds=rounds), self.assertRaises(ValueError):
                core.online_command({}, "host", rounds=rounds)

    def test_invalid_role_port_and_peer_fail_before_play_checks(self):
        cases = (("lobby", "", 7400), ("host", "", 0), ("host", "", 65536),
                 ("host", "", "bad"), ("join", "host.invalid", 7400),
                 ("join", "127.0.0.1; ignored", 7400))
        with patch.object(core, "play_problems") as problems:
            for role, peer, port in cases:
                with self.subTest(role=role, peer=peer, port=port):
                    with self.assertRaises(ValueError):
                        core.online_command({}, role, peer, port)
            problems.assert_not_called()

    def test_missing_build_or_iso_blocks_online(self):
        with patch.object(core, "play_problems", return_value=["Choose your own ISO."]):
            with self.assertRaisesRegex(ValueError, "own ISO"):
                core.online_command({}, "host")

    def test_unusual_runtime_layout_and_missing_identity_block_online(self):
        self.ready(os.path.join(core.ROOT, "custom", "ps2EntryRunner.exe"))
        with self.assertRaisesRegex(ValueError, "local build"):
            core.online_command({}, "host")
        with patch.object(core, "find_runtime", return_value=(os.path.join(core.ROOT, "deps", "ps2recomp", "out", "runtime", "ps2xRuntime", "ps2EntryRunner.exe"), "selected")):
            with patch.object(core.os.path, "isfile", return_value=False):
                with self.assertRaisesRegex(ValueError, "identity"):
                    core.online_command({}, "host")


class BuildCommandTests(unittest.TestCase):
    def test_build_uses_console_python_with_legacy_flags_and_dry_run_never_accepts_license(self):
        command = core.build_command("own game.iso", dry_run=True, accept_microsoft_license=True)
        self.assertEqual(command[:3], [core.player_python(), "-I", "-u"])
        self.assertTrue(command[3].endswith("build_game.py"))
        self.assertEqual(command[-3:], ["-Iso", "own game.iso", "-WhatIf"])
        self.assertNotIn("-AcceptMicrosoftLicense", command)
        self.assertIn("-AcceptMicrosoftLicense", core.build_command("own.iso", accept_microsoft_license=True))


class EnvironmentTests(unittest.TestCase):
    def test_offline_and_online_helper_start_without_inherited_net_test_state(self):
        inherited = {"TEKKEN4_NET": "host:7400", "TEKKEN4_NET_AUTO_VS": "1",
                     "TEKKEN4_NET_ROUNDS": "5",
                     "TEKKEN4_NET_SIM": "old experiment", "TEKKEN4_RB_SELFTEST": "1",
                     "TEKKEN4_RAND_SEED": "42", "UNRELATED_SETTING": "keep"}
        settings = dict(core.DEFAULTS)
        with patch.dict(core.os.environ, inherited, clear=True), \
                patch.object(core, "effective_iso", return_value="own game.iso"), \
                patch.object(core, "graphics_env_names", return_value={}), \
                patch.object(core, "graphics_support", return_value={"fullscreen": False, "aa": False, "progressive": False}):
            env = core.game_env(settings)
        self.assertFalse(any(name.startswith(("TEKKEN4_NET", "TEKKEN4_RB_")) for name in env))
        self.assertNotIn("TEKKEN4_RAND_SEED", env)
        self.assertEqual("keep", env["UNRELATED_SETTING"])
        self.assertEqual("own game.iso", env["TEKKEN4_ISO"])


class OnlineLifecycleTests(unittest.TestCase):
    def prepare(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        stack.enter_context(patch.object(core, "find_runtime", return_value=("selected runner", "selected")))
        stack.enter_context(patch.object(core, "online_command", return_value=["mock helper"]))
        stack.enter_context(patch.object(core, "game_env", return_value={"checked": "environment"}))
        mkdir = stack.enter_context(patch.object(core.os, "makedirs"))
        opened = stack.enter_context(patch("builtins.open", mock_open()))
        spawn = stack.enter_context(patch.object(core.subprocess, "Popen"))
        return core.OnlineRun({}, "host"), mkdir, opened, spawn

    def test_start_and_successful_helper_exit_do_not_claim_connection_passed(self):
        run, mkdir, opened, spawn = self.prepare()
        spawn.return_value.wait.return_value = 0
        run.start()
        spawn.assert_called_once_with(["mock helper"], cwd=core.ROOT, env={"checked": "environment"},
                                      stdout=opened(), stderr=core.subprocess.STDOUT, creationflags=core.NO_WINDOW)
        mkdir.assert_called_once_with(core.LAUNCHER_LOG_DIR, exist_ok=True)
        record = run.wait()
        self.assertTrue(record["ok"])
        self.assertIn("see the log", record["note"])
        opened().close.assert_called_once()

    def test_failed_spawn_closes_log(self):
        run, _, opened, spawn = self.prepare()
        spawn.side_effect = OSError("synthetic spawn failure")
        with self.assertRaises(OSError):
            run.start()
        opened().close.assert_called_once()

    def test_stop_kills_helper_tree_and_nonzero_exit_is_reported(self):
        run, _, _, spawn = self.prepare()
        spawn.return_value.poll.return_value = None
        spawn.return_value.wait.return_value = 7
        run.start()
        with patch.object(core, "kill_tree") as kill:
            run.stop()
            kill.assert_called_once_with(run.proc)
        self.assertTrue(run.stopped_by_user)
        self.assertEqual("stopped from the launcher", run.wait()["note"])
        run.stopped_by_user = False
        record = run.wait()
        self.assertFalse(record["ok"])
        self.assertEqual(7, record["exit"])


class PreflightAndPeerCommandTests(unittest.TestCase):
    ready = OnlineCommandTests.ready

    def test_each_pc_gets_300_seconds_for_the_check(self):
        self.ready()
        for role in ("host", "join"):
            command = core.online_command({}, role, "127.0.0.1")
            self.assertEqual("300", command[command.index("-PreflightTimeoutSeconds") + 1])

    def test_join_takes_address_and_port_from_one_field(self):
        self.ready()
        command = core.online_command({}, "join", " 127.0.0.1:47741 ", 7400)
        self.assertEqual("47741", command[command.index("-Port") + 1])
        self.assertEqual(["-Join", "127.0.0.1"], command[-2:])
        command = core.online_command({}, "host", "", "47742")
        self.assertEqual("47742", command[command.index("-Port") + 1])

    def test_join_port_in_the_address_wins_over_a_bad_or_empty_field(self):
        self.ready()
        for field in ("", "abc", 0):
            with self.subTest(field=field):
                command = core.online_command({}, "join", "127.0.0.1:47741", field)
                self.assertEqual("47741", command[command.index("-Port") + 1])
        with self.assertRaisesRegex(ValueError, "number from 1 to 65535"):
            core.online_command({}, "join", "127.0.0.1", "abc")     # no port in the address: the field counts

    def test_an_image_proven_to_be_another_disc_never_goes_online(self):
        self.ready()
        with patch.object(core, "iso_disc_id", return_value="SLUS_209.67"):
            for role in ("host", "join"):
                with self.subTest(role=role), self.assertRaisesRegex(ValueError, "another disc.*in the 'Build' tab"):
                    core.online_command({}, role, "127.0.0.1")
        for found in (core.TEKKEN4_DISC_ID, None):      # proven Tekken 4, or unreadable: the build's check decides
            with patch.object(core, "iso_disc_id", return_value=found):
                command = core.online_command({}, "host")
                self.assertEqual("own game.iso", command[command.index("-Iso") + 1])

    def test_bad_port_says_what_a_port_is(self):
        for port in ("bad", "", "0", "65536", "-1", "7400.5", True, None):
            with self.subTest(port=port), self.assertRaisesRegex(ValueError, "number from 1 to 65535"):
                core.online_command({}, "host", "", port)


class ParsePeerTests(unittest.TestCase):
    def test_address_and_address_with_port(self):
        self.assertEqual(("203.0.113.5", 7400), core.parse_peer("203.0.113.5", 7400))
        self.assertEqual(("203.0.113.5", 7401), core.parse_peer(" 203.0.113.5 ", "7401"))
        self.assertEqual(("203.0.113.5", 47750), core.parse_peer("203.0.113.5:47750", 7400))   # the text wins
        self.assertEqual(("127.0.0.1", 7400), core.parse_peer("127.0.0.1"))
        self.assertEqual(("100.64.0.9", 7400), core.parse_peer("100.64.0.9:7400", "junk"))     # field not needed

    def test_refusals_are_plain_sentences(self):
        cases = {
            "": "Enter the host's address",
            "my-friend.example.org": "not a name",
            "localhost": "not a name",
            "::1": "IPv6",
            "[2001:db8::1]:7400": "IPv6",
            "2001:db8::1": "IPv6",
            "300.1.2.3": "not a valid IPv4 address",
            "1.2.3": "not a valid IPv4 address",
            "0.0.0.0": "cannot be the host's address",
            "255.255.255.255": "cannot be the host's address",
            "224.0.0.1": "cannot be the host's address",
            "203.0.113.5:": "number from 1 to 65535",
            "203.0.113.5:port": "number from 1 to 65535",
            "203.0.113.5:70000": "number from 1 to 65535",
            "203.0.113.5:0": "number from 1 to 65535",
        }
        for text, words in cases.items():
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, words):
                core.parse_peer(text, 7400)
        with self.assertRaisesRegex(ValueError, "number from 1 to 65535"):
            core.parse_peer("203.0.113.5", "seven")


# Lines as tools/net_play.py and tools/net_preflight.py print them (net_* lines: the helper's net.log follower).
PREAMBLE = [
    "Compiler: Clang 23.1.3. Windows SDK and MSVC headers/library versions are not recorded in this build stamp.",
    "Hashing your game files (SHA-256); this can take a minute.",
    "Build id: 769d3510450ea3f1",
    "host: build 769d3510450ea3f1, diagnostics=0, logs: x",
    "Both PCs must run this command now. Waiting for matching build/compiler/ISO and a two-way UDP reply.",
    "Firewall: allow this Python UDP check AND ps2EntryRunner.exe, or configure the UDP port rule yourself.",
    "UDP check: host, host port 7400. Start the other PC now; waiting up to 300 seconds.",
]
PEER = ["Peer build: 769d3510450ea3f1", "Peer C++ compiler: Clang 23.1.3", "Peer ISO SHA-256: ab"]
PASSED = ["MATCH: build id, C++ compiler, ISO hash and protocol settings agree.",
          "UDP OK: both PCs exchanged and acknowledged packets on the host game port.",
          "Allow ps2EntryRunner.exe separately in Windows Firewall. This Python probe cannot check its application rule.",
          "Starting the game. Close its window when done; then collect the logs on both PCs."]
CONNECTED = "net_connected: the two games found each other."
EXIT = "Game exit code: 0. Logs: x"


class OnlineStateTests(unittest.TestCase):
    def test_states_of_a_normal_run_in_order(self):
        self.assertEqual("starting", core.online_state([]))
        self.assertEqual("starting", core.online_state(["some unrelated line"]))
        self.assertEqual("checking", core.online_state(PREAMBLE[:2]))
        self.assertEqual("waiting", core.online_state(["UDP check: join, host port 7400. Start the other PC now"]))
        self.assertEqual("waiting", core.online_state(PREAMBLE))       # the hashing lines come before the wait
        self.assertEqual("waiting", core.online_state(PREAMBLE + PEER))
        self.assertEqual("check_passed", core.online_state(PREAMBLE + PEER + PASSED))
        self.assertEqual("playing", core.online_state(PREAMBLE + PEER + PASSED + [CONNECTED]))
        self.assertEqual("ended", core.online_state(PREAMBLE + PEER + PASSED + [CONNECTED, "NETSUMMARY final x", EXIT]))

    def test_playing_only_from_net_connected(self):
        self.assertEqual("check_passed", core.online_state(PREAMBLE + PEER + PASSED + [EXIT]))
        self.assertEqual("check_passed", core.online_state(PASSED + ["NETSUMMARY final wall frames 10"]))

    def test_no_session_then_exit_stays_offline(self):
        lines = PREAMBLE + PEER + PASSED + [
            "net_no_session: no_peer: The other game did not answer in 120 seconds. Check the address, the port, and "
            "that 'Start at VS character select' is the same on both PCs.", EXIT]
        self.assertEqual("offline", core.online_state(lines))
        self.assertEqual("offline", core.online_state(lines + [CONNECTED, EXIT]))    # never calmer than seen

    def test_peer_lost_and_desync_beat_a_clean_exit(self):
        played = PREAMBLE + PEER + PASSED + [CONNECTED]
        self.assertEqual("peer_lost", core.online_state(played + ["net_peer_lost: peer_quit: The other player closed "
                                                                  "the game.", EXIT]))
        self.assertEqual("desync", core.online_state(played + ["net_desync: DESYNC at frame 4410", EXIT]))
        self.assertEqual("desync", core.online_state(played + ["NETDESYNC f=4410 local=1 peer=2", EXIT]))
        self.assertEqual("desync", core.online_state(played + ["net_desync: x", "net_peer_lost: peer_quit: y", EXIT]))

    def test_settings_and_mismatch(self):
        auto_vs = ["DIFFERENT auto_vs: local=1; peer=0",
                   "The box 'Start at VS character select' must be the same on both PCs.",
                   "build_mismatch: the values above differ. Fix them on both PCs and retry."]
        self.assertEqual("settings", core.online_state(PREAMBLE + PEER + auto_vs))
        both = ["DIFFERENT iso_sha256: local=a; peer=b", "Use the same USA disc image."] + auto_vs
        self.assertEqual("mismatch", core.online_state(PREAMBLE + PEER + both))
        self.assertEqual("mismatch", core.online_state(["Peer build: 00", "DIFFERENT build_id: local=a; peer=b",
                                                        "build_mismatch: the values above differ."]))
        self.assertEqual("mismatch", core.online_state(["build_mismatch: the values above differ."]))

    def test_failures_before_the_game(self):
        self.assertEqual("timeout", core.online_state(PREAMBLE + [
            "udp_timeout: no complete two-way check within 300 seconds. Both PCs must run this command."]))
        self.assertEqual("port_busy", core.online_state(["udp_bind_failed: local UDP port 7400 is unavailable."]))
        self.assertEqual("identity", core.online_state(["Build identity check failed: invalid_identity: missing."]))
        self.assertEqual("identity", core.online_state(["invalid_identity: ISO missing."]))
        self.assertEqual("config", core.online_state(["invalid_bind: TEKKEN4_NET_BIND is not an IPv4 address."]))
        self.assertEqual("config", core.online_state(["invalid_local_port: 0"]))
        self.assertEqual("peer", core.online_state(["invalid_peer: host name did not resolve to IPv4 within 5 s."]))

    def test_the_most_severe_state_is_kept(self):
        self.assertEqual("port_busy", core.online_state(["udp_bind_failed: x", PREAMBLE[-1]]))
        self.assertEqual("timeout", core.online_state(["udp_timeout: x", "UDP check: again"]))
        self.assertEqual("mismatch", core.online_state(PEER + ["DIFFERENT build_id: a", "build_mismatch: x"] + PASSED))

    def test_every_mark_names_a_known_state_and_the_order_is_complete(self):
        self.assertEqual(len(core.ONLINE_SEVERITY), len(set(core.ONLINE_SEVERITY)))
        for text, state in core.ONLINE_MARKS:
            self.assertIn(state, core.ONLINE_STATES + ("exit",), text)
        for state in ("desync", "peer_lost", "offline", "settings", "playing", "check_passed", "ended"):
            self.assertIn(state, core.ONLINE_STATES)
        rank = core.ONLINE_SEVERITY.index
        self.assertLess(rank("desync"), rank("peer_lost"))
        self.assertLess(rank("peer_lost"), rank("offline"))
        self.assertLess(rank("offline"), rank("mismatch"))
        self.assertLess(rank("peer"), rank("playing"))
        self.assertLess(rank("playing"), rank("check_passed"))
        self.assertLess(rank("waiting"), rank("checking"))   # the wait comes after the hashing lines and must show

    def test_helper_texts_the_marks_rely_on_are_still_printed(self):
        helper = (ROOT / "tools" / "net_play.py").read_text(encoding="utf-8")
        preflight = (ROOT / "tools" / "net_preflight.py").read_text(encoding="utf-8")
        for text in ("Hashing your game files", "UDP check:", "MATCH:", "UDP OK:", "udp_timeout:", "udp_bind_failed:",
                     "build_mismatch:", "DIFFERENT ", "Peer build:"):
            self.assertIn(text, preflight, text)
        for text in ("Build id:", "Build identity check failed", "Starting the game.", "Game exit code:"):
            self.assertIn(text, helper, text)

    def test_the_helpers_own_live_lines_map_to_the_states(self):
        import sys
        sys.path.insert(0, str(ROOT / "tools"))
        self.addCleanup(sys.path.remove, str(ROOT / "tools"))
        spec = importlib.util.spec_from_file_location("net_play_for_launcher_tests", ROOT / "tools" / "net_play.py")
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)
        event = lambda game_line: helper.net_log_event(game_line)[1]
        played = PREAMBLE + PEER + PASSED + [event("[   12.500] connected (host), peer 127.0.0.1:47741")]
        self.assertEqual("playing", core.online_state(played))
        self.assertEqual("ended", core.online_state(played + ["net_sync: in sync (120 checks).", EXIT]))
        self.assertEqual("ended", core.online_state(played + [helper.sync_verdict("missing dir")[1], EXIT]))
        for game_line, want in (("[  130.0] cannot connect (no_peer) within 120 s", "offline"),
                                ("cannot connect (auto_vs_mismatch)", "offline"),
                                ("cannot connect (build_mismatch)", "offline"),
                                ("peer lost (peer_quit)", "peer_lost"),
                                ("peer lost (peer_timeout) for 20 s", "peer_lost"),
                                ("DESYNC at frame 4410", "desync")):
            with self.subTest(game_line=game_line):
                self.assertEqual(want, core.online_state(played + [event(game_line), EXIT]))
        self.assertEqual("desync", core.online_state(played + [
            "net_sync: not in sync (3 of 120 checks differ). Close both games and send us the logs of both PCs.", EXIT]))

    def test_log_file_and_record(self):
        import tempfile
        tmp = tempfile.mkdtemp(prefix="t4online_")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        path = os.path.join(tmp, "last_run.log")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(PREAMBLE + PEER + PASSED + ["net_no_session: no_peer: x", EXIT]) + "\n")
        self.assertEqual("offline", core.online_log_state(path))
        self.assertEqual("starting", core.online_log_state(os.path.join(tmp, "missing.log")))


class OnlineRecordTests(unittest.TestCase):
    prepare = OnlineLifecycleTests.prepare

    def test_failed_online_run_is_a_connection_result_not_a_crash(self):
        run, _, _, spawn = self.prepare()
        spawn.return_value.wait.return_value = 1
        run.start()
        with patch.object(core, "online_log_state", return_value="timeout"):
            record = run.wait()
        self.assertFalse(record["ok"])
        self.assertIs(False, record["crash"])
        self.assertEqual("timeout", record["online_state"])
        self.assertIn("timeout", record["note"])

    def test_a_game_that_died_online_is_a_crash(self):
        for state in ("playing", "ended", "check_passed"):
            run, _, _, spawn = self.prepare()
            spawn.return_value.wait.return_value = 0xC0000005
            run.start()
            with self.subTest(state=state), patch.object(core, "online_log_state", return_value=state):
                record = run.wait()
                self.assertIs(True, record["crash"])
                self.assertIn("0xC0000005", record["note"])
        self.assertFalse(core.online_crashed("ended", 0))
        self.assertFalse(core.online_crashed("playing", 0xC0000005, stopped=True))
        for state in ("timeout", "mismatch", "peer_lost", "starting", "checking", "waiting"):
            self.assertFalse(core.online_crashed(state, 1), state)

    def test_the_run_knows_its_port(self):
        with patch.object(core, "find_runtime", return_value=("selected runner", "selected")), \
                patch.object(core, "online_command", return_value=["python", "-Port", "47741", "-Join", "x"]):
            self.assertEqual(47741, core.OnlineRun({}, "join").port)

    def test_clean_run_carries_its_state(self):
        run, _, _, spawn = self.prepare()
        spawn.return_value.wait.return_value = 0
        run.start()
        with patch.object(core, "online_log_state", return_value="ended"):
            record = run.wait()
        self.assertTrue(record["ok"])
        self.assertEqual("ended", record["online_state"])


class VersionInfoTests(unittest.TestCase):
    def test_release_version_and_build_id(self):
        import json
        import tempfile
        tmp = tempfile.mkdtemp(prefix="t4ver_")
        self.addCleanup(__import__("shutil").rmtree, tmp, True)
        exe_dir = os.path.join(tmp, "deps", "ps2recomp", "out", "runtime", "ps2xRuntime")
        os.makedirs(exe_dir)
        exe = os.path.join(exe_dir, "ps2EntryRunner.exe")
        open(exe, "wb").close()
        with open(os.path.join(exe_dir, "t4net_build.json"), "w", encoding="utf-8") as f:
            json.dump({"id": "769d3510450ea3f1", "net": 1}, f)
        with open(os.path.join(tmp, "release.json"), "w", encoding="utf-8") as f:
            json.dump({"version": "0.1.6-beta"}, f)
        with patch.object(core, "ROOT", tmp), patch.object(core, "find_runtime", return_value=(exe, "build tree")):
            self.assertEqual({"version": "0.1.6-beta", "build_id": "769d3510450ea3f1"}, core.version_info())
        with patch.object(core, "ROOT", os.path.join(tmp, "none")), \
                patch.object(core, "find_runtime", return_value=(None, "not built")):
            self.assertEqual({"version": "source checkout", "build_id": ""}, core.version_info({}))
        with patch.object(core, "find_runtime", side_effect=OSError("synthetic")):
            self.assertEqual("", core.version_info()["build_id"])


class LocalAddressTests(unittest.TestCase):
    def test_route_address_first_then_host_addresses_without_loopback_link_local_or_duplicates(self):
        from unittest.mock import MagicMock
        route = MagicMock()
        route.getsockname.return_value = ("192.168.1.20", 0)
        infos = [(0, 0, 0, "", (ip, 0)) for ip in ("192.168.1.20", "127.0.0.1", "169.254.3.4", "100.64.0.9", "0.0.0.0", "junk")]
        with patch.object(core.socket, "socket", return_value=route), \
                patch.object(core.socket, "getaddrinfo", return_value=infos), \
                patch.object(core.socket, "gethostname", return_value="pc"):
            self.assertEqual(["192.168.1.20", "100.64.0.9"], core.local_ipv4_addresses())
        route.connect.assert_called_once_with(("192.0.2.1", 9))
        route.close.assert_called_once()

    def test_no_network_gives_an_empty_list(self):
        with patch.object(core.socket, "socket", side_effect=OSError("no adapter")), \
                patch.object(core.socket, "getaddrinfo", side_effect=OSError("no name")):
            self.assertEqual([], core.local_ipv4_addresses())


if __name__ == "__main__":
    unittest.main()
