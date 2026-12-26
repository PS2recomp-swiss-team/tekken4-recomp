"""Isolated controls.ini, Tk and synthetic pad tests. No game or physical input needed."""
import ast
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import tkinter as tk
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "launcher"
sys.path[:0] = [str(LAUNCHER), str(ROOT / "online")]

import t4_controls as ui
import t4_controls_ini as ini
import t4_pads as pads
from t4lobby import padnav


class ModelTests(unittest.TestCase):
    def test_defaults_aliases_and_comments(self):
        m = ini.Controls().parse("; retain\n[player1.keys]\nLP = Return ; first\n[more]\nkeep = yes")
        self.assertEqual(m.sources(0, "keys", "1"), ["ENTER"])
        self.assertEqual(m.sources(0, "pad", "3"), ["A"])
        self.assertEqual(m.sources(1, "keys", "2"), [])
        ui.bind(m, 0, "keys", "1", "F8")
        self.assertIn("LP = F8 ; first", m.text())
        self.assertIn("keep = yes", m.text())

    def test_presets_roundtrip(self):
        for p in (0, 1):
            for kind in ("keys", "pad"):
                for key, _ in ini.presets_for(kind):
                    m = ini.Controls()
                    m.apply_preset(p, kind, key)
                    restored = ini.Controls().parse(m.text())
                    self.assertEqual(restored.effective(p, kind), m.effective(p, kind))
                    self.assertFalse(restored.warnings)

    def test_combo_does_not_leak_into_swap(self):
        m = ini.Controls()
        ui.bind(m, 0, "pad", "1+2", "RB")
        ui.bind(m, 0, "pad", "1", "Y", swap=True)
        self.assertEqual(m.holders(0, "pad", "RB"), ["1+2"])
        self.assertEqual(m.holders(0, "pad", "X"), ["2"])
        self.assertEqual(m.holders(0, "pad", "Y"), ["1"])
        ui.bind(m, 0, "pad", "1", "RB", swap=True)
        self.assertEqual(m.holders(0, "pad", "RB"), ["1"])
        self.assertEqual(m.holders(0, "pad", "Y"), ["1+2"])

    def test_add_and_release(self):
        m = ini.Controls()
        ui.bind(m, 1, "pad", "START", "LS", add=True)
        self.assertEqual(m.sources(1, "pad", "START"), ["START", "LS"])
        self.assertEqual(m.sources(1, "pad", "L3"), [])
        self.assertEqual(m.sources(0, "pad", "L3"), ["LS"])

    def test_local_setups(self):
        m = ini.Controls()
        for mode in ini.LOCAL_MODES:
            m.set_local_setup(mode)
            m = ini.Controls().parse(m.text())
            self.assertEqual(m.local_setup(), mode)
            self.assertFalse(ui.keyboard_overlap(m))

    def test_usb_bluetooth_hid_inputs(self):
        devices = []
        for i, (model, bt, offset) in enumerate((("ds4", False, 5), ("dualsense", False, 8),
                                                ("edge", True, 9), ("ds4", True, 7))):
            data = bytearray(78 if bt else 64)
            data[0] = 1 if not bt else 0x11 if model == "ds4" else 0x31
            data[1:7] = b"\x80" * 6
            data[offset] = 0x20
            mode, held = padnav.ps_parse(model, bt, data)
            self.assertIn(mode, ("usb", "bt-ext"))
            devices.append(padnav.Device(padnav.DINPUT, f"hid:{i}", model, 0x54c, 0, None, held))
        result = list(pads.translate(devices))
        self.assertEqual([p.slot for p in result], [4, 5, 6, 7])
        self.assertTrue(all({"A", "DUP"} <= p.held for p in result))

    def test_hid_first_with_xbox(self):
        m = ini.Controls()
        pads.route(m, [0, 4], 4, 0)
        self.assertEqual(ini.Controls().parse(m.text()).resolve([0, 4]), {0: 1, 4: 0})
        self.assertNotIn("xinput:4", m.text())
        with self.assertRaises(ValueError):
            pads.route(m, [0, 1, 4], 4, 0)

    def test_atomic_write_and_unreadable_ini(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "日本 ö" / "controls.ini"
            m = ini.Controls(path)
            m.save()
            before = path.read_bytes()
            with mock.patch("os.replace", side_effect=PermissionError), self.assertRaises(PermissionError):
                m.save()
            self.assertEqual(path.read_bytes(), before)
            path.write_bytes(b"\xff")
            with self.assertRaises(UnicodeError):
                ini.Controls.load(path)

    def test_catalogs(self):
        data = json.loads((LAUNCHER / "control_languages.json").read_text("utf-8"))
        tree = ast.parse((LAUNCHER / "t4_controls.py").read_text("utf-8"))
        keys = {n.args[0].value for n in ast.walk(tree) if isinstance(n, ast.Call)
                and getattr(n.func, "id", "") in ("N_", "t") and isinstance(n.args[0], ast.Constant)}
        self.assertEqual(set(data), {"en", "de", "es", "ja", "ko", "fr", "pt-BR"})
        for lang, strings in data.items():
            self.assertEqual(keys, set(strings), lang)
            self.assertTrue(all(strings.values()))


class PageTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        fake = {key: tmp.name for key in ("APPDATA", "LOCALAPPDATA", "TEKKEN4_ONLINE_DIR", "OPENRECOMP_HOME")}
        self.enterContext(mock.patch.dict(os.environ, fake))
        self.root = tk.Tk()
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.path = Path(tmp.name) / "controls.ini"
        self.reader = pads.Reader([])
        self.reader.devices = (pads.Pad("x", "Xbox", 0, frozenset()), pads.Pad("y", "Sony", 4, frozenset()))
        self.page = ui.ControlsPage(self.root, lambda: False, path=str(self.path), reader=self.reader)
        self.page._open(SimpleNamespace(widget=self.page))

    def test_default_and_last_pressed(self):
        page = self.page
        self.assertEqual(page.chosen, "x")
        self.assertEqual(page.list.heading("input", "text"), "Controller button")
        page.visible = False
        page._press(time.monotonic(), "y", {"Y"})
        page._open(SimpleNamespace(widget=page))
        self.assertEqual(page.chosen, "y")
        self.assertEqual(page.player, 1)
        page._remember_keyboard(None)
        page._open(SimpleNamespace(widget=page))
        self.assertEqual(page.list.heading("input", "text"), "Key")
        page._begin()
        self.assertIn("Press a key", page.status.cget("text"))
        page._capture_key(SimpleNamespace(keysym="j", keycode=ord("J")))
        self.assertFalse(self.path.exists())
        self.assertTrue(page.do_save())
        self.assertEqual(ini.Controls.load(self.path).sources(0, "keys", "1"), ["J"])

    def test_swap_revert_and_save(self):
        page = self.page
        keys = page.model.effective(0, "keys")
        page._swap_players()
        self.assertTrue(page.dirty)
        self.assertEqual(page.model.resolve([0, 4]), {0: 1, 4: 0})
        self.assertEqual(page.model.effective(1, "keys"), keys)
        page.do_revert()
        self.assertFalse(page.dirty)
        self.assertFalse(self.path.exists())
        self.assertEqual(page.model.resolve([0, 4]), {0: 0, 4: 1})
        page._swap_players()
        self.assertTrue(page.do_save())
        saved = ini.Controls.load(self.path)
        self.assertEqual(saved.resolve([0, 4]), {0: 1, 4: 0})
        self.assertEqual(saved.effective(1, "keys"), keys)

    def test_conflict_default_and_cancel(self):
        page = self.page
        page._begin()
        page._captured("Y")
        self.assertEqual(page.default.cget("text"), "Swap")
        page.default.invoke()
        self.assertIn("Swapped", page.status.cget("text"))
        self.assertTrue(page.do_save())
        self.assertEqual(ini.Controls.load(self.path).sources(0, "pad", "2"), ["X"])
        old = self.path.read_bytes()
        page._begin()
        page._captured("B")
        page._cancel()
        self.assertIn("Nothing changed.", page.status.cget("text"))
        self.assertEqual(old, self.path.read_bytes())

    def test_busy_stale_and_test_mode(self):
        page = self.page
        page._test()
        page._press(time.monotonic(), "x", {"Y"})
        self.assertFalse(self.path.exists())
        page._cancel()
        page.running = lambda: True
        page._clear()
        self.assertFalse(self.path.exists())
        page.running = lambda: False
        self.path.write_text("; external")
        page._clear()
        self.assertEqual(self.path.read_text(), "; external")


if __name__ == "__main__":
    unittest.main()
