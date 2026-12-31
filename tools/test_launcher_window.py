"""The launcher window's own logic, without a Tk window: Online tab texts and banner, the Build tab's image fill-in,
the end of an online run (no crash dialog), and a --selftest that fails on a wrong check and writes nothing.

python -B -m unittest discover -s tools -p test_launcher_window.py -v
"""
import importlib.machinery
import importlib.util
import io
import os
from pathlib import Path
import shutil
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch


ROOT = Path(__file__).resolve().parent.parent
PYW = ROOT / "launcher" / "t4_launcher.pyw"


def load_window():
    loader = importlib.machinery.SourceFileLoader("t4_launcher_window_tests", str(PYW))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


win = load_window()
core = win.core
SOURCE = PYW.read_text(encoding="utf-8")


class TextTests(unittest.TestCase):
    def test_old_texts_are_gone(self):
        for gone in ("Beta candidate", "owner's two-PC", "TEST_ONLINE_DE", "Sound stays on for this test",
                     "Hashing your ISO", "checking the ISO can take", "The host name did not resolve"):
            self.assertNotIn(gone, SOURCE, gone)
        cmd = (ROOT / "Tekken4.cmd").read_text(encoding="utf-8")
        self.assertNotIn("TEST_ONLINE_DE", cmd)

    def test_tabs_and_buttons_are_called_by_their_names(self):
        """The tab is 'Build', the buttons are 'Start online' and 'Open build log' (BUILD GAME is written like that)."""
        core_source = (ROOT / "launcher" / "t4core.py").read_text(encoding="utf-8")
        for gone in ("Build game", "START ONLINE", "build.log"):
            self.assertNotIn(gone, SOURCE, gone)
            self.assertNotIn(gone, core_source, gone)
        for name in ('t("Build")', 't("Start online")', 't("Open build log")', 't("BUILD GAME")'):
            self.assertIn(name, SOURCE, name)
        with patch.object(core, "find_runtime", return_value=(None, "")), \
                patch.object(core, "effective_iso", return_value=""):
            problems = core.play_problems({})
        self.assertEqual("The game is not built yet. Open the 'Build' tab and press BUILD GAME.", problems[0])
        self.assertTrue(all("Build game" not in text for text in problems))

    def test_no_bytecode_is_written_into_the_game_folder(self):
        self.assertLess(SOURCE.index("sys.dont_write_bytecode = True"), SOURCE.index("import t4core"))

    def test_banner_follows_the_pair_check_constant(self):
        self.assertEqual("New: tested with two games on one PC. Between two PCs it is not proven yet: tell us how it "
                         "goes.", win.BANNER_PAIR_PASSED)
        with patch.object(win, "PAIR_CHECK_PASSED", True):
            self.assertEqual(win.BANNER_PAIR_PASSED, win.online_banner())
        with patch.object(win, "PAIR_CHECK_PASSED", False):
            self.assertEqual("Direct play is not proven yet: tell us how it goes.", win.online_banner())
            self.assertNotIn("tested", win.online_banner())
        self.assertNotIn("No lobby, no ranked.", SOURCE)
        for text in (win.BANNER_PAIR_PASSED, win.BANNER_NOT_PROVEN):
            self.assertNotIn("two PCs were tested", text)

    def test_every_state_has_one_plain_text(self):
        for state in core.ONLINE_STATES + ("idle", "not_ready", "stopped", "closed_early", "stopped_early"):
            with self.subTest(state=state):
                text, colour = win.online_text(state, "47741")
                self.assertIn(colour, win.COL)
                self.assertNotIn("{", text)
                self.assertTrue(text.endswith("."), text)
        self.assertEqual("Not connected: the game runs offline. Close it and start again on both PCs.",
                         win.online_text("offline")[0])
        self.assertEqual("The two games went out of sync. Close both and send us the logs.", win.online_text("desync")[0])
        self.assertEqual("The box 'Start at VS character select' must be the same on both PCs.",
                         win.online_text("settings")[0])
        self.assertEqual("Not ready: build the game first ('Build' tab).", win.online_text("not_ready")[0])
        self.assertIn("They must press 'Start online' too.", win.online_text("waiting")[0])
        self.assertIn("pressed 'Start online' too", win.online_text("timeout")[0])
        self.assertEqual("The build check failed. Build the game again in the 'Build' tab.",
                         win.online_text("identity")[0])
        self.assertEqual("Both players need the same Tekken 4 version and the same USA disc image. Update both, build "
                         "again.", win.online_text("mismatch")[0])
        timeout = win.online_text("timeout", "47741")[0]
        self.assertIn("%d seconds" % core.PREFLIGHT_TIMEOUT_S, timeout)
        self.assertIn("UDP port 47741", timeout)
        self.assertEqual("bad", win.online_text("peer_lost")[1])
        self.assertEqual("ok", win.online_text("playing")[1])
        self.assertEqual("ok", win.online_text("check_passed")[1])

    def test_port_help_and_notes_are_plain(self):
        port = win.PORT_HELP.format(port=47741)
        for part in ("UDP", "7400", "Only the host forwards it", "UDP 47741", "Tailscale", "ZeroTier", "Radmin VPN",
                     "DS-Lite", "CGNAT", "Windows Firewall asks twice", "allow both"):
            self.assertIn(part, port)
        self.assertIn("public IPv4", win.ADDRESS_NOTE)
        self.assertIn("LAN", win.ADDRESS_NOTE)
        self.assertIn("203.0.113.5:7400", win.JOIN_HELP)
        self.assertIn("Sound is always on online.", win.LEAVE_NOTE)
        self.assertIn("about 20 seconds", win.LEAVE_NOTE)

    def test_version_line_and_title(self):
        info = {"version": "0.1.7", "build_id": "9b20b2bf44bef5c8"}
        self.assertEqual("Both players need: Tekken 4 0.1.7, build id 9b20b2bf44bef5c8.", win.version_line(info))
        self.assertEqual("Tekken 4 Online 0.1.7", win.window_title(info))
        self.assertIn("(build the game first)", win.version_line({"version": "0.1.7", "build_id": ""}))
        self.assertEqual("Tekken 4 Online",
                         win.window_title({"version": "source checkout", "build_id": ""}))

    def test_version_flag_reads_manifest_without_starting_ui(self):
        with (tempfile.TemporaryDirectory() as root, patch.object(core, "ROOT", root),
              patch.object(win.sys, "argv", [str(PYW), "--version"]),
              patch.object(win.updater, "startup", side_effect=AssertionError),
              patch.object(win, "App", side_effect=AssertionError),
              redirect_stdout(io.StringIO()) as output):
            (Path(root) / "release.json").write_text('{"version":"0.1.7"}', encoding="utf-8")
            self.assertEqual(win.main(), 0)
            self.assertEqual(output.getvalue(), "0.1.7\n")


