"""Builds and runs tools/rematch_question_test.cpp (runtime/tekken4_rematch.h: the rematch question's rule, and the
per-match result files of runtime/tekken4_online_result.h) with MSVC.
    python -I tools/test_rematch_question.py     (skips when no Visual Studio C++ compiler is installed)"""
import json
import os
import subprocess
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
VSWHERE = os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
                       "Microsoft Visual Studio", "Installer", "vswhere.exe")


def vcvars():
    if not os.path.exists(VSWHERE):
        return None
    out = subprocess.run([VSWHERE, "-latest", "-products", "*", "-requires",
                          "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-property", "installationPath"],
                         capture_output=True, text=True).stdout.strip()
    bat = os.path.join(out, "VC", "Auxiliary", "Build", "vcvars64.bat") if out else ""
    return bat if bat and os.path.exists(bat) else None


class RematchQuestionTest(unittest.TestCase):
    def test_rule_and_result_files(self):
        bat = vcvars()
        if not bat:
            self.skipTest("no MSVC")
        with tempfile.TemporaryDirectory() as tmp:
            exe = os.path.join(tmp, "rematch_question_test.exe")
            src = os.path.join(HERE, "rematch_question_test.cpp")
            script = os.path.join(tmp, "build.cmd")
            with open(script, "w", encoding="ascii") as f:
                f.write("@echo off\n")
                f.write('call "%s" >nul || exit /b 1\n' % bat)
                f.write('cl /nologo /std:c++17 /EHsc /W4 /WX /O1 /D_CRT_SECURE_NO_WARNINGS "%s" /Fe"%s" /Fo"%s"\n'
                        % (src, exe, os.path.join(tmp, "rematch_question_test.obj")))
            build = subprocess.run(["cmd", "/c", script], capture_output=True, text=True, cwd=tmp)
            self.assertEqual(build.returncode, 0, build.stdout + build.stderr)
            out = os.path.join(tmp, "files")
            os.makedirs(out)
            run = subprocess.run([exe, out], capture_output=True, text=True)
            self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
            self.assertIn("all passed", run.stdout)
            # The window closed right after the last round, before the hashes were compared: the winner keeps the win.
            for how, proven, winner, score in (("decided", True, 1, [1, 3]), ("open", False, None, None)):
                end = subprocess.run([exe, out, how], capture_output=True, text=True, timeout=30)
                self.assertEqual(end.returncode, 0, end.stdout + end.stderr)
                with open(os.path.join(out, "closed.json"), encoding="utf-8") as f:
                    data = json.load(f)
                self.assertEqual((data["match"], data["match_result_proven"], data["winner"], data["score"]),
                                 ("closed", proven, winner, score), how)
                self.assertEqual((data["reporting_finished"], data["reason"]), (True, "process_exit"), how)


if __name__ == "__main__":
    unittest.main()
