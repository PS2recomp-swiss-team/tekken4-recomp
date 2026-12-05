"""Tests for tools/direct_pair_check.py: log readers, verdicts, refusals and the commands it builds (no game, no
socket of the game, no window)."""
import importlib.util
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
spec = importlib.util.spec_from_file_location("direct_pair_check", os.path.join(HERE, "direct_pair_check.py"))
dpc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dpc)

HELPER_OK = """Build id: 769d3510450ea3f1
host: build 769d3510450ea3f1, diagnostics=1, logs: D:\\night-1205\\t4\\run\\t8\\T4\\logs\\net\\play_host_20261205_030000_123
Both PCs must run this command now. Waiting for matching build/compiler/ISO and a two-way UDP reply.
UDP check: host, host port 47741. Start the other PC now; waiting up to 90 seconds.
MATCH: build id, C++ compiler, ISO hash and protocol settings agree.
UDP OK: both PCs exchanged and acknowledged packets on the host game port.
Starting the game. Close its window when done; then collect the logs on both PCs.
NETSUMMARY final live 6300 logical 6300: delay 1; hashes compared 209 mismatches 0; packets out 1 in 1
Game exit code: 0. Logs: D:\\night-1205\\t4\\run\\t8\\T4\\logs\\net\\play_host_20261205_030000_123
"""
HELPER_BAD = """join: build 769d3510450ea3f1, diagnostics=1, logs: D:\\x\\play_join_1
DIFFERENT iso_sha256: local=aa; peer=bb
udp_timeout: no answer from 127.0.0.1:47741
"""
NET_HOST = """[   0.002] netplay host on 127.0.0.1:47741, build 769d3510450ea3f1, protocol v5, input delay setting auto
[   0.570] peer 127.0.0.1:61751 says hello
[   0.630] connected (host, P1), peer 127.0.0.1:61751, session 6b59a609, seed 6b59a609
[   2.000] NETDIAG local=120 remote=118 ack=117 lead=1
[  60.000] NETDIAG local=3610 remote=3608 ack=3600 lead=1
[ 114.928] NETEND at frame 6300
[ 115.095] match ended at frame 6310: P2 won 0-2
[ 116.000] peer lost (peer_quit): the opponent left (its game was closed)
"""
NET_JOIN_FAIL = """[   0.002] netplay join on 127.0.0.1:0
[ 120.000] cannot connect (no_peer): no answer from the opponent's game within 120 s
"""


def rb_log(frames, change=None, final=(209, 0), autovs="select", fight=True, desync=0):
    lines = ["NETSCENE f=1 scene=0 type=0 requested=0 flow=0 phase=0"]
    if autovs:
        lines.append("NETAUTO_VS %s f=1181 scene=7 type=3 host_presses=9" % autovs)
    if fight:
        lines.append("NETSCENE f=2549 scene=4 type=3 requested=14 flow=1 phase=0")
    for f in frames:
        h = "%016x" % (f * 7 + (1 if change == f else 0))
        lines.append("NETHASH f=%d h=%s ram=%s iop=%016x cyc=%d" % (f, h, h, f, f * 100))
    lines += ["NETDESYNC f=90 local=1 peer=2"] * desync
    lines.append("NETSUMMARY wall frames 600 logical 600: rollbacks 1")
    if final:
        lines.append("NETSUMMARY final live 6300 logical 6300: delay 1; hashes compared %d mismatches %d; packets" % final)
        lines.append("NETEND f=6300")
    return "\n".join(lines) + "\n"


def side(helper=HELPER_OK, net=NET_HOST, rb=None):
    return {"helper": dpc.helper_facts(helper), "net": dpc.net_facts(net), "rb": dpc.rb_facts(rb or rb_log(range(30, 301, 30)))}


