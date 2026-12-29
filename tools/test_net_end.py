"""Builds tools/net_end_test.cpp with the real runtime/tekken4_net.cpp (MSVC) and closes games:
a closed game's process ends at once with its whole log written, the other game hears of it at once, and an exit step
that hangs is cut off. Found with two real games (0.1.7): the closed game stayed alive without a window, both launchers
reported a lost connection and the ranked match did not count.
    python -I tools/test_net_end.py     (skips when no Visual Studio C++ compiler is installed)"""
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from test_rematch_question import vcvars  # noqa: E402

LINES = ["f=%d" % f for f in range(2, 92)] + ["the last line"]


def free_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class NetEndTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        bat = vcvars()
        if not bat:
            raise unittest.SkipTest("no MSVC")
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        tmp = cls.temp.name
        cls.exe = os.path.join(tmp, "net_end_test.exe")
        script = os.path.join(tmp, "build.cmd")
        with open(script, "w", encoding="ascii") as f:
            f.write("@echo off\n")
            f.write('call "%s" >nul || exit /b 1\n' % bat)
            f.write('cl /nologo /std:c++20 /EHsc /MD /O1 /D_CRT_SECURE_NO_WARNINGS "%s" "%s" /Fe"%s" /Fo"%s\\\\" '
                    '/link ws2_32.lib winmm.lib user32.lib\n'
                    % (os.path.join(HERE, "net_end_test.cpp"), os.path.join(HERE, "..", "runtime", "tekken4_net.cpp"),
                       cls.exe, tmp))
        build = subprocess.run(["cmd", "/c", script], capture_output=True, text=True, errors="replace", cwd=tmp)
        if build.returncode:
            raise AssertionError(build.stdout + build.stderr)

    def path(self, name):
        return os.path.join(self.temp.name, name)

    def close(self, args, limit):
        """Starts a game that closes itself; the seconds from "closing" to the end of its process."""
        proc = subprocess.Popen([self.exe, *args], stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(proc.stdout.readline().strip(), "closing")
            start = time.monotonic()
            try:
                code = proc.wait(limit)
            except subprocess.TimeoutExpired:
                self.fail("the closed game still runs after %s s" % limit)
            self.assertEqual(code, 0)
            return time.monotonic() - start
        finally:
            proc.kill()
            proc.wait()
            proc.stdout.close()

    def check_log(self, name):
        with open(self.path(name), "rb") as f:
            data = f.read()
        self.assertNotIn(b"\0", data, "the end mark is not part of the log")
        self.assertEqual(data.decode("ascii").split("\r\n"), LINES + [""])

    def test_the_log_writer_does_not_hold_the_end(self):
        # "idle": the writer waits in ReadFile for more, and nothing comes any more
        for mode in ("idle", "log", "idle", "log"):
            with self.subTest(mode):
                self.assertLess(self.close([mode, self.path(mode)], 8), 1.5)
                self.check_log(mode)

    def pair(self, mode, limit):
        port = str(free_port())
        host = subprocess.Popen([self.exe, "host", port, self.path(mode + "-host.net")], stdout=subprocess.PIPE, text=True)
        try:
            took = self.close([mode, port, self.path(mode + ".log"), self.path(mode + ".net")], limit)
            said = host.communicate(timeout=25)[0].strip()
        finally:
            host.kill()
            host.wait()
            host.stdout.close()
        self.assertEqual(host.returncode, 0, said)
        lost = re.fullmatch(r"lost peer_quit after (\d+) ms", said)
        self.assertIsNotNone(lost, said)
        self.assertLess(int(lost.group(1)), 1500)        # 300 ms of them are the pause before the end
        with open(self.path(mode + ".net"), encoding="utf-8") as f:
            net = f.read()
        self.assertRegex(net, r"goodbye: the last packet from the opponent came \d+ ms ago")
        self.assertNotIn("peer lost", net)
        self.check_log(mode + ".log")
        return took

    def test_a_closed_game_ends_and_the_opponent_hears_it_at_once(self):
        self.assertLess(self.pair("close", 8), 1.5)

    def test_an_exit_step_that_hangs_is_cut_off(self):
        took = self.pair("hang", 20)
        self.assertGreater(took, 5)
        self.assertLess(took, 14)


if __name__ == "__main__":
    unittest.main()
