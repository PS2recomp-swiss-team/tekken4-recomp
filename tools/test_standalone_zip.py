"""Build both release files on fake inputs and exercise OpenRecomp-FGC's actual offline selector."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_release as pr
import launcher_release as lr
from test_release_cleanup import fake_repo, fake_pe, write


VERSION = "0.1.10"
WRAPPER = f"Tekken4-Online-v{VERSION}/"
STANDALONE = WRAPPER[:-1] + "-Windows-x64.zip"
LINUX = f"Tekken4-Online-v{VERSION}-Linux-x64.tar.gz"
BUNDLE = f"OpenRecomp-Tekken4-v{VERSION}.zip"


class ReleaseFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.stage = self.root / "T4"
        self.out = self.root / "release"
        self.launcher = self.root / "launcher"
        self.launcher.mkdir()
        self.zip = self.launcher / "OpenRecomp-v0.1.12.zip"
        self.sums = self.launcher / "SHA256SUMS"
        self.sig = self.launcher / "SHA256SUMS.sig"
        repo = fake_repo(self.root / "repo", VERSION)
        for src, name in pr.own_files(repo, VERSION):
            write(self.stage, name, src.read_bytes())
        for name in pr.REQUIRED_LICENSES | pr.REQUIRED_NOTICES:
            write(self.stage, "LICENSES/" + name + ".txt")
        for name in ("python/python.exe", "bin/tools/ps2_recomp.exe",
                     *("python/Lib/" + n for n in (*pr.START_LIBRARY, "encodings/utf_8.py"))):
            write(self.stage, name)
        for name in pr.START_COPIES.values():
            fake_pe(write(self.stage, name), ["KERNEL32.dll"])
        pin = mock.patch.object(pr, "STARTER_SHA256", pr.digest(self.stage / "python/pythonw.exe"))
        pin.start()
        self.addCleanup(pin.stop)
        pr.add_starter(self.stage)
        for name in ("ps2EntryRunner.exe", "ps2EntryRunner-sse2.exe", *pr.RUNTIME_DLLS):
            fake_pe(write(self.stage, "bin/runtime/" + name), ["KERNEL32.dll"])
        write(self.stage, "release.json", json.dumps(dict(version=VERSION, package="bundle", runtime="prebuilt")).encode())
        patches = [{"name": p.name, "sha256": pr.digest(p)} for p in sorted((self.stage / "patches").glob("*.patch"))]
        write(self.stage, "source/ps2recomp/.t4-vendored.json", json.dumps(dict(head=pr.PS2_HEAD, patches=patches)).encode())
        write(self.stage, "SHA256SUMS", pr.checksum_bytes({f.relative_to(self.stage).as_posix(): pr.digest(f)
                                                           for f in pr.files(self.stage)}))
        self.make_launcher()

    def make_launcher(self, extra=None, version="v0.1.12", omit=None):
        manifest = dict(project="openrecomp-fgc", channel="openrecomp-fgc", version=version)
        with zipfile.ZipFile(self.zip, "w") as z:
            for name in ("START_HERE.txt", "START_HIER.txt"):
                z.writestr(name, "launcher only")
            for name in ("run.cmd", "LICENSE", "README.md", "requirements.txt", "games/t4.json", "docs/info.md",
                         "openrecomp/app.py", "openrecomp/__main__.py", "portable/python.exe",
                         "portable/pythonw.exe", "portable/python312._pth"):
                if name != omit:
                    z.writestr("OpenRecomp-FGC/" + name, b"unchanged")
            z.writestr("OpenRecomp-FGC/release.json", json.dumps(manifest))
            if extra is not None:
                z.writestr(extra, b"bad entry")
        self.sums.write_bytes(pr.checksum_bytes({self.zip.name: pr.digest(self.zip),
                                                "OpenRecomp-FGC-Setup-0.1.12.exe": "a" * 64}))

    def sign_launcher(self):
        seed = os.urandom(32)
        key = lr.release_sig.public_key(seed)
        message = b"OpenRecomp-FGC release signature v1\nopenrecomp-fgc\nv0.1.12\n" + self.sums.read_bytes()
        envelope = dict(algorithm="ed25519", channel="openrecomp-fgc", version="v0.1.12",
                        key_id=lr.release_sig.key_id(key), signature=lr.release_sig.sign(seed, message).hex())
        self.sig.write_bytes(json.dumps(envelope).encode())
        return key

    def package(self):
        args = ["package_release.py", "--standalone-from", str(self.stage), "--standalone-dir", str(self.out),
                "--launcher-release", str(self.launcher)]
        with mock.patch.object(lr, "PUBLIC_KEY", self.sign_launcher()), mock.patch.object(sys, "argv", args):
            self.assertEqual(pr.main(), 0)

    def test_two_packages_and_checksums(self):
        self.package()
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted([BUNDLE, STANDALONE, LINUX, "SHA256SUMS"]))
        self.assertEqual((self.out / "SHA256SUMS").read_text().splitlines(),
                         [pr.digest(self.out / name) + "  " + name for name in (BUNDLE, LINUX, STANDALONE)])
        with zipfile.ZipFile(self.out / BUNDLE) as bundle, zipfile.ZipFile(self.out / STANDALONE) as alone:
            self.assertEqual(bundle.read("OpenRecomp-FGC/run.cmd"), b"unchanged")
            self.assertIn(VERSION.encode(), bundle.read("BUNDLE.txt"))
            self.assertIn(b"OpenRecomp-FGC v0.1.12", bundle.read("BUNDLE.txt"))
            self.assertNotIn(b"REHEARSAL", bundle.read("BUNDLE.txt"))
            self.assertIn(b"OpenRecomp-FGC\\run.cmd", bundle.read("Start OpenRecomp-FGC.cmd"))
            for name in ("START_HERE.txt", "START_HIER.txt"):
                self.assertIn(b"Start OpenRecomp-FGC.cmd", bundle.read(name))
            with zipfile.ZipFile(self.zip) as source:
                def program(z):
                    return {n: z.read(n) for n in z.namelist() if n.startswith("OpenRecomp-FGC/")}
                self.assertEqual(program(source), program(bundle))
            self.assertTrue(all(n.startswith(WRAPPER) and "OpenRecomp-FGC/" not in n for n in alone.namelist()))
            self.assertEqual(alone.read(WRAPPER + "recomplauncher.json"), (pr.ROOT / "recomplauncher.json").read_bytes())
            self.assertIn(b"Tekken 4 Online.exe", alone.read(WRAPPER + "README.txt"))
            bundled = {n[3:]: bundle.read(n) for n in bundle.namelist() if n.startswith("T4/")}
            standalone = {n[len(WRAPPER):]: alone.read(n) for n in alone.namelist()}
            self.assertEqual(set(standalone) - set(bundled), {"recomplauncher.json", "README.txt", "play-on-linux.sh"})
            self.assertEqual(alone.getinfo(WRAPPER + "play-on-linux.sh").external_attr >> 16, 0o100755)
            for payload, kind in ((bundled, "bundle"), (standalone, "standalone")):
                receipt = payload.pop("SHA256SUMS").decode().splitlines()
                self.assertEqual(sorted(receipt), sorted(hashlib.sha256(b).hexdigest() + "  " + n for n, b in payload.items()))
                manifest = json.loads(payload.pop("release.json"))
                self.assertEqual(manifest["package"], kind)
                self.assertEqual(manifest["version"], VERSION)
                self.assertEqual(payload[pr.STARTER], payload["python/pythonw.exe"])
                self.assertLessEqual(set(pr.START_FILES), set(payload))
            for name, data in bundled.items():
                self.assertEqual(standalone[name], data, name)
        with self.assertRaisesRegex(ValueError, "before signing"):
            pr.release_archives(self.stage, self.out)

    def test_unsigned_only_in_rehearsal(self):
        with self.assertRaisesRegex(ValueError, "SHA256SUMS.sig"):
            pr.release_archives(self.stage, self.out, self.launcher)
        self.assertFalse(self.out.exists())
        pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        with zipfile.ZipFile(self.out / BUNDLE) as z:
            self.assertIn(b"REHEARSAL ONLY. Unsigned", z.read("BUNDLE.txt"))

    def test_invalid_signature_even_during_rehearsal(self):
        key = self.sign_launcher()
        with self.assertRaisesRegex(ValueError, "signature"):
            pr.release_archives(self.stage, self.out, self.launcher)
        original = json.loads(self.sig.read_bytes())
        with mock.patch.object(lr, "PUBLIC_KEY", key):
            for field, value in (("channel", "other"), ("algorithm", "bad"), ("version", "v0.1.9"),
                                 ("signature", "ab" * 64), ("key_id", "bad")):
                self.sig.write_bytes(json.dumps(dict(original, **{field: value})).encode())
                with self.subTest(field=field), self.assertRaisesRegex(ValueError, "signature"):
                    pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
            self.sig.write_bytes(json.dumps(original).encode())
            self.sums.write_bytes(self.sums.read_bytes().replace(b"\n", b"\r\n"))
            with self.assertRaisesRegex(ValueError, "signature"):
                pr.release_archives(self.stage, self.out, self.launcher)
        self.assertFalse(self.out.exists())

    def test_rejects_bad_sums_and_modified_zip(self):
        sums = self.sums.read_bytes()
        for data in (sums * 2, sums.replace(b"v0.1.12", b"v0.1.9"), b"bad\n" + sums):
            self.sums.write_bytes(data)
            with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        self.sums.write_bytes(sums)
        with mock.patch.object(lr, "PUBLIC_KEY", self.sign_launcher()):
            self.zip.write_bytes(self.zip.read_bytes() + b"tampered")
            with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
                pr.release_archives(self.stage, self.out, self.launcher)
        self.assertFalse(self.out.exists())

    def test_checks_setup_if_present(self):
        write(self.launcher, "OpenRecomp-FGC-Setup-0.1.12.exe", b"changed")
        with self.assertRaisesRegex(ValueError, "Setup-0.1.12"):
            pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        self.assertFalse(self.out.exists())

    def test_rejects_unsafe_archive_and_bad_manifest(self):
        for name in ("T4/old", "OpenRecomp-FGC/other", "OpenRecomp-FGC/docs/../run.cmd", "OpenRecomp-FGC/RUN.CMD",
                     "OpenRecomp-FGC/docs/info.md/test",
                     "OpenRecomp-FGC/docs/NUL.txt", "OpenRecomp-FGC/docs/bad. ", "OpenRecomp-FGC/docs/x:y"):
            self.make_launcher(extra=name)
            with self.subTest(name=name), self.assertRaises(ValueError):
                pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        self.make_launcher(version="v0.1.9")
        with self.assertRaisesRegex(ValueError, "release.json"):
            pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        for name in ("portable/python.exe", "portable/pythonw.exe"):
            self.make_launcher(omit=name)
            with self.subTest(missing=name), self.assertRaisesRegex(ValueError, "Missing launcher"):
                pr.release_archives(self.stage, self.out, self.launcher, rehearsal=True)
        self.assertFalse(self.out.exists())

    def test_beta_tag_keeps_suffix(self):
        version = "0.1.8-beta"
        (self.stage / f"docs/RELEASE_NOTES_{VERSION}.md").rename(self.stage / f"docs/RELEASE_NOTES_{version}.md")
        write(self.stage, "release.json", json.dumps(dict(version=version, package="bundle")).encode())
        write(self.stage, "SHA256SUMS", pr.checksum_bytes({f.relative_to(self.stage).as_posix(): pr.digest(f)
                                                           for f in pr.files(self.stage) if f.name != "SHA256SUMS"}))
        self.package()
        for archive, prefix in ((f"OpenRecomp-Tekken4-v{version}.zip", "T4/"),
                                (f"Tekken4-Online-v{version}-Windows-x64.zip", f"Tekken4-Online-v{version}/")):
            self.assertIn(archive, (self.out / "SHA256SUMS").read_text())
            with zipfile.ZipFile(self.out / archive) as z:
                self.assertEqual(json.loads(z.read(prefix + "release.json"))["version"], version)

    def test_missing_notice(self):
        (self.stage / "LICENSES/libass.txt").unlink()
        with self.assertRaisesRegex(ValueError, "libass"):
            pr.release_archives(self.stage, self.out)

    def test_mismatched_patch_receipt_is_refused(self):
        write(self.stage, "patches/99p-extra.patch")
        with self.assertRaisesRegex(ValueError, "release patches"):
            pr.release_archives(self.stage, self.out)

    def test_changed_stage_is_refused(self):
        write(self.stage, "launcher/t4_cli.py", b"changed")
        with self.assertRaisesRegex(ValueError, "SHA256SUMS"):
            pr.release_archives(self.stage, self.out)

    def test_only_the_private_pythonw_may_be_the_start_program(self):
        (self.stage / pr.STARTER).write_bytes((self.stage / pr.STARTER).read_bytes() + b"x")
        with self.assertRaisesRegex(ValueError, "is not the staged python/pythonw.exe"):
            pr.release_archives(self.stage, self.out)
        shutil.copyfile(self.stage / pr.STARTER, self.stage / "python/pythonw.exe")
        with self.assertRaisesRegex(ValueError, "reviewed pythonw.exe"):
            pr.release_archives(self.stage, self.out)
        self.assertFalse(self.out.exists())

    def test_client_and_starter_are_required(self):
        for name in (*pr.START_FILES, "online/t4lobby/client.py", "launcher/control_languages.json"):
            path = self.stage / name
            data = path.read_bytes()
            path.unlink()
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "missing release files"):
                pr.release_archives(self.stage, self.out)
            path.write_bytes(data)

    def test_wrapper_does_not_bypass_hygiene(self):
        for name, data in (("online/t4lobby/server/store.py", b"x"), ("launcher/dev.py", b"x"),
                           ("other/Tekken 4 Online.exe", b"MZ"), ("Start/more.py", b"x"), ("PYTHON311.dll", b"MZ"), ("docs/status.md", b"x"), ("game/disc/SLUS_203.28", b"x"), ("launcher/settings.json", b"x"),
                           ("recompdata/login.json", b"x"), ("private.key", b"x"), ("hidden.txt", b"-----BEGIN PRIVATE KEY-----"),
                           ("OpenRecomp-FGC/notice.txt", b"x"), ("hidden.dat", b"\x7fELF")):
            with self.subTest(name=name):
                archive = self.root / "dirty.zip"
                with zipfile.ZipFile(archive, "w") as z:
                    z.writestr(WRAPPER + name, data)
                    z.writestr(WRAPPER + "SHA256SUMS", hashlib.sha256(data).hexdigest() + "  " + name + "\n")
                with self.assertRaises(ValueError):
                    pr.scan(archive)

    def test_openrecomp_selects_bundle_in_either_order(self):
        checkout = Path(os.environ.get("OPENRECOMP_CHECKOUT", pr.ROOT.parent / "or2p"))
        if not (checkout / "openrecomp/game_releases.py").is_file():
            self.skipTest("set OPENRECOMP_CHECKOUT to an OpenRecomp-FGC checkout for this offline integration check")
        self.package()
        with mock.patch.object(sys, "path", [str(checkout), *sys.path]), mock.patch.dict(os.environ), \
                mock.patch.object(tempfile, "mkdtemp", tempfile.mkdtemp):
            from openrecomp import game_releases as releases, updater
            self.assertIn(lr.PUBLIC_KEY.hex(), updater.RELEASE_PUBLIC_KEYS)
            self.assertEqual(lr.CHANNEL, updater.RELEASE_CHANNEL)
            self.assertEqual(lr.FOLDERS | lr.FILES, set(updater.PROGRAM_ITEMS))
            key = self.sign_launcher()
            channel = updater.Channel(updater.RELEASE_REPOSITORY, updater.RELEASE_REPOSITORY_ID,
                                      updater.RELEASE_CHANNEL, (key.hex(),))
            updater.verify_signature(self.sig.read_bytes(), self.sums.read_bytes(), dict(version=lr.VERSION), channel)
            from openrecomp.adapters import t4_install
            self.assertEqual(Path(releases.__file__).resolve(), (checkout / "openrecomp/game_releases.py").resolve())
            src = releases.SOURCES["t4"]
            tag = "v" + VERSION
            base = f"{releases.files_root()}/{src.repository}/releases/download/{tag}/"
            assets = [dict(name=n, browser_download_url=base + n, size=(self.out / n).stat().st_size)
                      for n in (BUNDLE, STANDALONE, "SHA256SUMS")]
            assets.append(dict(name="SHA256SUMS.sig", browser_download_url=base + "SHA256SUMS.sig"))
            for order in (assets, assets[::-1]):
                offer = releases.parse_release(src, dict(tag_name=tag, assets=order))
                self.assertEqual(offer["zip"]["name"], BUNDLE)
                self.assertEqual(releases.parse_sums((self.out / "SHA256SUMS").read_text(), BUNDLE),
                                 pr.digest(self.out / BUNDLE))
            folder = releases.unpack(src, self.out / BUNDLE, self.root / "unpacked", offer)
            self.assertTrue(t4_install.source_root(folder))
            self.assertFalse((self.root / "unpacked/OpenRecomp-FGC").exists())


if __name__ == "__main__":
    unittest.main()