class FinalStateTests(unittest.TestCase):
    def test_a_severe_state_stays_and_a_calm_one_is_never_shown_as_still_running(self):
        for state in ("desync", "peer_lost", "offline", "mismatch", "settings", "timeout", "port_busy", "identity",
                      "config", "peer"):
            self.assertEqual(state, win.final_online_kind(state))
            self.assertEqual(state, win.final_online_kind(state, stopped=True))
        self.assertEqual("ended", win.final_online_kind("ended"))
        self.assertEqual("ended", win.final_online_kind("playing"))
        self.assertEqual("closed_early", win.final_online_kind("check_passed"))
        for state in ("starting", "waiting", "checking", None):
            self.assertEqual("stopped_early", win.final_online_kind(state))
        for state in ("playing", "waiting", "check_passed", "ended"):
            self.assertEqual("stopped", win.final_online_kind(state, stopped=True))

    def test_a_game_that_died_online_is_not_a_normal_end(self):
        for state in ("playing", "ended", "check_passed"):
            self.assertEqual("crashed", win.final_online_kind(state, exit_code=0xC0000005))
            self.assertEqual("stopped", win.final_online_kind(state, stopped=True, exit_code=0xC0000005))
        self.assertEqual("ended", win.final_online_kind("ended", exit_code=0))
        self.assertEqual("stopped_early", win.final_online_kind("waiting", exit_code=1))
        self.assertEqual("timeout", win.final_online_kind("timeout", exit_code=1))
        text, colour = win.online_text("crashed", code=0xC0000005)
        self.assertIn("0xC0000005", text)
        self.assertEqual("bad", colour)


