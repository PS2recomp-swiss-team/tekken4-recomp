"""Source-level checks: TEKKEN4_INTRO_EARLY is ignored online, like TEKKEN4_PROGRESSIVE.

A peer with the intro switch and one without would boot differently, so the runtime drops the switch when TEKKEN4_NET
is set and says so once in the log.
"""
import re
import unittest
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "runtime" / "tekken4_overrides.cpp").read_text(encoding="utf-8-sig")


def intro_block():
    match = re.search(r'if \(const char \*early = std::getenv\("TEKKEN4_INTRO_EARLY"\); early && \*early\)\s*\n'
                      r'(\s*)\{\n(.*?)\n\1\}', SRC, re.S)
    assert match, "TEKKEN4_INTRO_EARLY block not found"
    return match.group(2)


class IntroGuardSource(unittest.TestCase):
    def test_switch_is_read_once(self):
        self.assertEqual(SRC.count('std::getenv("TEKKEN4_INTRO_EARLY")'), 1)

    def test_online_check_comes_before_the_switch_takes_effect(self):
        body = intro_block()
        net = body.find('std::getenv("TEKKEN4_NET")')
        guard = body.find("net && *net")
        reset = body.find("drop = 0u;")
        assign = body.find("g_introDrop = drop;")
        self.assertTrue(0 <= net < guard < reset < assign, body)
        # g_introDrop is set in exactly one place in the block, after the guard.
        self.assertEqual(len(re.findall(r"\bg_introDrop\s*=[^=]", body)), 1)

    def test_one_log_line_when_ignored(self):
        body = intro_block()
        guarded = re.search(r"if \(drop != 0u && net && \*net\)\s*\{(.*?)\}", body, re.S)
        self.assertIsNotNone(guarded, body)
        self.assertEqual(guarded.group(1).count("RUNTIME_LOG("), 1)
        self.assertIn("TEKKEN4_INTRO_EARLY ignored online", guarded.group(1))

    def test_progressive_guard_is_the_same_kind(self):
        self.assertIn("if (progressive && *progressive && !(net && *net))", SRC)

    def test_offline_behaviour_unchanged(self):
        body = intro_block()
        self.assertIn("n == 1 ? kIntroLeadDropPictures : (n >= 2 && n <= 90 ? static_cast<uint32_t>(n) : 0u)", body)
        self.assertIn("if (g_introDrop != 0u)", body)


if __name__ == "__main__":
    unittest.main()
