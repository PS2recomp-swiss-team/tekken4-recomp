"""Check the translated shell, one-time hint and report sender without network access."""
import ast
import json
import os
from pathlib import Path
import string
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "launcher"), str(ROOT / "online")]
import first_start
import t4_help
import t4_i18n
import t4_report
from t4lobby import i18n, report_upload


def fields(text):
    return sorted(name for _, name, _, _ in string.Formatter().parse(text) if name)


class Catalogs(unittest.TestCase):
    def test_catalogs(self):
        all_keys = set()
        for catalog in t4_i18n.catalogs():
            self.assertEqual(set(catalog), set(i18n.LANGUAGES))
            for code, messages in catalog.items():
                self.assertEqual(set(messages), set(catalog["en"]), code)
                for key, value in messages.items():
                    self.assertTrue(value.strip(), (code, key))
                    self.assertEqual(fields(key), fields(value), (code, key))
            all_keys.update(catalog["en"])
        for file in ["t4_launcher.pyw", "first_start.py", "t4_controls.py", "controls_ui.py",
                     "problem_report_ui.py", "problem_check_ui.py", "problem_check.py", "updater.py"]:
            tree = ast.parse((ROOT / "launcher" / file).read_text(encoding="utf-8-sig"))
            for node in ast.walk(tree):
                if (isinstance(node, ast.Call) and getattr(node.func, "id", None) in ("t", "N_") and node.args
                        and isinstance(node.args[0], ast.Constant)):
                    key = node.args[0].value
                    self.assertIn(key, all_keys, (file, key))

    def test_first_start(self):
        state, messages = {}, []
        for _ in range(2):
            first_start.show_controls_hint(state, messages.append, lambda: None)
        self.assertEqual(len(messages), 1)
        self.assertTrue(state["controls_hint_shown"])

    def test_all_languages(self):
        try:
            for code in i18n.LANGUAGES:
                self.assertEqual(t4_i18n.init(code), code)
                self.assertIn("v17", t4_i18n.t("native Windows build  ·  launcher {version}", version="v17"))
        finally:
            t4_i18n.init("en")


class Reports(unittest.TestCase):
    def test_send(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, TEKKEN4_LOBBY_SERVER="127.0.0.1:9099"):
            root = Path(tmp)
            log = root / t4_report.LOG_FILES[0]
            log.parent.mkdir(parents=True)
            log.write_text("NETSUMMARY\nTEKKEN4_NET_KEY=private\nuser@example.org\n192.0.2.1\n", encoding="utf8")
            path = t4_report.create_report(root/"report.zip", root, note="token=test")
            with zipfile.ZipFile(path) as archive:
                data = b"".join(archive.read(name) for name in archive.namelist())
                self.assertIn(b"NETSUMMARY", data)
                for fragment in (b"token=test", b"private", b"example.org", b"192.0.2.1"):
                    self.assertNotIn(fragment, data)
            sender = t4_help.Sender({})
            with patch.object(report_upload, "server_takes_reports", return_value=0):
                self.assertFalse(sender.probe())
            with patch.object(report_upload, "upload", return_value={"id": "OK"}) as upl:
                self.assertEqual(sender.send(path, "secret=private")["id"], "OK")
                self.assertEqual(upl.call_args.args[:2], ("127.0.0.1", 9099))
                self.assertNotIn("private", upl.call_args.args[3]["description"])

    def test_official_only(self):
        with patch.dict(os.environ, TEKKEN4_LOBBY_SERVER=""):
            self.assertEqual(t4_help.destination().tls, "pin")
        with patch.dict(os.environ, TEKKEN4_LOBBY_SERVER="example.invalid:8888"):
            with self.assertRaises(ValueError):
                t4_help.destination()


if __name__ == "__main__":
    unittest.main()