class AutoIsoTests(unittest.TestCase):
    def test_only_a_tekken4_image_is_filled_in(self):
        path, msg, colour = win.auto_iso_choice([r"C:\x\my backup.iso"], [r"C:\x\Tekken Tag Tournament 2 (USA).iso"])
        self.assertEqual(r"C:\x\my backup.iso", path)
        self.assertEqual("ok", colour)
        path, msg, colour = win.auto_iso_choice([], [r"C:\x\Tekken Tag Tournament 2 (USA).iso", r"C:\x\b.iso"])
        self.assertEqual("", path)
        self.assertEqual("Found 2 disc image(s), none is Tekken 4 (USA, SLUS-20328). Choose yours with Browse.", msg)
        self.assertEqual("", win.auto_iso_choice([], [])[0])

    def test_the_tag2_image_from_downloads_is_not_filled_in(self):
        """The reported bug, end to end through core.scan_isos with a real (tiny) ISO9660 image in a temp home."""
        import test_launcher_iso as iso_tests
        home = tempfile.mkdtemp(prefix="t4win_")
        self.addCleanup(shutil.rmtree, home, True)
        os.makedirs(os.path.join(home, "Downloads"))
        iso_tests.make_iso(os.path.join(home, "Downloads", "Tekken Tag Tournament 2 (USA).iso"), boot="SLUS_212.34")
        iso_tests.make_iso(os.path.join(home, "Downloads", "Tekken 4 (USA).iso"), boot="SLUS_212.34")
        with patch.dict(os.environ, {"USERPROFILE": home, "HOME": home}), \
                patch.object(core, "ROOT", str(ROOT)), \
                patch.object(core, "find_isos", side_effect=lambda: sorted(
                    os.path.join(home, "Downloads", n) for n in os.listdir(os.path.join(home, "Downloads")))):
            tekken4, others = core.scan_isos()
            path, msg, _ = win.auto_iso_choice(tekken4, others)
            self.assertEqual("", path)
            self.assertIn("Found 2 disc image(s), none is Tekken 4", msg)
            good = iso_tests.make_iso(os.path.join(home, "Downloads", "z backup.iso"))
            tekken4, others = core.scan_isos()
            self.assertEqual(good, win.auto_iso_choice(tekken4, others)[0])


def fake_app(**extra):
    app = types.SimpleNamespace(settings={}, game=None, build_busy=False, _online_stopped=False,
                                var_online_port=MagicMock(get=MagicMock(return_value="7400")),
                                lbl_online_state=MagicMock(), lbl_online_status=MagicMock(), lbl_iso=MagicMock(),
                                nb=MagicMock(), tab_online=object(), tab_play=object())
    for name in ("save", "refresh_play", "show_crash"):
        setattr(app, name, MagicMock())
    app._set_online_state = lambda kind, text=None: win.App._set_online_state(app, kind, text)
    app._show_online_lines = MagicMock()
    app.__dict__.update(extra)
    return app


class AddressLabelTests(unittest.TestCase):
    def test_vpn_addresses_are_named(self):
        self.assertEqual("100.101.102.103 (Tailscale)", win.address_label("100.101.102.103"))
        self.assertEqual("26.1.2.3 (Radmin VPN)", win.address_label("26.1.2.3"))
        self.assertEqual("192.0.2.10", win.address_label("192.0.2.10"))
        self.assertEqual("100.128.0.1", win.address_label("100.128.0.1"))      # outside 100.64.0.0/10
        self.assertIn("VPN address", win.ADDRESS_NOTE)


