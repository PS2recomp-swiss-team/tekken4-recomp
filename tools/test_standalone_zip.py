"""Build both release files on fake inputs and exercise OpenRecomp-FGC's actual offline selector."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock
import zipfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import package_release as pr
from test_release_cleanup import fake_repo, fake_pe, write


VERSION = "0.1.7"
WRAPPER = f"Tekken4-Online-v{VERSION}/"
STANDALONE = WRAPPER[:-1] + "-Windows-x64.zip"
BUNDLE = f"OpenRecomp-Tekken4-v{VERSION}.zip"


class ReleaseFiles(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.stage = self.root / "T4"
        self.out = self.root / "release"
        self.template = self.root / "old.zip"
        repo = fake_repo(self.root / "repo", VERSION + "-beta")
        for src, name in pr.own_files(repo, VERSION + "-beta"):
            write(self.stage, name, src.read_bytes())
        for name in pr.REQUIRED_LICENSES | pr.REQUIRED_NOTICES:
            write(self.stage, "LICENSES/" + name + ".txt")
        fake_pe(write(self.stage, pr.STARTER), ["KERNEL32.dll"])
        for name in ("python/python.exe", "python/pythonw.exe", "bin/tools/ps2_recomp.exe"):
            write(self.stage, name)
        for name in ("ps2EntryRunner.exe", "ps2EntryRunner-sse2.exe", *pr.RUNTIME_DLLS):
            fake_pe(write(self.stage, "bin/runtime/" + name), ["KERNEL32.dll"])
        write(self.stage, "release.json", json.dumps(dict(version=VERSION + "-beta", package="bundle", runtime="prebuilt")).encode())
        patches = [{"name": p.name, "sha256": pr.digest(p)} for p in sorted((self.stage / "patches").glob("*.patch"))]
        write(self.stage, "source/ps2recomp/.t4-vendored.json", json.dumps(dict(head=pr.PS2_HEAD, patches=patches)).encode())
        write(self.stage, "SHA256SUMS", pr.checksum_bytes({f.relative_to(self.stage).as_posix(): pr.digest(f)
                                                           for f in pr.files(self.stage)}))
        with zipfile.ZipFile(self.template, "w") as z:
            for name in ("START_HIER.txt", "START_HERE.txt", "Start OpenRecomp-FGC.cmd", "OpenRecomp-FGC/run.cmd"):
                z.writestr(name, b"unchanged")
            z.writestr("BUNDLE.txt", "Launcher\nT4 source old\nT4 release tag: old\n")
            z.writestr("T4/obsolete.txt", "old T4")

    def package(self):
        args = ["package_release.py", "--standalone-from", str(self.stage), "--standalone-dir", str(self.out),
                "--bundle-template", str(self.template)]
        with mock.patch.object(pr, "BUNDLE_SHA256", pr.digest(self.template)), mock.patch.object(sys, "argv", args):
            self.assertEqual(pr.main(), 0)

    def test_two_packages_and_checksums(self):
        self.package()
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), sorted([BUNDLE, STANDALONE, "SHA256SUMS"]))
        self.assertEqual((self.out / "SHA256SUMS").read_text().splitlines(),
                         [pr.digest(self.out / name) + "  " + name for name in (BUNDLE, STANDALONE)])
        with zipfile.ZipFile(self.out / BUNDLE) as bundle, zipfile.ZipFile(self.out / STANDALONE) as alone:
            self.assertEqual(bundle.read("OpenRecomp-FGC/run.cmd"), b"unchanged")
            self.assertIn(VERSION.encode(), bundle.read("BUNDLE.txt"))
            self.assertNotIn("T4/obsolete.txt", bundle.namelist())
            self.assertTrue(all(n.startswith(WRAPPER) and "OpenRecomp-FGC/" not in n for n in alone.namelist()))
            self.assertEqual(alone.read(WRAPPER + "recomplauncher.json"), (pr.ROOT / "recomplauncher.json").read_bytes())
            self.assertIn(b"Tekken 4 Online.exe", alone.read(WRAPPER + "README.txt"))
            bundled = {n[3:]: bundle.read(n) for n in bundle.namelist() if n.startswith("T4/")}
            standalone = {n[len(WRAPPER):]: alone.read(n) for n in alone.namelist()}
            self.assertEqual(set(standalone) - set(bundled), {"recomplauncher.json", "README.txt"})
            for payload, kind in ((bundled, "bundle"), (standalone, "standalone")):
                receipt = payload.pop("SHA256SUMS").decode().splitlines()
                self.assertEqual(sorted(receipt), sorted(hashlib.sha256(b).hexdigest() + "  " + n for n, b in payload.items()))
                manifest = json.loads(payload.pop("release.json"))
                self.assertEqual(manifest["package"], kind)
                self.assertEqual(manifest["version"], VERSION + "-beta")
                self.assertIn(pr.STARTER, payload)
            for name, data in bundled.items():
                self.assertEqual(standalone[name], data, name)
        with self.assertRaisesRegex(ValueError, "before signing"):
            pr.release_archives(self.stage, self.out)

    def test_unreviewed_template_and_missing_notice(self):
        with self.assertRaisesRegex(ValueError, "reviewed"):
            pr.release_archives(self.stage, self.out, self.template)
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

    def test_client_and_starter_are_required(self):
        for name in (pr.STARTER, "online/t4lobby/client.py", "launcher/control_languages.json"):
            path = self.stage / name
            data = path.read_bytes()
            path.unlink()
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, "missing release files"):
                pr.release_archives(self.stage, self.out)
            path.write_bytes(data)

    def test_wrapper_does_not_bypass_hygiene(self):
        for name, data in (("online/t4lobby/server/store.py", b"x"), ("launcher/dev.py", b"x"),
                           ("other/Tekken 4 Online.exe", b"MZ"), ("docs/status.md", b"x"), ("game/disc/SLUS_203.28", b"x"), ("launcher/settings.json", b"x"),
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
            from openrecomp import game_releases as releases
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
