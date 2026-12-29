"""Keep player hardware guidance honest; synthetic text checks, no game or network.

python -B -m unittest discover -s tools -p test_fight_speed_wording.py -v
"""
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parent.parent
GUIDANCE = (
    "README.md", "docs/PLAYER_README.md", "docs/KNOWN_ISSUES.md", "START_HIER.txt", "docs/PERF.md",
)


def plain_text(name):
    text = (ROOT / name).read_text(encoding="utf-8").replace("**", "")
    return re.sub(r"\s+", " ", text).lower()


class FightSpeedWordingTests(unittest.TestCase):
    def test_measured_evidence_is_identified_as_stand_ins(self):
        for name in GUIDANCE:
            with self.subTest(file=name):
                text = plain_text(name)
                self.assertIn("stand-ins", text)
                self.assertIn("real old pc", text)

    def test_old_four_core_warning_names_the_heavy_stages(self):
        warning = (r"4-core processor from about 2012-2014 can drop below 60 fps on "
                   r"heavy stages \(mall, arena, building\)")
        for name in GUIDANCE:
            with self.subTest(file=name):
                self.assertRegex(plain_text(name), warning)

    def test_safer_choice_is_explicitly_an_estimate(self):
        choice = (r"estimate[^.]{0,100}6 cores from about 2018, or "
                  r"4 cores from about 2016 with a high clock")
        for name in GUIDANCE:
            with self.subTest(file=name):
                self.assertRegex(plain_text(name), choice)

    def test_unmeasured_2012_guarantee_is_not_repeated(self):
        sources = (*GUIDANCE, "launcher/t4core.py", "launcher/t4_launcher.pyw")
        for name in sources:
            with self.subTest(file=name):
                text = plain_text(name)
                self.assertNotIn("4 cores / 4 threads of about 2012 or newer", text)
                self.assertNotIn("for a steady 60 fps in fights: a 4-core", text)
                self.assertNotIn("4 needed for 60 in fights", text)

    def test_requirements_table_labels_estimates(self):
        text = plain_text("README.md")
        self.assertIn("safer choice for 60 fps in fights (estimate)", text)
        self.assertIn("estimate, not a measured minimum:", text)

    def test_log_guide_distinguishes_game_speed_and_repeated_pictures(self):
        text = plain_text("docs/FIGHT_SPEED_LOG.md")
        self.assertIn("no environment variable", text)
        self.assertIn("59.94 fps", text)
        self.assertIn("including repeated pictures", text)
        self.assertIn("do not measure gpu hardware use", text)
        self.assertIn("empty_tail=1", text)

    def test_packaged_readme_names_report_button_and_previous_log(self):
        text = plain_text("docs/PLAYER_README.md")
        self.assertIn("report a problem...", text)
        self.assertIn("save report lets you review the zip first", text)      # the button's name in the launcher
        self.assertNotIn("save problem report", text)
        self.assertIn("logs\\launcher\\previous_run.log", text)
        self.assertIn("likely limit is a hint", text)


if __name__ == "__main__":
    unittest.main()