class CloseTests(unittest.TestCase):
    def test_closing_during_an_online_game_asks_first(self):
        online = core.OnlineRun.__new__(core.OnlineRun)
        online.stop = MagicMock()
        app = fake_app(game=online, destroy=MagicMock())
        with patch.object(win, "messagebox") as box, patch.object(core, "release_run_lock"):
            box.askyesno.return_value = False
            win.App.on_close(app)
            online.stop.assert_not_called()
            app.destroy.assert_not_called()
            box.askyesno.return_value = True
            win.App.on_close(app)
            online.stop.assert_called_once()
            app.destroy.assert_called_once()

    def test_an_offline_game_closes_without_a_question(self):
        game = MagicMock()
        app = fake_app(game=game, destroy=MagicMock())
        with patch.object(win, "messagebox") as box, patch.object(core, "release_run_lock"):
            win.App.on_close(app)
        box.askyesno.assert_not_called()
        game.stop.assert_called_once()


class StaleIsoTests(unittest.TestCase):
    def test_a_saved_path_whose_file_is_gone_is_replaced_by_a_found_tekken4_image(self):
        gone = r"C:\moved\Tekken 4 (USA).iso"
        path, msg, colour = win.iso_scan_fill(gone, gone, [r"C:\x\Tekken 4 (USA).iso"], [], isfile=lambda p: False)
        self.assertEqual(r"C:\x\Tekken 4 (USA).iso", path)
        self.assertIn("not there any more: " + gone, msg)
        self.assertEqual("ok", colour)
        path, msg, colour = win.iso_scan_fill(gone, gone, [], [], isfile=lambda p: False)
        self.assertEqual("", path)                  # nothing proven found: the field is left, the line says why
        self.assertIn("not there any more", msg)
        self.assertEqual("warn", colour)

    def test_a_choice_of_the_player_is_never_overwritten(self):
        self.assertIsNone(win.iso_scan_fill(r"C:\typed.iso", "", [r"C:\x\t4.iso"], [], isfile=lambda p: False))
        self.assertIsNone(win.iso_scan_fill(r"C:\saved.iso", r"C:\saved.iso", [r"C:\x\t4.iso"], [],
                                            isfile=lambda p: True))
        self.assertEqual(r"C:\x\t4.iso", win.iso_scan_fill("", "", [r"C:\x\t4.iso"], [])[0])


