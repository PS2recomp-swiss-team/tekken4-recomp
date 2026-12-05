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
        self.assertEqual(len(re.findall(r"std::at_quick_exit\(\[\]\s*\{\s*bye\(\);\s*\}\);", NET)), 1)
        # still registered with atexit for any path that ends through exit()
        self.assertEqual(len(re.findall(r"std::atexit\(\[\]\s*\{\s*bye\(\);\s*\}\);", NET)), 1)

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

    def test_a_dropped_close_click_is_named(self):
        # direct_pair_check: a WM_CLOSE is sometimes not taken (up to 5 in one run on 0.1.6-beta); players click again
        for rel in self.TEXTS:
            text = re.sub(r"\s+", " ", (ROOT / rel).read_text(encoding="utf-8-sig")).replace('" "', "")
            with self.subTest(rel):
                self.assertRegex(text, r"click (its|it) (X )?again", rel)


if __name__ == "__main__":
    unittest.main()
