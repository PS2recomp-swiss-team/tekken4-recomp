"""Offline tests of standalone update selection, verification, install and kill recovery."""
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "launcher"))
sys.path.insert(0, str(ROOT / "tools"))
import release_sig
import updater as u
import build_launcher_stub as stub

OLD, NEW = "0.1.7", "0.1.8"
DATA = ("game/disc/test", "out/ps2_game.dll", "save/card", "launcher/settings.json",
        "generated/game", "logs/session", "custom/login")


def payload(version):
    return {**dict.fromkeys(u.REQUIRED, version.encode()),
            "release.json": json.dumps({"package": "standalone", "version": version}).encode()}


def write(root, files):
    for name, contents in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents)


def meta(version=NEW, name=None, prerelease=False):
    names = (name or u.asset_name(version), "SHA256SUMS", "SHA256SUMS.sig")
    return dict(tag_name="v" + version, prerelease=prerelease, assets=[
        dict(name=n, browser_download_url=f"https://github.com/TheWishin/Tekken4Recomp/releases/download/v{version}/{n}")
        for n in names])


def zip_bytes(files, version=NEW):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as z:
        for name, data in files.items():
            z.writestr("Tekken4-Online-v" + version + "/" + name, data)
    return stream.getvalue()


class MockResponse(io.BytesIO):
    headers = {}


