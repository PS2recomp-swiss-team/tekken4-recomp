"""Player texts, live net.log lines, the sync verdict and the optional auto_vs identity field of the online helper.

Fake files and a fake socket only: no network, no game process.
python -B -m unittest discover -s tools -p test_net_play_texts.py -v
"""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import net_play
import net_preflight as net
import player_common


ROOT = Path(__file__).resolve().parent.parent
SOURCES = (ROOT / "tools/net_play.py", ROOT / "tools/net_preflight.py")
IDENTITY = dict(schema=1, build_id="0123456789abcdef", compiler="Clang 21.1.0", iso_sha256="a" * 64,
                elf_sha1="b" * 40, net="7", strict_hello="0", delay_match="0")
# The launcher (launcher/t4core.py online_state) and OpenRecomp-FGC read these; they must stay exactly as they are.
CONTRACT = ("UDP check:", "Build id:", "Peer build:", "Hashing your game files", "MATCH:", "UDP OK:", "DIFFERENT ",
            "build_mismatch:", "udp_timeout:", "udp_bind_failed:", "invalid_bind:", "invalid_local_port:",
            "invalid_peer:", "invalid_identity:", "Build identity check failed", "Starting the game.",
            "Game exit code:")
BANNED = ("Sunday beta", "Sunday test", "TEST_ONLINE_DE", "MSVC", "build_game.ps1", "test zip",
          "regenerate", "t4_buildid.py")


def run_quiet(function, *args, **kwargs):
    with redirect_stdout(io.StringIO()) as output:
        try:
            result = function(*args, **kwargs)
        except ValueError as ex:
            result = ex
    return result, output.getvalue()


class FakeSocket:
    def __init__(self, peer=None, silent=False, bind_fails=False):
        self.peer, self.silent, self.bind_fails = peer or IDENTITY, silent, bind_fails
        self.sent, self.closed = [], False

    def setsockopt(self, *args):
        pass

    def bind(self, endpoint):
        if self.bind_fails:
            raise OSError("in use")
        self.endpoint = endpoint

    def sendto(self, raw, endpoint):
        self.sent.append(raw)

    def recvfrom(self, size):
        echo = json.loads(self.sent[-1])["nonce"] if self.sent else ""
        return net.encode_packet("f" * 32, echo, bool(echo), self.peer), ("127.0.0.1", 7400)

    def close(self):
        self.closed = True


def probe(root, local=IDENTITY, env=None, **socket_args):
    udp = FakeSocket(**socket_args)
    timer = iter(n / 10 for n in range(1000))
    with patch.object(net.socket, "socket", return_value=udp), \
            patch.object(net.select, "select", return_value=([] if udp.silent else [udp], [], [])), \
            patch.object(net.time, "monotonic", side_effect=lambda: next(timer)):
        result, output = run_quiet(net.preflight, False, "127.0.0.1", 7400, local, 5, root / "report.json", env or {})
    return result, output, player_common.read_json(root / "report.json")


def game_files(root):
    disc = root / "game" / "disc"
    (disc / "TEKKEN").mkdir(parents=True)
    (disc / "IRX").mkdir()
    (disc / "SLUS_203.28").write_bytes(b"synthetic ELF")
    (disc / "TEKKEN" / "DATA.BIN").write_bytes(b"synthetic DATA.BIN")
    (disc / "IRX" / "IOPRP243.IMG").write_bytes(b"synthetic IRX")
    stamp = root / "stamp.json"
    player_common.write_json(stamp, dict(id=IDENTITY["build_id"], elf=IDENTITY["elf_sha1"], net=7,
                                         toolchain=["CXX_ID=Clang", "CXX_VERSION=21.1.0"]))
    iso = root / "own.iso"
    iso.write_bytes(b"synthetic ISO")
    return stamp, iso