class ReaderTests(unittest.TestCase):
    def test_helper_facts(self):
        h = dpc.helper_facts(HELPER_OK)
        self.assertTrue(h["match"] and h["udp_ok"] and h["starting"])
        self.assertTrue(h["run_dir"].endswith("play_host_20261205_030000_123"))
        self.assertEqual(h["build"], "769d3510450ea3f1")
        self.assertEqual(h["game_exit"], 0)
        bad = dpc.helper_facts(HELPER_BAD)
        self.assertFalse(bad["match"] or bad["udp_ok"])
        self.assertEqual(bad["different"], ["DIFFERENT iso_sha256: local=aa; peer=bb"])
        self.assertEqual(len(bad["failure_lines"]), 1)
        self.assertIsNone(bad["game_exit"])
        self.assertFalse(dpc.helper_facts("")["match"])

    def test_helper_net_lines(self):
        h = dpc.helper_facts("net_connected: host, P1\nnet_peer_lost: peer_quit: the other player closed the game\n")
        self.assertTrue(h["peer_lost_line"])
        self.assertEqual(len(h["net_lines"]), 2)

    def test_net_facts(self):
        n = dpc.net_facts(NET_HOST)
        self.assertTrue(n["connected"])
        self.assertEqual(n["local_frame"], 3610)
        self.assertEqual(n["netend"], 6300)
        self.assertEqual(n["peer_lost"], ["peer_quit"])
        self.assertEqual(n["match_end"], (6310, "P2 won 0-2"))
        f = dpc.net_facts(NET_JOIN_FAIL)
        self.assertFalse(f["connected"])
        self.assertEqual(f["cannot_connect"], ["no_peer"])
        self.assertIsNone(f["netend"])
        empty = dpc.net_facts("")
        self.assertFalse(empty["connected"])
        self.assertEqual(empty["local_frame"], 0)

    def test_net_desync_line(self):
        n = dpc.net_facts("[ 5.0] DESYNC at frame 930: local state hash 1, peer 2\n")
        self.assertEqual(len(n["desync_lines"]), 1)

    def test_rb_facts(self):
        r = dpc.rb_facts(rb_log([30, 60, 90], desync=2))
        self.assertEqual(sorted(r["hashes"]), [30, 60, 90])
        self.assertEqual(r["netdesync"], 2)
        self.assertEqual(r["final"], ("NETSUMMARY final", 209, 0))
        self.assertEqual(r["autovs"], ("select", 1181))
        self.assertEqual(r["fight_scene"], 2549)
        self.assertTrue(r["netend"])
        r = dpc.rb_facts(rb_log([30], final=None, autovs="timeout", fight=False))
        self.assertIsNone(r["final"])
        self.assertEqual(r["autovs"], ("timeout", 1181))
        self.assertIsNone(r["fight_scene"])
        self.assertFalse(r["netend"])
        # a fight scene of another game type (story, arcade) is not the VS fight
        self.assertIsNone(dpc.rb_facts("NETSCENE f=9 scene=4 type=1 requested=14\n")["fight_scene"])

    def test_compare_hashes(self):
        a = dpc.rb_facts(rb_log([30, 60, 90, 120]))["hashes"]
        b = dpc.rb_facts(rb_log([60, 90, 120, 150], change=90))["hashes"]
        self.assertEqual(dpc.compare_hashes(a, b), (3, [90]))
        self.assertEqual(dpc.compare_hashes(a, {}), (0, []))

    def test_read_text_missing(self):
        self.assertEqual(dpc.read_text(os.path.join(tempfile.gettempdir(), "no-such-dir-dpc", "net.log")), "")