class Tests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="T4 Ü 東京 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.work = self.root / u.WORK
        write(self.root, {**payload(OLD), **dict.fromkeys(DATA, b"keep")})
        env = patch.dict(os.environ, {"RECOMPLAUNCHER": "", "TEKKEN4_ONLINE_DIR": str(self.root / "custom")})
        env.start()
        self.addCleanup(env.stop)

    def assert_player_data(self):
        for name in DATA:
            self.assertEqual((self.root / name).read_bytes(), b"keep")

    def test_version_order(self):
        self.assertTrue(u.is_newer("0.1.10-beta", "0.1.9"))
        self.assertTrue(u.is_newer(NEW, "0.1.8-beta"))
        self.assertFalse(u.is_newer(OLD, OLD))
        self.assertFalse(u.is_newer("dev", OLD))
        self.assertFalse(u.is_newer("0.1.8-beta", NEW))

    def latest(self, *entries):
        def fake(url, kind):
            self.assertEqual(url, "https://api.github.com/repos/TheWishin/Tekken4Recomp/releases")
            self.assertEqual(kind, "api")
            return MockResponse(json.dumps(entries).encode())
        return u.check_latest(self.root, fake)

    def test_select_standalone(self):
        bundle = meta(name="OpenRecomp-Tekken4-v0.1.8-beta.zip")
        self.assertIsNone(self.latest(bundle))
        self.assertIsNone(self.latest(meta(OLD), meta("0.1.5-beta"), dict(meta(), draft=True)))
        self.assertEqual(self.latest(meta(), meta("0.1.9-beta"))["version"], "0.1.9-beta")
        self.assertEqual(self.latest(meta("0.1.9"), meta("0.1.10"))["version"], "0.1.10")

    def test_a_prerelease_waits_until_it_is_promoted(self):
        self.assertIsNone(u.parse_release(meta(prerelease=True)))
        self.assertIsNone(self.latest(meta(prerelease=True)))
        self.assertEqual(self.latest(meta("0.1.9", prerelease=True), meta())["version"], NEW)
        self.assertEqual(self.latest(meta("0.1.9"), meta())["version"], "0.1.9")

    def test_promoting_same_tag_never_installs(self):
        for flag in (True, False):
            with self.subTest(prerelease=flag):
                self.assertIsNone(self.latest(meta(OLD, prerelease=flag)))
        with patch.object(u, "open_url", side_effect=AssertionError):
            release = u.parse_release(meta(OLD))
            self.assertEqual(release["version"], OLD)
            with self.assertRaises(u.UpdateError):
                u.prepare_update(release, self.root)
        self.assertFalse(self.work.exists())
        self.assertTrue(u.complete(self.root, OLD))
        self.assert_player_data()

    def test_disabled_before_io(self):
        with patch.object(u, "open_url", side_effect=AssertionError):
            os.environ["RECOMPLAUNCHER"] = "1"
            self.assertIsNone(u.check_latest(self.root))
            with self.assertRaises(u.UpdateError):
                u.prepare_update(u.parse_release(meta()), self.root)
            os.environ.pop("RECOMPLAUNCHER")
            marker = self.root / "openrecomp-release.json"
            marker.touch()
            self.assertFalse(u.enabled(self.root))
            self.assertIsNone(u.check_latest(self.root))
            marker.unlink()
            for version in ("{}", '{"package":"bundle","version":"0.1.7"}', "bad"):
                (self.root / "release.json").write_text(version)
                self.assertFalse(u.enabled(self.root))
                self.assertIsNone(u.check_latest(self.root))
            self.assertFalse(self.work.exists())

    def test_asset_host(self):
        self.assertFalse(u.url_allowed("https://example.invalid/download"))
        self.assertFalse(u.url_allowed("https://github.com/TheWishin/T5DROnline/releases/download/v0.1.9/a"))
        self.assertFalse(u.url_allowed("https://github.com/TheWishin/Tekken4Recomp/releases/download/../other"))
        self.assertTrue(u.url_allowed("https://release-assets.githubusercontent.com/github-production-release-asset/1435747302/a"))
        self.assertFalse(u.url_allowed("https://release-assets.githubusercontent.com/github-production-release-asset/1423117739/a"))

    def test_release_key(self):
        self.assertEqual([release_sig.key_id(bytes.fromhex(key)) for key in u.RELEASE_PUBLIC_KEYS], ["6c690283a70408ad"])

    def prepare(self, error="", version=NEW):
        seed = os.urandom(32)
        key = release_sig.public_key(seed)
        name = u.asset_name(version)
        archive = zip_bytes(payload(version + "-beta" if error == "manifest" else version), version)
        sums = (hashlib.sha256(archive).hexdigest() + "  " + name + "\n").encode()
        sig = release_sig.make_sig_file(seed, OLD if error == "version" else version, sums).encode()
        assets = {name: archive, "SHA256SUMS": sums, "SHA256SUMS.sig": sig}
        if error == "key":
            key = release_sig.public_key(os.urandom(32))
        if error == "sums":
            assets["SHA256SUMS"] += b"\n"
        if error == "zip":
            assets[name] += b"x"
        offer = self.latest(meta(version))
        self.assertIsNotNone(offer)
        self.assertEqual(offer["version"], version)
        if error == "unsigned":
            del offer["assets"]["SHA256SUMS.sig"]
        def fake(url, *args, **kwargs):
            return MockResponse(assets[url.rsplit("/", 1)[1]])
        with patch.object(u, "RELEASE_PUBLIC_KEYS", (key,)):
            return u.prepare_update(offer, self.root, fake)

    def test_signature_required(self):
        for mode in ("key", "version", "sums", "zip", "unsigned", "manifest"):
            with self.subTest(mode=mode), self.assertRaises(u.UpdateError):
                self.prepare(mode)
            self.assertEqual(u.local_version(self.root), OLD)
            self.assert_player_data()

    def test_update_and_commit(self):
        for source, target in (("0.1.6-beta", OLD), (OLD, NEW), (OLD, "0.1.8-beta")):
            with self.subTest(source=source, target=target):
                write(self.root, payload(source))
                self.assertEqual(self.prepare(version=target), target)
                u.swap(self.root, target)
                (self.work / "started").touch()
                u.recover(self.root)
                self.assertFalse((self.work / "plan.json").exists())
                self.assertTrue(u.complete(self.root, target))
                for name, data in payload(target).items():
                    self.assertEqual((self.root / name).read_bytes(), data)
                self.assert_player_data()
                self.assertIsNone(self.latest(meta(target)))
                with self.assertRaises(u.UpdateError):
                    u.prepare_update(u.parse_release(meta(source)), self.root)

    def test_invalid_archive(self):
        for name in ("game/disc/data", "launcher/settings.json", "../x", "AUX.txt", "dir./bad", "a:b"):
            with self.subTest(name=name), self.assertRaises(u.UpdateError):
                u.unpack(io.BytesIO(zip_bytes({**payload(NEW), name: b""})), self.work, NEW)

    def test_interruption_after_every_move(self):
        class Killed(BaseException):
            pass
        replace = os.replace
        for stop in range(1, 40):
            count = 0
            def kill_after_move(src, dst):
                nonlocal count
                replace(src, dst)
                count += 1
                if count == stop:
                    raise Killed()
            write(self.work / "new", {**payload(NEW), "new-file": b"", "directory/test": b""})
            with patch.object(os, "replace", kill_after_move):
                try:
                    u.swap(self.root, NEW)
                except Killed:
                    self.assertTrue((self.root / u.EXE).is_file())
                    self.assertTrue((self.root / "Tekken4.cmd").is_file())
            u.recover(self.root)
            u.recover(self.root)
            self.assert_player_data()
            self.assertFalse((self.root / "new-file").exists())
            self.assertFalse((self.root / "directory").exists())
            for name, data in payload(OLD).items():
                self.assertEqual((self.root / name).read_bytes(), data)
            shutil.rmtree(self.work)
            if count < stop:
                break
        self.assertGreater(count, 10)

    def interrupted(self):
        """An update stopped after its first moves."""
        write(self.work / "new", payload(NEW))
        with patch.object(u, "complete", side_effect=[True, KeyboardInterrupt]), self.assertRaises(KeyboardInterrupt):
            u.swap(self.root, NEW)
        self.assertEqual(u.local_version(self.root), NEW)

    def finish(self):
        with patch.object(u, "_launch") as launch, patch.object(u, "_message") as message:
            u.finish_recovery(self.root)
        return launch.call_count, [call.args[0] for call in message.call_args_list]

    def test_recovery_restores_and_starts(self):
        self.interrupted()
        self.assertEqual(self.finish(), (1, []))
        self.assertEqual(u.local_version(self.root), OLD)
        self.assertTrue((self.work / "rolled-back").exists())

    def test_late_confirmation_is_not_called_a_rollback(self):
        self.interrupted()
        (self.work / "started").touch()
        self.assertEqual(self.finish(), (1, []))
        self.assertEqual(u.local_version(self.root), NEW)
        self.assertFalse((self.work / "rolled-back").exists())

    def test_damaged_journal_does_not_block_the_launcher(self):
        for text in ("", "null", "[1]", "{"):
            with self.subTest(text=text):
                self.work.mkdir(exist_ok=True)
                (self.work / "plan.json").write_text(text)
                self.assertEqual(self.finish(), (1, []))
                self.assertFalse((self.work / "plan.json").exists())
                self.assertFalse((self.work / "rolled-back").exists())
        (self.work / "plan.json").write_text("")
        (self.root / "launcher/updater.py").unlink()
        self.assertEqual(self.finish(), (0, [u.UNPACK_AGAIN]))
        # The zip has a top folder of its own: unpacking "over this folder" never repaired anything.
        self.assertNotIn("over this folder", u.UNPACK_AGAIN)
        self.assertIn("into a new folder", u.UNPACK_AGAIN)
        for keep in ("save", "game\\disc\\mc0", "game\\disc\\mc1", "launcher\\settings.json"):
            self.assertIn(keep, u.UNPACK_AGAIN)
        self.assertLess(len(u.UNPACK_AGAIN), 340)
        self.assertTrue((self.work / "plan.json").exists())

    def test_busy_folder_is_said_and_the_next_start_goes_on(self):
        self.interrupted()
        with patch.object(os, "replace", side_effect=PermissionError):
            self.assertEqual(self.finish(), (0, [u.FOLDER_IN_USE]))
        self.assertEqual(self.finish(), (1, []))
        self.assertEqual(u.local_version(self.root), OLD)
        self.assert_player_data()

    def worker(self, *args, busy=(), exited=True, window=False):
        """One run of the update helper: (what it said, how often it started the launcher, how often it swapped)."""
        clock = [0.0]
        with patch.object(u, "ROOT", self.root), patch.object(sys, "argv", ["updater.py", *args]), \
                patch.object(u, "_claim", return_value=True), \
                patch.object(u, "wait_for_exit", return_value=exited), \
                patch.object(u, "processes_under", side_effect=busy or (lambda *a, **k: [])), \
                patch.object(u, "_raise_window", return_value=window) as front, \
                patch.object(u.time, "monotonic", side_effect=lambda: clock[0]), \
                patch.object(u.time, "sleep", side_effect=lambda s: clock.__setitem__(0, clock[0] + s)), \
                patch.object(u, "swap", side_effect=u.UpdateError) as swap, \
                patch.object(u, "_launch") as launch, patch.object(u, "_message") as message:
            u._worker()
        self.raised = front.call_count
        return [call.args[0] for call in message.call_args_list], launch.call_count, swap.call_count

    def test_an_update_that_cannot_start_says_so_and_brings_the_launcher_back(self):
        self.work.mkdir()
        running = lambda *a, **k: [(1, "game")]
        self.assertEqual(self.worker("--apply", NEW, "1", busy=running), ([u.NOT_INSTALLED], 1, 0))
        self.assertEqual(self.worker("--apply", NEW, "1", exited=False), ([u.NOT_INSTALLED], 1, 0))
        # The player opened the launcher again meanwhile: its window comes to the front, no second one.
        self.assertEqual(self.worker("--apply", NEW, "1", busy=running, window=True), ([], 0, 0))
        self.assertEqual(self.raised, 1)
        self.assertEqual(u.local_version(self.root), OLD)
        self.assert_player_data()

    def test_a_program_that_is_just_closing_does_not_stop_the_update(self):
        self.work.mkdir()
        self.assertEqual(self.worker("--apply", NEW, "1", busy=[[(1, "starter")], [(1, "starter")], []])[2], 1)

    def test_recovery_in_a_folder_in_use_says_so(self):
        self.interrupted()
        running = lambda *a, **k: [(1, "game")]
        self.assertEqual(self.worker("--recover", busy=running), ([u.FOLDER_IN_USE], 0, 0))
        self.assertEqual(self.worker("--recover", busy=running, window=True), ([], 0, 0))
        self.assertTrue((self.work / "plan.json").exists())
        self.assertEqual(self.worker("--recover"), ([], 1, 0))
        self.assertEqual(u.local_version(self.root), OLD)
        self.assertEqual(self.worker("--recover"), ([], 0, 0))      # nothing left to undo
        self.assertEqual(self.worker("--other"), ([], 0, 0))

    def test_journal_is_on_disk_before_the_first_move(self):
        order = []
        sync, replace = os.fsync, os.replace
        write(self.work / "new", payload(NEW))
        with patch.object(os, "fsync", side_effect=lambda fd: (order.append("sync"), sync(fd))), \
                patch.object(os, "replace", side_effect=lambda a, b: (order.append("move"), replace(a, b))):
            u.swap(self.root, NEW)
        self.assertEqual(order[0], "sync")
        self.assertGreater(len(order), 2)

    @unittest.skipUnless(os.name == "nt", "Win32 window activation")
    def test_second_start(self):
        import tkinter as tk
        app = tk.Tk()
        self.addCleanup(app.destroy)
        app.withdraw()
        self.assertTrue(u.startup(self.root))
        u.register_window(app, self.root)
        self.assertFalse(u.startup(self.root))
        with patch.object(sys, "argv", ["launcher", "--screenshot", "x.png"]):
            self.assertTrue(u.startup(self.root))

    def test_rollback_notice_waits_for_footer(self):
        from unittest.mock import Mock
        app = Mock()
        self.work.mkdir()
        notice = self.work / "rolled-back"
        notice.touch()
        with (patch.object(u, "ROOT", self.root), patch.object(u, "enabled", return_value=True),
              patch("tkinter.ttk.Frame"), patch("tkinter.ttk.Button")):
            u.attach(app, Mock(), str)
            app.set_status.assert_not_called()
            app.after_idle.call_args.args[0]()
            app.set_status.assert_called_once_with("Previous version restored.")
            self.assertFalse(notice.exists())

    def test_icon(self):
        data = stub.icon()
        self.assertEqual(data[:6], b"\x00\x00\x01\x00\x05\x00")
        self.assertEqual([data[6 + i*16] for i in range(5)], [16, 32, 48, 64, 128])


if __name__ == "__main__":
    unittest.main(verbosity=2)