class PlayerTextTests(unittest.TestCase):
    def test_banned_phrases_are_gone(self):
        for path in SOURCES:
            text = path.read_text(encoding="utf-8")
            for phrase in BANNED:
                with self.subTest(file=path.name, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_contract_substrings_are_still_in_the_sources(self):
        text = "".join(path.read_text(encoding="utf-8") for path in SOURCES)
        for mark in CONTRACT:
            with self.subTest(mark=mark):
                self.assertIn(mark, text)

    def test_check_produces_the_contract_lines(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _, output, report = probe(root)
            self.assertEqual(report["status"], "ok")
            for mark in ("UDP check:", "Peer build:", "MATCH:", "UDP OK:"):
                self.assertIn(mark, output)
            error, output, report = probe(root, peer=dict(IDENTITY, build_id="f" * 16))
            self.assertIn("DIFFERENT build_id", output)
            self.assertIn("same Tekken 4 version", output)
            self.assertRegex(str(error), r"^build_mismatch:")
            error, _, report = probe(root, silent=True)
            self.assertRegex(str(error), r"^udp_timeout:")
            self.assertIn("UDP port 7400", str(error))
            error, _, report = probe(root, bind_fails=True)
            self.assertRegex(str(error), r"^udp_bind_failed:")
            self.assertEqual(report["reason"], "udp_bind_failed")
            for env, reason in (({"TEKKEN4_NET_BIND": "::1"}, "invalid_bind:"),
                                ({"TEKKEN4_NET_PORT": "70000"}, "invalid_local_port:")):
                error, _, _ = probe(root, env=env)
                self.assertTrue(str(error).startswith(reason), error)
        with self.assertRaisesRegex(ValueError, r"^invalid_peer:"):
            net.resolve_peer("::1")
        with self.assertRaisesRegex(ValueError, r"^invalid_identity:"):
            net.identity({})

    def test_every_remedy_is_a_plain_player_text(self):
        for name, remedy in net.REMEDIES.items():
            with self.subTest(name=name):
                for phrase in BANNED:
                    self.assertNotIn(phrase, remedy)
        self.assertIn("same Tekken 4 version", net.REMEDIES["build_id"])
        self.assertIn("SLUS-20328", net.REMEDIES["iso_sha256"])

    def test_identity_line_and_hashing_line(self):
        with tempfile.TemporaryDirectory() as temp:
            stamp, iso = game_files(Path(temp))
            result, output = run_quiet(net.new_identity, stamp, iso, {}, root=Path(temp))
        self.assertIn("Hashing your game files", output)
        self.assertNotIn("MSVC", output)
        self.assertNotIn("auto_vs", result)


class FollowerTests(unittest.TestCase):
    GAME_LINES = [
        "[   0.001] netplay host on 0.0.0.0:7400, build 0123456789abcdef, protocol v9, input delay setting auto",
        "[   5.002] waiting for the opponent's game to answer (5s)...",
        "[   6.100] connected (host, P1), peer 192.0.2.4:51000, session 0000abcd, seed 12345678",
        "[  61.000] DESYNC at frame 3600: local state hash 0000000000000001, peer 0000000000000002",
        "[  61.500] DESYNC at frame 3630: local state hash 0000000000000003, peer 0000000000000004",
        "[  90.000] peer lost (peer_quit): the opponent left (its game was closed)",
        "[  90.100] peer lost (peer_timeout): nothing from the opponent's game for 20 s",
    ]

    def follow(self, folder, lines, chunks=1):
        out = []
        follower = NetLogFollowerProbe(folder, out)
        data = "".join(line + "\r\n" for line in lines).encode()
        step = max(1, len(data) // chunks)
        with (folder / "net.log").open("wb") as stream:
            for start in range(0, len(data), step):
                stream.write(data[start:start + step])
                stream.flush()
                follower.poll()
        follower.finish()
        return out, follower

    def test_the_four_game_lines_are_printed_once_each_in_order(self):
        with tempfile.TemporaryDirectory() as temp:
            for chunks in (1, 7, 50):
                with self.subTest(chunks=chunks):
                    folder = Path(temp) / str(chunks)
                    folder.mkdir()
                    out, _ = self.follow(folder, self.GAME_LINES, chunks)
                    self.assertEqual([line.split(":")[0] for line in out], ["net_connected", "net_desync", "net_peer_lost"])
                    self.assertIn("host, P1", out[0])
                    self.assertIn("frame 3600", out[1])
                    self.assertTrue(out[2].startswith("net_peer_lost: peer_quit: The other player closed the game."))

    def test_no_session_reasons_have_plain_texts(self):
        cases = {"no_peer": ("did not answer in 120 seconds", "'Start at VS character select'",
                             "Windows Firewall allows the game (ps2EntryRunner.exe) on the host"),
                 "build_mismatch": ("same Tekken 4 version",),
                 "auto_vs_mismatch": ("'Start at VS character select' must be the same on both PCs",),
                 "something_new": ("could not connect",)}
        for reason, needles in cases.items():
            with self.subTest(reason=reason):
                line = f"[ 120.000] cannot connect ({reason}): no answer from the opponent's game within 120 s"
                kind, text = net_play.net_log_event(line)
                self.assertEqual(kind, "no_session")
                self.assertTrue(text.startswith(f"net_no_session: {reason}: "), text)
                for needle in needles:
                    self.assertIn(needle, text)
                self.assertIn("runs offline", text)

    def test_peer_lost_reasons_have_plain_texts(self):
        for reason, needle in (("peer_quit", "closed the game"), ("peer_timeout", "for 20 seconds"),
                               ("peer_restarted", "was restarted"), ("other", "was lost")):
            with self.subTest(reason=reason):
                kind, text = net_play.net_log_event(f"[  9.000] peer lost ({reason}): nothing from the opponent's game for 20 s")
                self.assertEqual(kind, "peer_lost")
                self.assertTrue(text.startswith(f"net_peer_lost: {reason}: "))
                self.assertIn(needle, text)

    def test_other_lines_are_ignored(self):
        for line in ("[ 1.0] waiting for the opponent's game to answer (5s)...", "NETSUMMARY live 600",
                     "[ 2.0] the opponent's game was restarted before the match began (x); connecting to the new one",
                     "[ 3.0] peer 192.0.2.4:1 says hello", ""):
            self.assertIsNone(net_play.net_log_event(line))

    def test_missing_file_never_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            out = []
            follower = net_play.NetLogFollower(Path(temp) / "net.log", out.append, interval=0.01).start()
            time.sleep(0.05)
            started = time.monotonic()
            follower.finish()
            self.assertLess(time.monotonic() - started, 2.5)
            self.assertFalse(follower.thread.is_alive())
            self.assertEqual(out, [])

    def test_thread_follows_a_file_that_appears_late(self):
        with tempfile.TemporaryDirectory() as temp:
            out = []
            follower = net_play.NetLogFollower(Path(temp) / "net.log", out.append, interval=0.01).start()
            time.sleep(0.05)
            (Path(temp) / "net.log").write_bytes(b"[ 1.000] connected (join, P2), peer 127.0.0.1:47741, session 1, seed 2\r\n")
            deadline = time.monotonic() + 5
            while not out and time.monotonic() < deadline:
                time.sleep(0.01)
            follower.finish()
            self.assertEqual(len(out), 1)
            self.assertTrue(out[0].startswith("net_connected: "))
            self.assertIn("join, P2", out[0])

    def test_a_stale_log_from_an_earlier_start_is_not_read(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp) / "net.log"
            log.write_bytes(b"[ 9.000] peer lost (peer_quit): old\r\n")
            out = []
            follower = net_play.NetLogFollower(log, out.append)
            follower.poll()
            follower.finish()
            self.assertEqual(out, [])
            follower = net_play.NetLogFollower(log, out.append)
            time.sleep(0.02)
            log.write_bytes(b"[ 1.000] connected (host, P1), peer 127.0.0.1:1, session 1, seed 2\n")
            follower.finish()
            self.assertEqual(len(out), 1)
            self.assertTrue(out[0].startswith("net_connected:"))

    def test_last_line_without_newline_is_read_at_finish(self):
        with tempfile.TemporaryDirectory() as temp:
            out = []
            follower = net_play.NetLogFollower(Path(temp) / "net.log", out.append)
            (Path(temp) / "net.log").write_bytes(b"[ 1.000] cannot connect (no_peer): no answer from the opponent's game within 120 s")
            follower.poll()
            self.assertEqual(out, [])
            follower.finish()
            self.assertEqual(len(out), 1)
            self.assertTrue(out[0].startswith("net_no_session: no_peer: "))


class NetLogFollowerProbe(net_play.NetLogFollower):
    """The follower without its thread: the test calls poll() itself."""

    def __init__(self, folder, out):
        super().__init__(folder / "net.log", out.append)


class VerdictTests(unittest.TestCase):
    SUMMARY = ("NETSUMMARY live {n} logical {n}: fps window 59.9 run 59.9; rollbacks 3 resim frames 9; delay 1; "
               "hashes compared {c} mismatches {m}; packets out 1 in 1")

    def verdict(self, net_log=None, rb=None):
        with tempfile.TemporaryDirectory() as temp:
            if net_log is not None:
                (Path(temp) / "net.log").write_text("\n".join(net_log) + "\n")
            if rb is not None:
                (Path(temp) / "rb_frames.log").write_text("\n".join(rb) + "\n")
            return net_play.sync_verdict(temp)

    def test_cases(self):
        good = self.SUMMARY.format(n=600, c=20, m=0)
        cases = [
            ("no files", None, None, None, "no sync summary"),
            ("good summary", [], [good], True, "in sync (20 checks)"),
            ("the last summary counts", [], [good, self.SUMMARY.format(n=1200, c=40, m=0)], True, "in sync (40 checks)"),
            ("nothing compared", [], [self.SUMMARY.format(n=600, c=0, m=0)], None, "no sync summary"),
            ("mismatches in the summary", [], [good, self.SUMMARY.format(n=1200, c=40, m=2)], False, "not in sync"),
            ("NETDESYNC line", [], [good, "NETDESYNC f=3600 local=1 peer=2"], False, "not in sync"),
            ("DESYNC in net.log", ["[ 61.000] DESYNC at frame 3600: local state hash 1, peer 2"], [good], False, "not in sync"),
            ("rollback test summary has no hash field", [], ["NETSUMMARY wall frames 600 logical 600: rollbacks 2"], None,
             "no sync summary"),
            ("no error is not a verdict", ["[ 1.0] connected (host, P1), peer x, session 1, seed 2"], ["NETHASH f=30 h=1"],
             None, "no sync summary"),
        ]
        for name, net_log, rb, expected, text in cases:
            with self.subTest(case=name):
                state, line = self.verdict(net_log, rb)
                self.assertIs(state, expected)
                self.assertTrue(line.startswith("net_sync: "), line)
                self.assertIn(text, line)
                if expected is not True:
                    self.assertFalse(line.startswith("net_sync: in sync"), line)


class RunTests(unittest.TestCase):
    """net_play.run with a fake game process that writes the logs a real game writes."""

    def run_helper(self, net_lines, rb_lines, flags=()):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            exe_dir = root / "source/out/runtime/ps2xRuntime"
            exe_dir.mkdir(parents=True)
            (exe_dir / "ps2EntryRunner.exe").touch()
            elf = root / "game/disc/SLUS_203.28"
            elf.parent.mkdir(parents=True)
            elf.write_text("synthetic ELF fixture")
            iso = root / "own.iso"
            iso.write_text("synthetic ISO fixture")
            run_dir = root / "run"
            a = net_play.parser().parse_args(["-Host", "-Src", str(root / "source"), "-Iso", str(iso),
                                              "-RunDir", str(run_dir), *flags])
            local = dict(IDENTITY, elf_sha1=player_common.digest(elf))
            seen = {}

            def identity(stamp, iso_path, env):
                seen["auto_vs"] = env.get("TEKKEN4_NET_AUTO_VS")
                return local

            def game(*args, **kwargs):
                cwd = Path(kwargs["cwd"])
                (cwd / "net.log").write_text("".join(line + "\n" for line in net_lines))
                (cwd / "rb_frames.log").write_text("".join(line + "\n" for line in rb_lines))
                return type("Process", (), {"wait": lambda self: 0})()

            with patch.object(net_play, "new_identity", side_effect=identity), \
                    patch.object(net_play, "preflight", return_value=None), \
                    patch.object(net_play.subprocess, "Popen", side_effect=game), \
                    redirect_stdout(io.StringIO()) as output:
                code = net_play.run(a, root)
            self.assertEqual(code, 0)
            return output.getvalue().splitlines(), seen

    def test_live_lines_verdict_and_exit_code_last(self):
        lines, seen = self.run_helper(
            ["[ 6.0] connected (host, P1), peer 127.0.0.1:47741, session 1, seed 2",
             "[ 90.0] peer lost (peer_quit): the opponent left (its game was closed)"],
            [VerdictTests.SUMMARY.format(n=600, c=20, m=0)])
        self.assertEqual(seen["auto_vs"], "1")
        self.assertIn("Starting the game.", "\n".join(lines))
        self.assertTrue(any(line.startswith("Build id: ") for line in lines))
        marks = [line for line in lines if line.startswith(("net_", "Game exit code:"))]
        self.assertEqual([line.split(":")[0] for line in marks],
                         ["net_connected", "net_peer_lost", "net_sync", "Game exit code"])
        self.assertIn("in sync (20 checks)", marks[2])
        self.assertTrue(lines[-1].startswith("Game exit code: 0."))

    def test_a_desync_only_in_rb_frames_still_prints_net_desync_once(self):
        lines, _ = self.run_helper(["[ 6.0] connected (join, P2), peer 127.0.0.1:47741, session 1, seed 2"],
                                   ["NETDESYNC f=3600 local=1 peer=2"])
        self.assertEqual(sum(line.startswith("net_desync:") for line in lines), 1)
        self.assertIn("not in sync", lines[-2])
        self.assertTrue(lines[-1].startswith("Game exit code:"))
        lines, _ = self.run_helper(["[ 61.0] DESYNC at frame 3600: local state hash 1, peer 2"],
                                   ["NETDESYNC f=3600 local=1 peer=2"])
        self.assertEqual(sum(line.startswith("net_desync:") for line in lines), 1)

    def test_no_logs_gives_no_sync_summary(self):
        lines, seen = self.run_helper([], [], ["-NoAutoVs"])
        self.assertEqual(seen["auto_vs"], "0")
        self.assertIn("no sync summary", lines[-2])
        self.assertTrue(lines[-1].startswith("Game exit code:"))

    def test_failed_identity_keeps_its_contract_line(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            exe_dir = root / "source/out/runtime/ps2xRuntime"
            exe_dir.mkdir(parents=True)
            (exe_dir / "ps2EntryRunner.exe").touch()
            elf = root / "game/disc/SLUS_203.28"
            elf.parent.mkdir(parents=True)
            elf.write_text("x")
            a = net_play.parser().parse_args(["-Host", "-Src", str(root / "source"), "-Iso", str(root / "missing.iso"),
                                              "-RunDir", str(root / "run")])
            with patch.object(net_play, "new_identity", side_effect=ValueError("invalid_identity: test")), \
                    redirect_stdout(io.StringIO()) as output, self.assertRaisesRegex(ValueError, "invalid_identity"):
                net_play.run(a, root)
            self.assertIn("Build identity check failed: invalid_identity: test", output.getvalue())
            self.assertIn("BUILD GAME", output.getvalue())


class AutoVsTests(unittest.TestCase):
    def test_identity_keeps_the_field_only_when_present(self):
        self.assertEqual(net.identity(IDENTITY), IDENTITY)
        self.assertNotIn("auto_vs", net.identity(IDENTITY))
        self.assertEqual(net.identity(dict(IDENTITY, auto_vs="0"))["auto_vs"], "0")
        self.assertEqual(net.identity(dict(IDENTITY, auto_vs=1))["auto_vs"], "1")
        for bad in ("2", "", True, None, "yes"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "auto_vs"):
                net.identity(dict(IDENTITY, auto_vs=bad))

    def test_new_identity_takes_the_profile_value(self):
        with tempfile.TemporaryDirectory() as temp:
            stamp, iso = game_files(Path(temp))
            for env, expected in (({"TEKKEN4_NET_AUTO_VS": "1"}, "1"), ({"TEKKEN4_NET_AUTO_VS": "0"}, "0"),
                                  ({"TEKKEN4_NET_AUTO_VS": "anything"}, "1"), ({}, None)):
                with self.subTest(env=env):
                    result, _ = run_quiet(net.new_identity, stamp, iso, env, root=Path(temp))
                    self.assertEqual(result.get("auto_vs"), expected)

    def test_compare_same_different_and_missing(self):
        cases = [("same", dict(IDENTITY, auto_vs="1"), dict(IDENTITY, auto_vs="1"), []),
                 ("same off", dict(IDENTITY, auto_vs="0"), dict(IDENTITY, auto_vs="0"), []),
                 ("different", dict(IDENTITY, auto_vs="1"), dict(IDENTITY, auto_vs="0"), ["auto_vs"]),
                 ("peer missing = default on", dict(IDENTITY, auto_vs="1"), IDENTITY, []),
                 ("peer missing, local off", dict(IDENTITY, auto_vs="0"), IDENTITY, ["auto_vs"]),
                 ("both missing", IDENTITY, IDENTITY, []),
                 ("local missing, peer off", IDENTITY, dict(IDENTITY, auto_vs="0"), ["auto_vs"])]
        for name, local, peer, expected in cases:
            with self.subTest(case=name):
                result, output = run_quiet(net.compare_identity, local, peer)
                self.assertEqual(result, expected)
                if expected:
                    self.assertIn("DIFFERENT auto_vs", output)
                    self.assertIn("The box 'Start at VS character select' must be the same on both PCs.", output)
                else:
                    self.assertNotIn("auto_vs", output)
        result, _ = run_quiet(net.compare_identity, IDENTITY, dict(IDENTITY, compiler="Clang 22", auto_vs="0"))
        self.assertEqual(result, ["compiler", "auto_vs"])

    def test_wire_keeps_the_field_and_a_check_with_a_different_box_fails(self):
        decoded = net.decode_packet(net.encode_packet("d" * 32, "", False, dict(IDENTITY, auto_vs="0")))
        self.assertEqual(decoded["identity"]["auto_vs"], "0")
        with tempfile.TemporaryDirectory() as temp:
            error, output, report = probe(Path(temp), local=dict(IDENTITY, auto_vs="1"), peer=dict(IDENTITY, auto_vs="0"))
            self.assertRegex(str(error), r"^build_mismatch:")
            self.assertEqual(report["mismatch_fields"], ["auto_vs"])
            self.assertIn("DIFFERENT auto_vs", output)
            _, output, report = probe(Path(temp), local=dict(IDENTITY, auto_vs="1"), peer=IDENTITY)
            self.assertEqual(report["status"], "ok")
            self.assertNotIn("DIFFERENT", output)


if __name__ == "__main__":
    unittest.main()
