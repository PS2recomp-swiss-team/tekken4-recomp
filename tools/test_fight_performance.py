"""Fight-speed parser, lifecycle and private report contents; no game or network."""
import importlib.util
import io
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile


ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


core = load("fight_test_core", ROOT / "launcher/t4core.py")
report = load("fight_test_report", ROOT / "launcher/t4_report.py")
sys.path.insert(0, str(ROOT / "tools"))
import net_play


def window(seconds=30, frames=1564, event="interval", fight=1, limit="EE", **changes):
    fields = dict(event=event, fight=fight, seconds=seconds, frames=frames, game_fps=52.13,
                  game_speed=87, present_fps=59.94, over20_pct=20.1, over33_pct=1.2,
                  max_ms=48.2, stage="Mall", mode="offline", limit=limit)
    fields.update(changes)
    return "[fight-perf] " + " ".join("%s=%s" % pair for pair in fields.items()) + " | game speed 87 %\n"


class ParserTests(unittest.TestCase):
    def test_fight_windows_weight_by_duration_and_use_disjoint_end_tail(self):
        measured = core.fight_performance([window(), window(seconds=10, frames=500, event="end"),
                                           window(seconds=20, frames=1199, fight=2, limit="none")])
        self.assertEqual(measured["frames"], 3263)
        self.assertEqual(measured["seconds"], 60)
        self.assertEqual(measured["game_speed"], 91)
        self.assertEqual(measured["limit"], "EE")
        self.assertEqual(measured["windows"], 3)

    def test_full_speed_does_not_claim_a_bottleneck(self):
        measured = core.fight_performance([window(seconds=10, frames=599, limit="EE")])
        self.assertEqual(measured["game_speed"], 100)
        self.assertEqual(core.fight_performance_sentence(measured), "Fights ran at 100 % speed.")

    def test_boot_menu_and_online_session_averages_are_not_fight_speed(self):
        lines = ["main loop frame 1000: 87 fps", "NETSUMMARY frames 6000 fps 60", "session game speed 40 %"]
        self.assertIsNone(core.fight_performance(lines))
        self.assertEqual(core.fight_performance_sentence(None), "Fight speed was not recorded in this run.")

    def test_malformed_partial_and_nonfinite_records_do_not_make_a_measurement(self):
        for line in ("[fight-perf] event=end seconds=30 frames=1564", window(seconds="nan"),
                     window(seconds="inf"), window(seconds=0), window(frames=-1),
                     window(game_speed="NaN"), window(over20_pct=101), window(over33_pct=90),
                     window(event="start"), window() + "x" * 16384,
                     window(frames=10 ** 300, seconds=1e-300), window(seconds=1e-300),
                     window(frames=10 ** 300)):
            with self.subTest(line=line[:100]):
                self.assertIsNone(core.fight_performance([line]))

    def test_plain_sentences_name_only_the_measured_limit(self):
        for limit, clause in (("EE", "processor work was the likely limit"), ("VU1", "processor work was the likely limit"),
                              ("GS", "processor work was the likely limit"), ("GL", "graphics rendering was the likely limit"),
                              ("unknown", "no local performance limit was clear")):
            measured = core.fight_performance([window(limit=limit, mode="online")])
            self.assertEqual(core.fight_performance_sentence(measured), "Fights ran at 87 %% speed; %s." % clause)

    def test_a_brief_known_limit_does_not_override_mostly_unclear_windows(self):
        measured = core.fight_performance([window(limit="mixed"), window(limit="unknown"),
                                           window(seconds=1, frames=50, limit="EE")])
        self.assertEqual(measured["limit"], "unknown")

    def test_actual_empty_tail_end_marker_does_not_duplicate_the_previous_interval(self):
        # Emitted when a fight ends exactly on the 30-second report boundary.
        marker = "[fight-perf] event=end fight=1 seconds=0 frames=0 stage=Mall mode=VS empty_tail=1\n"
        measured = core.fight_performance([window(ee_mcyc="18.901", vu1_mcyc="10.442",
                                                  gs_mcyc="2.101", gl_mcyc="8.789",
                                                  limit_source="thread_cycles"), marker])
        self.assertEqual(measured["frames"], 1564)
        self.assertEqual(measured["seconds"], 30)
        self.assertEqual(measured["windows"], 1)
        self.assertIsNone(core.fight_performance([marker]))

    def test_corrupt_huge_durations_cannot_overflow_the_aggregate(self):
        measured = core.fight_performance([window(seconds=1e308), window(seconds=1e308)])
        self.assertEqual(measured["windows"], 1)
        self.assertEqual(measured["game_speed"], 0)

    def test_different_cpu_parts_together_can_explain_the_slow_windows(self):
        measured = core.fight_performance([window(limit="EE"), window(limit="VU1"),
                                           window(seconds=10, frames=500, limit="GL")])
        self.assertIn(measured["limit"], ("EE", "VU1"))


class FilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="t4_fight_test_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.logs = self.tmp / "logs/launcher"
        self.logs.mkdir(parents=True)
        self.last = self.logs / "last_run.log"

    def test_log_rotation_keeps_exactly_one_previous_run(self):
        self.last.write_text("first run", encoding="utf-8")
        with patch.object(core, "LAST_RUN_LOG", str(self.last)):
            with core.open_run_log() as output:
                output.write(b"second run")
            self.assertEqual((self.logs / "previous_run.log").read_text(), "first run")
            with core.open_run_log() as output:
                output.write(b"third run")
        self.assertEqual((self.logs / "previous_run.log").read_text(), "second run")
        self.assertEqual(self.last.read_text(), "third run")

    def test_wait_record_has_fight_sentence_after_log_closes(self):
        self.last.write_text(window(), encoding="utf-8")
        with patch.object(core, "find_runtime", return_value=("fake", "test")), \
                patch.object(core, "LAST_RUN_LOG", str(self.last)):
            run = core.GameRun({})
            run.proc = Mock()
            run.proc.wait.return_value = 0
            run.log = io.BytesIO()
            record = run.wait()
        self.assertTrue(run.log.closed)
        self.assertEqual(record["fight_summary"], "Fights ran at 87 % speed; processor work was the likely limit.")

    def test_online_helper_forwards_fight_records_only(self):
        (self.tmp / "stdout.txt").write_text("main loop 1000 fps 60\n" + window() + "NETSUMMARY secret\n", encoding="utf-8")
        (self.tmp / "stderr.txt").write_text(window(event="end", frames=20, seconds=0.5), encoding="utf-8")
        seen = []
        net_play.forward_fight_performance(self.tmp, lambda line, **kwargs: seen.append(line))
        self.assertEqual(len(seen), 2)
        self.assertTrue(all(line.startswith("[fight-perf]") for line in seen))

    def test_online_follower_forwards_before_helper_exit_even_without_net_log(self):
        seen = []
        follower = net_play.NetLogFollower(self.tmp / "net.log", seen.append)
        line = window()
        (self.tmp / "stdout.txt").write_text("main loop since startup\n" + line + "NETSUMMARY hidden\n", encoding="utf-8")
        follower.poll()  # no finish/process exit: Stop must retain this interval already
        self.assertEqual(seen, [line.rstrip()])
        follower.poll()
        follower.finish()
        self.assertEqual(seen, [line.rstrip()])

    def test_online_follower_keeps_partial_utf8_and_drains_each_stream_only_once(self):
        seen = []
        follower = net_play.NetLogFollower(self.tmp / "net.log", seen.append)
        line = window().replace("stage=Mall", "stage=Mäll")
        data = line.encode("utf-8")
        split = data.index("ä".encode("utf-8")) + 1
        output = self.tmp / "stdout.txt"
        output.write_bytes(data[:split])
        follower.poll()
        self.assertEqual(seen, [])
        with output.open("ab") as stream:
            stream.write(data[split:])
        tail = window(event="end", frames=20, seconds=0.5).rstrip()
        (self.tmp / "stderr.txt").write_text(tail, encoding="utf-8")
        follower.poll()
        self.assertEqual(seen, [line.rstrip()])
        follower.finish()
        follower.finish()
        self.assertEqual(seen, [line.rstrip(), tail])

    @unittest.skipUnless(os.name == "nt", "CMD source-build staging integration")
    def test_legacy_staging_copies_fight_sampler_for_fresh_source_build(self):
        for folder in ("generated", "runtime", "tools", "toolchain"):
            (self.tmp / folder).mkdir()
        (self.tmp / "toolchain/toolchain.json").write_text("{}")
        (self.tmp / "generated/register_functions.cpp").write_text("synthetic registration")
        (self.tmp / "generated/ps2_recompiled_functions.h").write_text("synthetic header")
        (self.tmp / "runtime/tekken4_rollback_overrides.cpp").write_text("synthetic override")
        shutil.copy2(ROOT / "runtime/tekken4_fight_perf.h", self.tmp / "runtime")
        script = self.tmp / "tools/stage_generated.cmd"
        shutil.copy2(ROOT / "tools/stage_generated.cmd", script)
        result = subprocess.run(["cmd", "/d", "/c", str(script)], capture_output=True,
                                encoding="utf-8", errors="replace", timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        staged = self.tmp / "deps/ps2recomp/ps2xRuntime/src/runner/tekken4_fight_perf.h"
        self.assertEqual(staged.read_bytes(), (ROOT / "runtime/tekken4_fight_perf.h").read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows runtime test build")
    def test_runtime_suite_stages_headers_before_cmake_on_a_fresh_fork(self):
        # Run the staging section alone, without Visual Studio setup or dependency downloads.
        text = (ROOT / "tools/build_tests.cmd").read_text(encoding="utf-8")
        policy = 'if not defined PS2X_VU1_ASYNC set "PS2X_VU1_ASYNC=0"'
        self.assertIn(policy, text[text.index('pushd "%SRC%"'):text.index('\n"%TESTEXE%"')])
        section = text[text.index('set "SRC=%TEKKEN4_SRC%"'):text.index("cmake -S")]
        source = self.tmp / "fresh fork"
        runner = source / "ps2xRuntime/src/runner"
        runner.mkdir(parents=True)
        for name in ("tools", "runtime"):
            (self.tmp / name).mkdir()
        headers = ("tekken4_fight_perf.h", "tekken4_match_state.h")
        for name in headers:
            shutil.copyfile(ROOT / "runtime" / name, self.tmp / "runtime" / name)
        script = self.tmp / "tools/stage.cmd"
        script.write_text(section, encoding="ascii")
        env = dict(os.environ, TEKKEN4_SRC=str(source))
        subprocess.run(["cmd", "/d", "/c", str(script)], env=env, check=True, capture_output=True, timeout=15)
        for name in headers:
            self.assertEqual((runner / name).read_bytes(), (ROOT / "runtime" / name).read_bytes())

    def test_report_contains_both_normal_logs_and_scrubs_each_text_file(self):
        private = '\nexe: C:\\Users\\Player Name\\private\\game file.exe\npeer 192.0.2.7:7400\nurl https://example.invalid/private\npassword=remove-me\nplayer@example.invalid\n'
        self.last.write_text(window() + private, encoding="utf-8")
        (self.logs / "previous_run.log").write_text(window(limit="GL") + private, encoding="utf-8")
        (self.tmp / "logs/build_game.log").write_text(private, encoding="utf-8")
        (self.tmp / "save").mkdir()
        (self.tmp / "save/card.ps2").write_text("must not be copied")
        for name in ("net.log", "rb_frames.log"):       # the last lobby match (the game's working folder)
            (self.tmp / "save" / name).write_text("NET connected: slot 1" + private, encoding="utf-8")
        output = self.tmp / "report.zip"
        report.create_report(output, self.tmp)
        with zipfile.ZipFile(output) as archive:
            self.assertEqual(set(archive.namelist()), {*report.LOG_FILES, "report.txt"})
            self.assertEqual(set(archive.namelist()), {
                "logs/launcher/last_run.log", "logs/launcher/previous_run.log", "logs/build_game.log",
                "save/net.log", "save/rb_frames.log", "report.txt"})
            for name in report.LOG_FILES:
                text = archive.read(name).decode("utf-8")
                for excluded in ("C:\\Users", "Player Name", "game file.exe", "192.0.2.7", "https://", "remove-me", "player@example.invalid"):
                    self.assertNotIn(excluded, text)
                self.assertIn("[path]", text)
            self.assertIn("Fights ran at 87 % speed; processor work was the likely limit.", archive.read("report.txt").decode())
            self.assertIn("[fight-perf]", archive.read("logs/launcher/last_run.log").decode())

    def test_report_missing_log_says_unmeasured_and_never_overwrites(self):
        output = self.tmp / "report.zip"
        report.create_report(output, self.tmp)
        with zipfile.ZipFile(output) as archive:
            self.assertIn("Fight speed was not recorded", archive.read("report.txt").decode())
            self.assertIn("logs/launcher/last_run.log: not found", archive.read("report.txt").decode())
        before = output.read_bytes()
        with self.assertRaises(FileExistsError):
            report.create_report(output, self.tmp)
        self.assertEqual(output.read_bytes(), before)

    @unittest.skipUnless(os.name == "nt", "PowerShell collector integration")
    def test_existing_collector_keeps_offline_launcher_logs_with_same_scrubbing(self):
        tools = self.tmp / "tools"
        tools.mkdir()
        shutil.copy2(ROOT / "tools/collect_test_logs.ps1", tools)
        self.last.write_text(window() + 'exe C:\\Users\\Player\\game.exe peer 192.0.2.7 token=secret-value\n', encoding="utf-8")
        (self.logs / "previous_run.log").write_text(window(), encoding="utf-8")
        environment = dict(os.environ)
        for key in ("OPENRECOMP_HOME", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP"):
            folder = self.tmp / key
            folder.mkdir()
            environment[key] = str(folder)
        result = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                                 str(tools / "collect_test_logs.ps1"),
                                 "-OutputDirectory", str(self.tmp / "reports")], capture_output=True,
                                encoding="utf-8", errors="replace", env=environment, timeout=45)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(next((self.tmp / "reports").glob("*.zip"))) as archive:
            for name in ("last_run.log", "previous_run.log"):
                text = archive.read("logs/launcher/" + name).decode("utf-8")
                self.assertIn("[fight-perf]", text)
                self.assertNotIn("192.0.2.7", text)
                self.assertNotIn("secret-value", text)


if __name__ == "__main__":
    unittest.main()
