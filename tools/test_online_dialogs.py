"""Local regression checks for the T4 help and report windows. No socket is opened."""
import ast
import json
import os
from pathlib import Path
import queue
import string
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "launcher"
sys.path[:0] = [str(LAUNCHER), str(ROOT / "online")]
import problem_check
import problem_check_ui
import problem_report_ui as reports
import t4_help
import t4_i18n
import t4_report


class DialogTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        fake = {k: tmp.name for k in ("HOME", "APPDATA", "LOCALAPPDATA", "USERPROFILE",
                                     "TEKKEN4_ONLINE_DIR", "OPENRECOMP_HOME")}
        fake.update(TEKKEN4_LOBBY_SERVER="127.0.0.1:9", T5_UI_CACHE="0")
        self.enterContext(mock.patch.dict(os.environ, fake))
        (self.root / "logs/launcher").mkdir(parents=True)
        self.log = self.root / t4_report.LOG_FILES[0]

    def test_catalogs(self):
        data = json.loads((LAUNCHER / "dialog_languages.json").read_text(encoding="utf-8"))
        keys = set()
        for name in ("controls_ui", "problem_check", "problem_check_ui", "problem_report_ui"):
            tree = ast.parse((LAUNCHER / (name + ".py")).read_text(encoding="utf-8"))
            keys.update(n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call)
                        and getattr(n.func, "id", "") in ("t", "N_") and isinstance(n.args[0], ast.Constant))
        self.assertEqual(set(data), {"en", "de", "es", "fr", "ja", "ko", "pt-BR"})
        self.assertIn(data, list(t4_i18n.catalogs()))
        def fields(s):
            return sorted(k for _, k, _, _ in string.Formatter().parse(s) if k)
        for lang, strings in data.items():
            self.assertTrue(keys <= set(strings), lang)
            self.assertEqual(set(strings), set(data["en"]), lang)
            for key, value in strings.items():
                self.assertTrue(value.strip(), (lang, key))
                self.assertEqual(fields(key), fields(value), (lang, key))

    def test_check_uses_t4_files(self):
        self.assertEqual(problem_check.check(self.root), [])
        (self.root / "logs/build_game.log").write_text("FAILED at step 4\nWinError 112\n", encoding="utf-8")
        self.log.write_text("[fight-perf] event=end seconds=10 frames=300 game_speed=50 game_fps=30 "
                            "present_fps=30 over20_pct=100 over33_pct=75 max_ms=40\n", encoding="utf-8")
        q = queue.Queue()
        problem_check_ui._work(q, self.root, {"iso": str(self.root / "missing.iso")}, None)
        status, findings = q.get_nowait()
        self.assertEqual(status, "ok", findings)
        by_key = {f.key: f.text() for f in findings}
        self.assertEqual(set(by_key), {"disc", "build", "slow"})
        self.assertIn("Free up space", by_key["build"][2])
        self.assertIn("50%", by_key["slow"][0])

    def test_zip_excludes_unselected_logs_and_credentials(self):
        self.log.write_text('TEKKEN4_NET_KEY=fake-secret\n{"password":"bad-password"}\n'
                            'player@invalid.example\n127.0.0.1:49152\nC:\\Users\\RealName\\game.iso\n'
                            'safe diagnostic\n', encoding="utf-8")
        (self.root / "logs/build_game.log").write_text("unchecked log")
        (self.root / "save.bin").write_bytes(b"save")
        self.assertEqual(len(reports.discover(self.root)), 2)
        name = t4_report.LOG_FILES[0]
        result = reports.make_zip(self.root, self.root / "reports", "note\ntoken=secret-note", {name: True})
        with zipfile.ZipFile(result.path) as archive:
            self.assertEqual(set(archive.namelist()), {name, "note.txt", "report.txt", "contents.txt"})
            index = archive.read("contents.txt").decode().splitlines()
            self.assertEqual(set(index[2:]), {name, "note.txt", "report.txt"})
            text = b"".join(archive.read(member) for member in archive.namelist()).decode()
        for private in ("fake-secret", "bad-password", "127.0.0.1", "RealName", "@", "secret-note", "unchecked"):
            self.assertNotIn(private, text)
        self.assertIn("safe diagnostic", text)

    def test_report_destination_and_metadata(self):
        sender = t4_help.Sender({})
        with mock.patch.object(t4_help.report_upload, "server_takes_reports", return_value=7000) as probe:
            self.assertEqual(sender.probe(), 7000)
            self.assertEqual(probe.call_args.args[:2], ("127.0.0.1", 9))
        with mock.patch.object(t4_help.core, "version_info", return_value={"version": "0.1.7", "build_id": "test"}), \
             mock.patch.object(t4_help.report_upload, "upload") as upload:
            sender.send("test.zip", "game crashed\npassword=bad-password", "  tester  ")
            metadata = upload.call_args.args[3]
            self.assertEqual(metadata["contact"], "tester")
            self.assertEqual(metadata["game"], "Tekken 4")
            self.assertNotIn("bad-password", metadata["description"])
        os.environ["TEKKEN4_LOBBY_SERVER"] = "example.invalid:12345"
        with self.assertRaises(ValueError):
            t4_help.destination()
        del os.environ["TEKKEN4_LOBBY_SERVER"]
        entry = t4_help.destination()
        self.assertEqual(entry.tls, "pin")
        self.assertTrue(entry.fingerprint)

    def test_upload_removes_files_on_success_and_failure(self):
        logs = self.root / "logs"
        for fail in (False, True):
            def send(path, note, contact, progress):
                self.assertTrue(Path(path).is_relative_to(logs))
                self.assertTrue(zipfile.is_zipfile(path))
                if fail:
                    raise RuntimeError("offline")
                return {"id": "TEST"}
            q = queue.Queue()
            with mock.patch.object(reports.core, "LOG_DIR", str(logs)):
                reports._send_work(q, lambda: self.root, mock.Mock(send=send), "", "", {})
            self.assertEqual(q.get_nowait()[0], "progress")
            kind, value = q.get_nowait()
            self.assertEqual(kind, "send_err" if fail else "sent", value)
            if fail:
                self.assertIsInstance(value, RuntimeError)
            self.assertFalse(list(logs.glob("t4-report-*")))

    def test_send_requires_server_feature(self):
        parent = tk.Tk()
        parent.withdraw()
        self.addCleanup(parent.destroy)
        for offered in (0, None, 1024):
            with mock.patch.object(reports.threading, "Thread"):
                dialog = reports.ReportDialog(parent, lambda: self.root, self.root, visible=False, sender=mock.Mock())
            self.assertTrue(dialog.send_btn.instate(["disabled"]))
            dialog._handle("probe", offered)
            self.assertEqual(bool(dialog.send_btn.winfo_manager()), bool(offered))
            self.assertEqual(dialog.ready, bool(offered))
            self.assertFalse(dialog.save_btn.instate(["disabled"]))
            dialog.close()


if __name__ == "__main__":
    unittest.main()