class VerdictTests(unittest.TestCase):
    closed = {"host": "window", "join": "window"}

    def test_a_pass(self):
        v = dpc.verdict_a({"host": side(), "join": side()}, self.closed)
        self.assertTrue(v["ok"], v["reasons"])
        self.assertEqual(v["hash_frames"], 10)

    def test_a_fails(self):
        cases = {
            "no MATCH": side(helper=HELPER_BAD),
            "no 'connected ('": side(net=NET_JOIN_FAIL),
            "VS character select": side(rb=rb_log(range(30, 301, 30), autovs="timeout")),
            "NETDESYNC": side(rb=rb_log(range(30, 301, 30), desync=1)),
            "NETHASH differs": side(rb=rb_log(range(30, 301, 30), change=120)),
        }
        for words, join in cases.items():
            v = dpc.verdict_a({"host": side(), "join": join}, self.closed)
            self.assertFalse(v["ok"], words)
            self.assertTrue(any(words in r for r in v["reasons"]), (words, v["reasons"]))
        v = dpc.verdict_a({"host": side(), "join": side()}, {"host": "window", "join": "killed after 60 s without exit"})
        self.assertFalse(v["ok"])
        v = dpc.verdict_a({"host": side(rb=rb_log([])), "join": side(rb=rb_log([]))}, self.closed)
        self.assertIn("no common NETHASH frame to compare", v["reasons"])

    def test_a_never_passes_on_silence(self):
        empty = {"helper": dpc.helper_facts(""), "net": dpc.net_facts(""), "rb": dpc.rb_facts("")}
        v = dpc.verdict_a({"host": empty, "join": empty}, self.closed)
        self.assertFalse(v["ok"])

    def test_b(self):
        both = {"host": side(), "join": side()}
        self.assertTrue(dpc.verdict_b(both, self.closed, 0)["ok"])
        self.assertFalse(dpc.verdict_b(both, self.closed, 1)["ok"])
        self.assertFalse(dpc.verdict_b(both, self.closed, None)["ok"])
        for rb, words in ((rb_log(range(30, 301, 30), final=(0, 0)), "hashes compared 0"),
                          (rb_log(range(30, 301, 30), final=(209, 2)), "mismatches 2"),
                          (rb_log(range(30, 301, 30), final=None), "no 'NETSUMMARY final'"),
                          (rb_log(range(30, 301, 30), fight=False), "shows no fight")):
            v = dpc.verdict_b({"host": side(), "join": side(rb=rb)}, self.closed, 0)
            self.assertFalse(v["ok"])
            self.assertTrue(any(words in r for r in v["reasons"]), (words, v["reasons"]))
        v = dpc.verdict_b({"host": side(), "join": side(net=NET_HOST.replace("NETEND", "nothing"))}, self.closed, 0)
        self.assertTrue(any("no NETEND" in r for r in v["reasons"]))

    def test_c(self):
        both = {"host": side(), "join": side(rb=rb_log(range(30, 211, 30), final=None))}
        v = dpc.verdict_c(both, self.closed, 3610, True, [], True)
        self.assertFalse(v["ok"])            # the fake helper output has no net_peer_lost: line
        self.assertTrue(any("net_peer_lost:" in r for r in v["reasons"]))
        v = dpc.verdict_c(both, self.closed, 3610, False, [], True)
        self.assertTrue(v["ok"], v["reasons"])
        host_quit = side(helper=HELPER_OK + "net_peer_lost: peer_quit: the other player closed the game\n")
        v = dpc.verdict_c({"host": host_quit, "join": both["join"]}, self.closed, 3610, True, [], True)
        self.assertTrue(v["ok"], v["reasons"])
        fails = (
            (dict(fight_frame=0), "did not reach the frame"),
            (dict(leftovers=["host game pid 5"]), "still running"),
            (dict(port_free=False), "still in use"),
            (dict(closes={"host": "window", "join": "killed by the tool"}), "joiner was not ended"),
        )
        for change, words in fails:
            args = dict(side_facts=both, closes=self.closed, fight_frame=3610, peer_quit_line_expected=False,
                        leftovers=[], port_free=True)
            args.update(change)
            v = dpc.verdict_c(**args)
            self.assertFalse(v["ok"], words)
            self.assertTrue(any(words in r for r in v["reasons"]), (words, v["reasons"]))
        timeout_host = side(net=NET_HOST.replace("peer_quit", "peer_timeout"))
        v = dpc.verdict_c({"host": timeout_host, "join": both["join"]}, self.closed, 3610, False, [], True)
        self.assertTrue(any("peer_quit" in r for r in v["reasons"]))