class WindowFlowTests(unittest.TestCase):
    def test_an_online_crash_is_named_on_the_online_tab(self):
        app = fake_app()
        rec = {"ok": False, "exit": 0xC0000005, "online_state": "ended", "crash": True, "note": "online",
               "seconds": 90, "log": "x"}
        with patch.object(core, "release_run_lock"):
            win.App.ev_game_done(app, rec)
        text = app.lbl_online_state.config.call_args.kwargs["text"]
        self.assertIn("stopped unexpectedly (error code 0xC0000005)", text)

    def test_texts_name_the_port_the_run_used(self):
        app = fake_app(_online_port=47741)
        win.App._set_online_state(app, "timeout")
        text = app.lbl_online_state.config.call_args.kwargs["text"]
        self.assertIn("UDP port 47741", text)
        self.assertNotIn("7400", text)

    def test_a_failed_online_run_stays_on_the_online_tab_without_a_crash_dialog(self):
        app = fake_app()
        rec = {"ok": False, "exit": 1, "online_state": "timeout", "crash": False, "note": "online", "seconds": 300,
               "log": "x"}
        with patch.object(core, "release_run_lock"), patch.object(win, "messagebox") as box:
            win.App.ev_game_done(app, rec)
        app.show_crash.assert_not_called()
        box.showerror.assert_not_called()
        text = app.lbl_online_state.config.call_args.kwargs["text"]
        self.assertIn("did not answer within %d seconds" % core.PREFLIGHT_TIMEOUT_S, text)

    def test_an_offline_crash_still_shows_the_crash_view(self):
        app = fake_app()
        with patch.object(core, "release_run_lock"):
            win.App.ev_game_done(app, {"ok": False, "exit": 5, "note": "x", "seconds": 1, "log": "x"})
        app.show_crash.assert_called_once()

    def test_a_refused_start_is_plain_text_on_the_tab(self):
        app = fake_app(var_online_role=MagicMock(get=MagicMock(return_value="join")),
                       var_online_peer=MagicMock(get=MagicMock(return_value="example.com")))
        with patch.object(core, "run_lock_holder", return_value=None), \
                patch.object(core, "OnlineRun", side_effect=ValueError("Enter the host's IPv4 address.")), \
                patch.object(win, "messagebox") as box:
            win.App.on_online(app)
        box.showerror.assert_not_called()
        box.showwarning.assert_not_called()
        self.assertEqual("Not started: Enter the host's IPv4 address.",
                         app.lbl_online_state.config.call_args.kwargs["text"])

    def test_build_refuses_another_disc_and_saves_nothing(self):
        app = fake_app(var_iso=MagicMock(get=MagicMock(return_value=r"C:\x\Tag2.iso")))
        with patch.object(win.os.path, "isfile", return_value=True), \
                patch.object(core, "accept_iso", return_value=(False, "This image is another disc (SLUS-21234).")), \
                patch.object(win, "messagebox"):
            win.App.on_build(app, False)
        app.save.assert_not_called()
        self.assertNotIn("iso", app.settings)
        self.assertFalse(app.build_busy)

    def disc_app(self, chosen, **more):
        """A stand-in window whose field, settings and messages can be read; posted messages arrive at once."""
        field = types.SimpleNamespace(value=chosen)
        app = fake_app(var_iso=types.SimpleNamespace(get=lambda: field.value, set=lambda v: setattr(field, "value", v)),
                       btn_verify=MagicMock(), lbl_iso=MagicMock(), _build_next=None, **more)
        app.btn_verify.__getitem__.side_effect = lambda _k: "normal"
        app._chosen = lambda path: win.App._chosen(app, path)
        app.post = lambda kind, *a: getattr(win.App, "ev_" + kind)(app, *a)
        app._verify = lambda path: win.App._verify(app, path)
        app.on_verify = lambda: win.App._verify(app, field.value)
        app.said = lambda: [c.kwargs.get("text") for c in app.lbl_iso.config.call_args_list]
        return app

    def test_a_cue_becomes_an_iso_and_the_build_goes_on(self):
        chosen, made = r"C:\x\Tekken 4.cue", r"C:\t4\disc\SLUS-20328.iso"
        app = self.disc_app(chosen, on_build=MagicMock())

        def usable(_path, progress=None):
            progress(1, 4)
            progress(4, 4)
            return made
        with patch.object(win.os.path, "isfile", return_value=True), patch.object(core, "usable_iso", side_effect=usable), \
                patch.object(core, "accept_iso", return_value=(True, "ok")), \
                patch.object(core, "verify_iso", return_value=(True, "Good.")), patch.object(win, "messagebox"):
            app.on_verify = lambda: None                        # on_build only asks for it; the thread runs below
            win.App.on_build(app, True)
            self.assertIs(app._build_next, True)
            win.App._verify(app, chosen)
        self.assertEqual((app.var_iso.get(), app.settings["iso"]), (made, made))
        self.assertTrue(any("25" in (s or "") for s in app.said()), app.said())
        app.on_build.assert_called_once_with(True)

    def test_a_copy_that_cannot_be_used_says_why_and_saves_nothing(self):
        error = core.disc_image().DiscImageError
        cases = [(error("bin_missing", "Tekken 4.bin"), "Tekken 4.bin"), (error("no_space", needed=2_900_000_000), "2901"),
                 (error("not_disc", boot="SLUS_200.01"), "SLUS"), (error("not_disc"), "PlayStation 2"), (OSError("gone"), "gone")]
        for problem, words in cases:
            app = self.disc_app(r"C:\x\Tekken 4.cue", on_build=MagicMock())
            app._build_next = False
            with patch.object(core, "usable_iso", side_effect=problem):
                win.App._verify(app, app.var_iso.get())
            self.assertIn(words, app.said()[-1])
            self.assertNotIn("iso", app.settings)
            app.on_build.assert_not_called()
            self.assertIsNone(app._build_next)

    def test_a_made_iso_that_fails_the_full_check_is_removed_again(self):
        app = self.disc_app(r"C:\x\Tekken 4.bin")
        with patch.object(core, "usable_iso", return_value=r"C:\t4\disc\SLUS-20328.iso"), \
                patch.object(core, "accept_iso", return_value=(True, "ok")), \
                patch.object(core, "verify_iso", return_value=(False, "Not the supported disc.")), \
                patch.object(core, "drop_made_iso") as drop:
            win.App._verify(app, app.var_iso.get())
        drop.assert_called_once_with(r"C:\t4\disc\SLUS-20328.iso", r"C:\x\Tekken 4.bin")
        self.assertEqual(app.var_iso.get(), r"C:\x\Tekken 4.bin")
        self.assertNotIn("iso", app.settings)

    def test_build_starts_under_wine_without_powershell(self):
        """The build is plain Python: under Wine nothing asks for PowerShell and nothing is refused."""
        def never(*_a, **_k):
            raise AssertionError("a process was started")
        app = fake_app(var_iso=MagicMock(get=MagicMock(return_value=r"C:\x\Tekken4.iso")), set_step=MagicMock(),
                       _leave_idle_lobby=MagicMock(), btn_build=MagicMock(), btn_dry=MagicMock(),
                       btn_cancel=MagicMock(), lbl_build=MagicMock(), log=MagicMock(), log_add=MagicMock(),
                       after=MagicMock(), ask_microsoft_terms=never, _build_thread=MagicMock(),
                       _tick=MagicMock())
        with patch.object(win.os.path, "isfile", return_value=True), \
                patch.object(core, "wine_version", return_value="Wine 10.0"), \
                patch.object(core.subprocess, "run", never), patch.object(core.subprocess, "Popen", never), \
                patch.object(core, "accept_iso", return_value=(True, "")), \
                patch.object(core, "bundled_toolchain", return_value=False), \
                patch.object(core, "LogTail"), patch.object(win.threading, "Thread") as thread, \
                patch.object(win, "messagebox") as box:
            win.App.on_build(app, False)
        box.showerror.assert_not_called()
        box.showinfo.assert_not_called()
        self.assertTrue(app.build_busy)
        command = thread.call_args.kwargs["args"][0]
        self.assertTrue(command[3].endswith("build_game.py"), command)
        self.assertFalse(any("powershell" in arg.lower() or arg.lower().endswith(".ps1") for arg in command))

    def test_the_saves_button_opens_the_offline_memory_card(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        cards = tuple(os.path.join(tmp, "game", "disc", name) for name in ("mc0", "mc1"))
        save = os.path.join(tmp, "save")
        with patch.object(core, "OFFLINE_CARDS", cards), patch.object(core, "SAVE_DIR", save):
            self.assertEqual(cards[0], core.offline_saves_dir())          # nothing saved yet: card 1 is named
            app = fake_app()
            with patch.object(win, "messagebox") as box, patch.object(win.os, "startfile", create=True) as start:
                win.App.open_path(app, core.offline_saves_dir())
            start.assert_not_called()
            self.assertIn(cards[0], box.showinfo.call_args.args[1])
            self.assertFalse(os.path.exists(cards[0]))                    # looking never makes an empty card
            os.makedirs(cards[1])
            self.assertEqual(cards[1], core.offline_saves_dir())
            os.makedirs(cards[0])
            self.assertEqual(cards[0], core.offline_saves_dir())
        self.assertEqual(os.path.join(os.path.dirname(core.GAME_ELF), "mc0"), core.OFFLINE_CARDS[0])
        self.assertNotEqual(os.path.normcase(core.SAVE_DIR), os.path.normcase(os.path.dirname(core.OFFLINE_CARDS[0])))
        self.assertIn("command=lambda: self.open_path(core.offline_saves_dir()))", SOURCE)
        self.assertNotIn("self.open_path(core.SAVE_DIR", SOURCE)

    def test_settings_name_both_folders_and_what_the_input_delay_is_for(self):
        for text in ('t("Offline saves:")', "core.OFFLINE_CARDS[0]", 't("Controls and online logs:")',
                     't("Used for lobby matches. Play by IP always uses Auto.")'):
            self.assertIn(text, SOURCE, text)
        self.assertNotIn("Saves go to", SOURCE)
        with patch.object(core, "find_runtime", return_value=(os.path.join(
                core.ROOT, "src", "out", "runtime", "ps2xRuntime", "ps2EntryRunner.exe"), "settings")), \
                patch.object(core, "play_problems", return_value=[]), \
                patch.object(core, "effective_iso", return_value="game.iso"), \
                patch.object(core, "iso_disc_id", return_value=None), \
                patch.object(core.os.path, "isfile", return_value=True):
            for delay in ("auto", "0", "4"):          # the setting is for lobby matches: Play by IP stays on Auto
                command = core.online_command({"input_delay": delay}, "host")
                self.assertEqual("auto", command[command.index("-Delay") + 1])

    def test_copy_copies_the_address_alone(self):
        app = fake_app(_online_addrs=["192.0.2.10", "198.51.100.7"], lbl_online_addr=MagicMock(),
                       clipboard_clear=MagicMock(), clipboard_append=MagicMock())
        win.App.on_copy_online_addr(app)
        app.clipboard_append.assert_called_once_with("192.0.2.10")
        app = fake_app(_online_addrs=[], clipboard_append=MagicMock(), clipboard_clear=MagicMock())
        win.App.on_copy_online_addr(app)
        app.clipboard_append.assert_not_called()

    def test_the_host_field_is_greyed_out_for_the_host(self):
        for role, want in (("host", ["disabled"]), ("join", ["!disabled"])):
            app = fake_app(var_online_role=MagicMock(get=MagicMock(return_value=role)), ent_online_peer=MagicMock(),
                           _refresh_online_address=MagicMock())
            win.App._refresh_online_role(app)
            app.ent_online_peer.state.assert_called_once_with(want)

    def test_a_join_starts_with_the_typed_address_and_a_host_with_none(self):
        for role, typed, want in (("join", "203.0.113.5:47741", "203.0.113.5:47741"), ("host", "junk", "")):
            app = fake_app(var_online_role=MagicMock(get=MagicMock(return_value=role)),
                           var_online_peer=MagicMock(get=MagicMock(return_value=typed)),
                           _refresh_online_log=MagicMock())
            run = MagicMock()
            with patch.object(core, "run_lock_holder", return_value=None),                     patch.object(core, "OnlineRun", return_value=run) as cls,                     patch.object(core, "take_run_lock"), patch.object(win.threading, "Thread"):
                win.App.on_online(app)
            self.assertEqual((app.settings, role, want, "7400"), cls.call_args.args)
            run.start.assert_called_once()

    def test_why_start_online_is_greyed_out(self):
        app = fake_app(btn_online=MagicMock(), btn_play=MagicMock(), btn_stop=MagicMock(), lbl_ready=MagicMock(),
                       lbl_summary=MagicMock(), lbl_last=MagicMock(), txt_crash=MagicMock(), btn_set=None,
                       _refresh_version=MagicMock(), _online_kind="idle", settings=dict(core.DEFAULTS))
        app.refresh_play = lambda: win.App.refresh_play(app)
        with patch.object(core, "play_problems", return_value=["The game is not built yet. Build it."]),                 patch.object(core, "find_runtime", return_value=(None, "not built")),                 patch.object(core, "graphics_support", return_value={"fullscreen": False}):
            app.refresh_play()
            self.assertEqual("Not ready: The game is not built yet. Build it.",
                             app.lbl_online_state.config.call_args.kwargs["text"])
            app._online_kind = "timeout"            # a finished run's text stays
            app.lbl_online_state.config.reset_mock()
            app.refresh_play()
            app.lbl_online_state.config.assert_not_called()

    def test_auto_fill_never_overwrites_what_the_player_chose(self):
        app = fake_app(var_iso=MagicMock(get=MagicMock(return_value=r"C:\mine.iso")))
        win.App.ev_iso_scan(app, [r"C:\other.iso"], [])
        app.var_iso.set.assert_not_called()
        app = fake_app(var_iso=MagicMock(get=MagicMock(return_value="")))
        win.App.ev_iso_scan(app, [], [r"C:\Tag2.iso"])
        app.var_iso.set.assert_not_called()
        self.assertIn("none is Tekken 4", app.lbl_iso.config.call_args.kwargs["text"])


class SelftestTests(unittest.TestCase):
    def quiet(self, fn, *a):
        with redirect_stdout(io.StringIO()) as out:
            code = fn(*a)
        return code, out.getvalue()

    def stub(self, stack_patches):
        """The real core with the slow or machine-dependent parts stubbed (no prerequisite probes, no built game)."""
        return [patch.object(core, "check_prereqs", return_value=[]),
                patch.object(core, "find_runtime", return_value=(None, "not built")),
                patch.object(core, "graphics_support", return_value={"aa": False, "progressive": False,
                                                                       "fullscreen": False, "widescreen": False}),
                patch.object(core, "SETTINGS_PATH", os.path.join(self.tmp, "settings.json")),
                patch.dict(os.environ, {"USERPROFILE": self.tmp, "HOME": self.tmp})] + stack_patches

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t4self_")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def run_selftest(self, extra=()):
        patches = self.stub(list(extra))
        for p in patches:
            p.start()
        try:
            return self.quiet(win.selftest)
        finally:
            for p in reversed(patches):
                p.stop()

    def test_passes_with_the_real_logic(self):
        code, out = self.run_selftest()
        self.assertEqual(0, code, out)
        self.assertIn("selftest: all checks ok", out)
        self.assertIn("skipped: no built game here", out)

    def test_fails_when_a_state_mapping_is_wrong(self):
        code, out = self.run_selftest([patch.object(core, "online_state", return_value="playing")])
        self.assertEqual(1, code)
        self.assertIn("WRONG online state desync", out)

    def test_fails_when_an_address_is_wrongly_accepted_or_a_check_raises(self):
        code, out = self.run_selftest([patch.object(core, "parse_peer", return_value=("203.0.113.9", 7400))])
        self.assertEqual(1, code)
        self.assertIn("WRONG address 'example.com' refused", out)
        code, out = self.run_selftest([patch.object(core, "version_info", side_effect=RuntimeError("boom"))])
        self.assertEqual(1, code)
        self.assertIn("WRONG version info - RuntimeError: boom", out)

    def test_fails_when_a_state_has_no_text(self):
        code, out = self.run_selftest([patch.object(core, "ONLINE_STATES", core.ONLINE_STATES + ("new_state",))])
        self.assertEqual(1, code)
        self.assertIn("new_state", out)

    def test_checks_the_command_builder_when_a_built_game_exists(self):
        runtime = os.path.join(self.tmp, "src", "out", "runtime", "ps2xRuntime", "ps2EntryRunner.exe")
        os.makedirs(os.path.dirname(runtime))
        for name in (runtime, os.path.join(os.path.dirname(runtime), "t4net_build.json")):
            open(name, "w").close()
        checks = None
        with patch.object(core, "find_runtime", return_value=(runtime, "settings")), \
                patch.object(core, "play_problems", return_value=[]), \
                patch.object(core, "effective_iso", return_value="game.iso"), \
                patch.dict(os.environ, {"USERPROFILE": self.tmp, "HOME": self.tmp}):
            checks = {name: (ok, detail) for name, ok, detail in win.selftest_checks(core)}
        self.assertEqual((True, "host and join commands ok"), checks["online commands"])

    def test_writes_nothing_even_with_a_damaged_settings_file(self):
        bad = os.path.join(self.tmp, "settings.json")
        with open(bad, "w", encoding="utf-8") as f:
            f.write("{ not json")
        before = sorted(os.listdir(self.tmp))
        code, out = self.run_selftest()
        self.assertEqual(0, code, out)
        self.assertEqual(before, sorted(os.listdir(self.tmp)))      # load_settings would have renamed it to .bad
        with open(bad, encoding="utf-8") as f:
            self.assertEqual("{ not json", f.read())


if __name__ == "__main__":
    unittest.main()
