"""Source-level checks: closing the game window sends the netplay's goodbye (PKT_BYE) to the other game.

The runner's main() ended with std::_Exit(0), which skips atexit handlers, so the goodbye that tekken4_net.cpp
registered with std::atexit never ran and the other game waited 20 s for a timeout. Patch 99o makes the normal end
std::quick_exit(0) on Windows, and tekken4_net.cpp registers the goodbye with std::at_quick_exit as well. The proof
in a running pair is phase C of tools/direct_pair_check.py ("peer lost (peer_quit)" on the host).
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NET = (ROOT / "runtime" / "tekken4_net.cpp").read_text(encoding="utf-8-sig")


def main_cpp_hunks():
    """The added lines of every patch hunk on ps2xRuntime/src/main.cpp, in series order."""
    out = []
    for patch in sorted((ROOT / "patches").glob("*.patch")):  # the order build_game.py's fork step uses
        text = patch.read_text(encoding="utf-8", errors="replace")
        for part in re.split(r"(?m)^diff --git ", text)[1:]:
            if part.startswith("a/ps2xRuntime/src/main.cpp "):
                added = [line[1:] for line in part.splitlines() if line.startswith("+") and not line.startswith("+++")]
                removed = [line[1:] for line in part.splitlines() if line.startswith("-") and not line.startswith("---")]
                out.append((patch.name, added, removed))
    return out


class NetGoodbyeSource(unittest.TestCase):
    def test_normal_end_runs_quick_exit_handlers_on_windows(self):
        hunks = [h for h in main_cpp_hunks() if any("std::quick_exit(0);" in line for line in h[1])]
        self.assertEqual(len(hunks), 1, "exactly one patch must turn main()'s normal end into std::quick_exit(0)")
        name, added, removed = hunks[0]
        self.assertEqual(removed, [], name + " must only add lines (the _Exit stays for other platforms)")
        text = "\n".join(added)
        self.assertLess(text.find("#if defined(_WIN32)"), text.find("std::quick_exit(0);"), name)
        self.assertLess(text.find("std::quick_exit(0);"), text.find("#else"), name)
        self.assertNotIn("std::exit(", text, name + ": a full exit would run static destructors")

    def test_goodbye_registered_for_quick_exit(self):
        self.assertEqual(NET.count("std::at_quick_exit(closedByPlayer);"), 1)
        # the guard first (nothing may hold the end of a closed game for ever), then the goodbye
        body = re.search(r"\n        void closedByPlayer\(\)\n        \{(.*?)\n        \}\n", NET.replace("\r\n", "\n"), re.S).group(1)
        self.assertLess(body.index("CreateThread(nullptr, 0, endGuard"), body.index("bye();"))
        # still registered with atexit for any path that ends through exit()
        self.assertEqual(len(re.findall(r"std::atexit\(\[\]\s*\{\s*bye\(\);\s*\}\);", NET)), 1)

    def test_goodbye_carries_the_tag_of_a_lobby_match(self):
        # Every lobby match is keyed: the receiver drops a packet without the SipHash tag, and until 0.1.6 the goodbye
        # had none, so the other game still waited 20 s (found with two real games through the lobby, 0.1.7).
        body = re.search(r"\n    void bye\(\)\n    \{(.*?)\n    \}\n", NET.replace("\r\n", "\n"), re.S).group(1)
        self.assertRegex(body, r"if \(s\.keyed\)[^\n]*\n\s*\{\s*const uint64_t tag = siphash24\(s\.key, buf, sizeof h\);"
                               r"\s*std::memcpy\(buf \+ n, &tag, kTag\);\s*n \+= kTag;")
        self.assertEqual(re.findall(r"sendWire\(([^)]*)\)", body), ["buf, n, s.peer"])

    def test_goodbye_says_how_long_the_opponent_was_silent(self):
        # The launcher's rule for a closed game that stood still (match_driver.RE_SILENT) reads this very line.
        body = re.search(r"\n    void bye\(\)\n    \{(.*?)\n    \}\n", NET.replace("\r\n", "\n"), re.S).group(1)
        line = re.search(r'if \(!s\.lost\)\s*note\("([^"]*)",\s*static_cast<unsigned long long>\(nowMs\(\) - s\.lastRxMs\)\);',
                         body)
        self.assertIsNotNone(line)
        driver = (ROOT / "online" / "t4lobby" / "match_driver.py").read_text(encoding="utf-8")
        rule = re.search(r'RE_SILENT = re\.compile\(r"(.*)"\)', driver).group(1)
        self.assertEqual(re.search(rule, line.group(1).replace("%llu", "8400")).group(1), "8400")
        # ... and for how long this game had stood still (the opponent's game hangs, its connection answers: RE_STOOD)
        line = re.search(r'if \(!s\.lost && s\.waitSinceMs\)\s*note\("([^"]*)",\s*'
                         r'static_cast<unsigned long long>\(nowMs\(\) - s\.waitSinceMs\)\);', body)
        rule = re.search(r'RE_STOOD = re\.compile\(r"(.*)"\)', driver).group(1)
        self.assertEqual(re.search(rule, line.group(1).replace("%llu", "25000")).group(1), "25000")

    def test_a_closed_window_does_not_wait_for_the_opponent(self):
        # The window's thread waits for the game thread, and that one stood in waitRemote() for up to 20 s (120 s in the
        # handshake) when the opponent's game was gone. tools/test_net_end.py runs these waits; this is the wiring.
        code = re.sub(r"//[^\n]*", "", NET)
        self.assertNotRegex(code, r"\brx\.wait\(")                # no wait without a limit
        self.assertEqual(code.count("closing(s)"), 2)             # waitUntil(), waitRemote()
        source = (ROOT / "runtime" / "tekken4_rollback_overrides.cpp").read_text(encoding="utf-8-sig").replace("\r\n", "\n")
        self.assertIn("bool npClosing() { return g_runtime && g_runtime->isStopRequested(); }", source)
        start = source.index("if (!t4net::start(c))")
        self.assertLess(source.index("c.closing = npClosing;"), start)
        # A frame without the opponent's input is not played, and no failed handshake is reported.
        self.assertRegex(source, r"if \(rc < need && !t4net::peerLost\(\)\)\n\s*return;")
        handshake = source[source.index("void npHandshake()"):]
        self.assertLess(handshake.index("if (npClosing())"), handshake.index('npFinishResult("handshake_failed"'))
        # Exit steps run in reverse order: goodbye, log, match result, and last the pad threads (a device call can take
        # seconds, and the guard that starts with the goodbye must not cut off the result).
        steps = ["(void)ps2_host_pad::rawRaylibOnly();", "tekken4_online_result::configure(-1);",
                 'g_log = t4net::openAsyncLog("rb_frames.log");', "!npConfigure(runtime)"]
        self.assertEqual(sorted(steps, key=source.index), steps)

    def test_result_and_log_are_written_when_the_window_is_closed(self):
        # quick_exit skips atexit handlers: the winner who closes right after the last round would have no result.
        result = (ROOT / "runtime" / "tekken4_online_result.h").read_text(encoding="utf-8-sig")
        self.assertIn("std::atexit(atExit) != 0 || std::at_quick_exit(atExit) != 0", result)
        self.assertRegex(NET.replace("\r\n", "\n"),
                         r"std::atexit\(asyncLogExit\);\n\s*std::at_quick_exit\(asyncLogExit\);")
        # How the process really ends: tools/test_net_end.py. These two calls can hold it for ever or for long.
        code = re.sub(r"//[^\n]*", "", NET)
        self.assertNotIn("PeekNamedPipe", code)
        self.assertNotIn("FlushFileBuffers", code)

    def test_session_ends_after_the_last_received_input(self):
        # The goodbye arrives at once: a match the last received inputs decide must still be reported.
        source = (ROOT / "runtime" / "tekken4_rollback_overrides.cpp").read_text(encoding="utf-8-sig")
        self.assertRegex(source.replace("\r\n", "\n"),
                         r'if \(t4net::peerLost\(\) && rc <= f\)\n\s*npFinishResult\("peer_lost", f, t4net::lostReason\(\)\);')

    def test_goodbye_only_after_a_working_setup(self):
        # both registrations sit right before setup's final "return true", so a failed setup registers nothing
        tail = re.search(r"std::atexit\(\[\]\s*\{\s*bye\(\);\s*\}\);(.*?)return true;", NET, re.S)
        self.assertIsNotNone(tail)
        self.assertIn("std::at_quick_exit", tail.group(1))


class LeaveTexts(unittest.TestCase):
    """The player texts promise 'notices at once' for a closed window: true only while the goodbye above is wired.
    Without patch 99o they must say about 20 seconds instead (the peer's timeout)."""
    TEXTS = ("launcher/t4_launcher.pyw", "docs/PLAYER_README.md", "docs/KNOWN_ISSUES.md")

    def test_notices_at_once_only_with_the_goodbye_wired(self):
        wired = any("std::quick_exit(0);" in line for _, added, _ in main_cpp_hunks() for line in added) \
            and "std::at_quick_exit" in NET
        for rel in self.TEXTS:
            text = re.sub(r"\s+", " ", (ROOT / rel).read_text(encoding="utf-8-sig")).replace('" "', "")
            with self.subTest(rel):
                self.assertEqual("the other game notices at once" in text, wired, rel)
                self.assertIn("about 20 seconds", text, rel)        # Stop session / kill / crash: the timeout

    def test_one_click_on_the_x_is_enough(self):
        # 0.1.6-beta lost clicks (up to 5 in one run of direct_pair_check): raylib clears the window's close request at
        # the next PollInputEvents(), and only the second poll of a frame was followed by a question. Patch 99za asks
        # after every poll. A later patch that polls or asks again must keep it that way.
        patches = sorted((ROOT / "patches").glob("*.patch"))
        first = [p.name for p in patches].index("99za-ps2xRuntime-window-close-request-kept.patch")
        lines = patches[first].read_text(encoding="utf-8").splitlines()
        poll = lines.index("             PollInputEvents();")
        self.assertEqual(lines[poll + 1], "+            closeRequested();")
        self.assertEqual(sum(line.strip("+ ") == "if (closeRequested())" for line in lines if line.startswith("+")), 3)
        self.assertEqual(sum("WindowShouldClose()" in line for line in lines if line.startswith("+")), 1)
        # a minimised window: raylib's poll waits until it is back, so WM_CLOSE brings it back first (patch 99zb)
        added = [line[1:].strip() for line in patches[first + 1].read_text(encoding="utf-8").splitlines() if line.startswith("+")]
        shown = added.index("if (msg == WM_CLOSE && IsIconic(hwnd))")
        self.assertEqual(added[shown + 1], "ShowWindow(hwnd, SW_SHOWNOACTIVATE);")
        for later in patches[first + 1:]:
            for line in later.read_text(encoding="utf-8", errors="replace").splitlines():
                if line.startswith("+"):
                    self.assertNotRegex(line, r"PollInputEvents\(\)|WindowShouldClose\(\)|EndDrawing\(\)", later.name)
        for rel in self.TEXTS:
            text = re.sub(r"\s+", " ", (ROOT / rel).read_text(encoding="utf-8-sig")).replace('" "', "")
            with self.subTest(rel):
                self.assertNotRegex(text, r"click (its|it) (X )?again", rel)


if __name__ == "__main__":
    unittest.main()