class RefusalTests(unittest.TestCase):
    def args(self, **kw):
        a = dpc.parse_args(["--t4", kw.get("t4", r"D:\night-1205\t4\run\t8\T4"), "--port", str(kw.get("port", 47741)),
                            "--out", kw.get("out", r"D:\night-1205\t4\run\t8\no-such-out-dpc-test"),
                            "--phases", kw.get("phases", "A,B"), "--iso", kw.get("iso", __file__)])
        return a

    def test_inside(self):
        self.assertTrue(dpc.inside(r"D:\night-1205\t4\run\t8\T4", dpc.T4_ROOTS))
        self.assertTrue(dpc.inside(r"d:\NIGHT-1205\t4", dpc.T4_ROOTS))
        self.assertFalse(dpc.inside(r"D:\night-1205\t4x", dpc.T4_ROOTS))
        self.assertFalse(dpc.inside(r"D:\night-1205\t4\..\or\repo", dpc.T4_ROOTS))
        self.assertFalse(dpc.inside(r"C:\Users\someone\Desktop\T4", dpc.T4_ROOTS))
        self.assertTrue(dpc.inside(r"C:\T5DROnline\build\coordination\night-1205\t4\gates\G4\x", dpc.OUT_ROOTS))

    def test_refusals(self):
        self.assertTrue(any("outside" in p for p in dpc.problems(self.args(t4=r"D:\t4-night\w018\gate019\t4e2e\T4built"))))
        self.assertTrue(any("outside" in p for p in dpc.problems(self.args(out=r"C:\Users\someone\Desktop\out"))))
        self.assertTrue(any("exists" in p for p in dpc.problems(self.args(out=r"D:\night-1205\t4"))))
        for port in (7400, 7460, 47731, 80):
            self.assertTrue(any("port" in p for p in dpc.problems(self.args(port=port))), port)
        self.assertTrue(any("--phases" in p for p in dpc.problems(self.args(phases="A,X"))))
        self.assertTrue(any("disc image" in p for p in dpc.problems(self.args(iso=r"D:\no\such.iso"))))

    def test_main_refuses_before_starting(self):
        out = r"D:\night-1205\t4\run\t8\no-such-out-dpc-test-main"
        code = dpc.main(["--t4", r"C:\Windows", "--port", "47741", "--out", out, "--iso", __file__])
        self.assertEqual(code, 2)
        self.assertFalse(os.path.exists(out))


class FakeCore(types.SimpleNamespace):
    def online_command(self, s, role, peer="", port=7400, rounds=None):
        cmd = [r"C:\Other\python.exe", "-I", "-u", "net_play.py", "-Port", str(port), "-Delay", "auto", "-Sound", "1"]
        return cmd + (["-Host"] if role == "host" else ["-Join", peer])

    def game_env(self, s, exe=None):
        return {"SYSTEMROOT": "C:\\Windows", "TEKKEN4_SOUND": "1", "PS2X_DEBUG_PANEL": "0"}

    def find_runtime(self, s=None):
        return r"X:\ps2EntryRunner.exe", "build tree"


class CommandTests(unittest.TestCase):
    def phase(self, name, intro=None):
        tmp = tempfile.mkdtemp(prefix="dpc_test_")
        t4 = os.path.join(tmp, "T4")
        os.makedirs(os.path.join(t4, "python"))
        open(os.path.join(t4, "python", "python.exe"), "wb").close()
        a = types.SimpleNamespace(t4=t4, out=os.path.join(tmp, "out"), port=47742, end=6300, end_c=12000,
                                  intro_early=intro)
        return dpc.Phase(a, FakeCore(), {}, name, lambda text: None), t4

    def test_a_is_the_launcher_command(self):
        p, t4 = self.phase("A")
        host, join = p.command("host"), p.command("join")
        self.assertEqual(host[0], os.path.join(t4, "python", "python.exe"))   # the folder's own interpreter
        self.assertEqual(host[1:], FakeCore().online_command({}, "host", "", 47742)[1:])
        self.assertEqual(join[-2:], ["-Join", "127.0.0.1"])
        self.assertNotIn("-UseInheritedProfile", host + join)
        env = p.environment("host")
        for k, v in dpc.MUTE_ENV.items():
            self.assertEqual(env[k], v)
        self.assertFalse([k for k in env if k.startswith("TEKKEN4_RB_") or k in ("TEKKEN4_NET_END", "TEKKEN4_RAND_SEED")])
        self.assertTrue(env["APPDATA"].startswith(p.folder))
        self.assertNotIn("TEKKEN4_INTRO_EARLY", env)

    def test_b_and_c_add_the_test_profile(self):
        for name, end in (("B", "6300"), ("C", "12000")):
            p, _ = self.phase(name)
            self.assertEqual(p.command("join")[-1], "-UseInheritedProfile")
            env = p.environment("join")
            self.assertEqual(env["TEKKEN4_NET_END"], end)
            self.assertEqual(env["TEKKEN4_NET_LOCALPAD"], "0")
            self.assertEqual(env["TEKKEN4_RB_FUZZ2"], "2700")
            self.assertEqual(env["TEKKEN4_NET_MAXPRED"], "8")
            self.assertEqual(env["TEKKEN4_NET_BIND"], "127.0.0.1")
            self.assertIn("2080:Left", env["TEKKEN4_RB_INPUT2"])

    def test_intro_early_one_side(self):
        p, _ = self.phase("A", intro="host")
        self.assertEqual(p.environment("host")["TEKKEN4_INTRO_EARLY"], "1")
        self.assertNotIn("TEKKEN4_INTRO_EARLY", p.environment("join"))

    def test_script_matches_net_smooth_pair(self):
        text = dpc.read_text(os.path.join(HERE, "net_smooth_pair.py"))
        for key in ("TEKKEN4_RB_INPUT", "TEKKEN4_RB_FUZZ", "TEKKEN4_RB_FUZZ2"):
            self.assertIn('"%s": "%s"' % (key, dpc.SCRIPT_ENV[key]), text)

    def test_profile_matches_net_play(self):
        text = dpc.read_text(os.path.join(HERE, "net_play.py"))
        self.assertIn("STRICT_HELLO DELAY_MATCH COST_PROFILE HASH_PROFILE SIM_SAFE_WAIT REFRESH_RC", text)
        self.assertIn('TEKKEN4_NET_MAXPRED="8"', text)

    def test_load_core_by_path(self):
        tmp = tempfile.mkdtemp(prefix="dpc_core_")
        os.makedirs(os.path.join(tmp, "launcher"))
        with open(os.path.join(tmp, "launcher", "t4core.py"), "w") as f:
            f.write("X = 7\n")
        core = dpc.load_core(tmp)
        self.assertEqual(core.X, 7)
        self.assertNotIn(core.__name__, ("t4core",))


class WaitTests(unittest.TestCase):
    class FakeSide:
        def __init__(self, alive):
            self.alive = alive

        def helper_alive(self):
            return self.alive

    def phase(self, host_alive, join_alive):
        p = dpc.Phase(types.SimpleNamespace(out=tempfile.gettempdir()), None, {}, "C", lambda text: None)
        p.sides = [self.FakeSide(host_alive), self.FakeSide(join_alive)]
        return p

    def test_a_side_that_left_on_purpose_does_not_end_the_wait(self):
        p = self.phase(True, False)
        calls = []

        def ready():
            calls.append(1)
            return len(calls) >= 2
        self.assertTrue(p.wait_for("host notices", ready, 5, need=[p.sides[0]]))
        self.assertEqual(len(calls), 2)

    def test_a_helper_that_ended_ends_the_wait(self):
        p = self.phase(True, False)
        self.assertFalse(p.wait_for("both", lambda: False, 5))


class ProcessHelperTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows only")
    def test_process_list_has_this_process(self):
        self.assertTrue(any(pid == os.getpid() for pid, _, _ in dpc.processes()))
        self.assertTrue(dpc.pid_alive(os.getpid()))
        self.assertTrue(dpc.image_path(os.getpid()).lower().endswith(".exe"))

    def test_port_free(self):
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.bind(("127.0.0.1", 0))
        try:
            self.assertFalse(dpc.port_free(s.getsockname()[1]))
        finally:
            s.close()


if __name__ == "__main__":
    unittest.main()
