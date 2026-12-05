"""The launcher fills in and accepts only a Tekken 4 (USA) image: the disc id (BOOT2 in SYSTEM.CNF) decides, never the
file name. Tiny hand-made ISO9660 images in a temporary home and T4 folder; no real disc, no process, no network.

python -B -m unittest discover -s tools -p test_launcher_iso.py -v
"""
import importlib.util
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("t4core_iso_tests", ROOT / "launcher" / "t4core.py")
core = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(core)

TEKKEN4 = "SLUS_203.28"


def _dir_record(name, lba, size, is_dir=False):
    ident = name.encode("ascii")
    length = 33 + len(ident)
    length += length % 2                     # records have an even length
    rec = bytearray(length)
    rec[0] = length
    rec[2:6] = lba.to_bytes(4, "little")
    rec[6:10] = lba.to_bytes(4, "big")
    rec[10:14] = size.to_bytes(4, "little")
    rec[14:18] = size.to_bytes(4, "big")
    rec[25] = 2 if is_dir else 0
    rec[28:30] = (1).to_bytes(2, "little")
    rec[30:32] = (1).to_bytes(2, "big")
    rec[32] = len(ident)
    rec[33:33 + len(ident)] = ident
    return bytes(rec)


def make_iso(path, boot=TEKKEN4, cnf=None, sector=2048, offset=0):
    """A minimal ISO9660 image: PVD, root directory with SYSTEM.CNF and the boot file. `sector`/`offset`: raw layouts
    (2352/16 = MODE1) like tools/iso_extract.py reads them."""
    cnf = cnf if cnf is not None else ("BOOT2 = cdrom0:\\%s;1\r\nVER = 1.00\r\nVMODE = NTSC\r\n" % boot)
    cnf_bytes = cnf.encode("ascii")
    elf = b"\x7fELF" + b"\0" * 60
    root_lba, cnf_lba, elf_lba = 18, 19, 20
    root = bytearray(2048)
    pos = 0
    entries = [_dir_record("\x00", root_lba, 2048, True), _dir_record("\x01", root_lba, 2048, True),
               _dir_record("SYSTEM.CNF;1", cnf_lba, len(cnf_bytes))]
    if boot:
        entries.append(_dir_record(boot + ";1", elf_lba, len(elf)))
    for rec in entries:
        root[pos:pos + len(rec)] = rec
        pos += len(rec)
    pvd = bytearray(2048)
    pvd[0] = 1
    pvd[1:6] = b"CD001"
    pvd[6] = 1
    pvd[128:130] = (2048).to_bytes(2, "little")
    pvd[130:132] = (2048).to_bytes(2, "big")
    pvd[156:190] = _dir_record("\x00", root_lba, 2048, True)
    term = bytearray(2048)
    term[0] = 255
    term[1:6] = b"CD001"
    term[6] = 1
    sectors = [bytes(2048)] * 16 + [bytes(pvd), bytes(term), bytes(root), cnf_bytes.ljust(2048, b"\0"),
                                    elf.ljust(2048, b"\0")]
    with open(path, "wb") as f:
        for data in sectors:
            if sector == 2048:
                f.write(data)
            else:
                f.write(b"\0" * offset + data + b"\0" * (sector - offset - 2048))
    return path


class IsoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="t4iso_"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.home = self.tmp / "home"
        for sub in ("Downloads", "Desktop", "Documents"):
            (self.home / sub).mkdir(parents=True)
        self.t4 = self.tmp / "T4"
        (self.t4 / "tools").mkdir(parents=True)
        shutil.copy2(ROOT / "tools" / "iso_extract.py", self.t4 / "tools" / "iso_extract.py")
        env = {"USERPROFILE": str(self.home), "HOME": str(self.home), "HOMEDRIVE": "", "HOMEPATH": ""}
        for p in (patch.dict(os.environ, env), patch.object(core, "ROOT", str(self.t4)),
                  patch.object(core, "_iso_reader", []), patch.object(core, "_disc_cache", {})):
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(str(self.home), os.path.expanduser("~"))


class DiscIdTests(IsoCase):
    def test_tekken4_id_is_found_under_any_name(self):
        iso = make_iso(self.home / "Downloads" / "my backup 2003.iso")
        self.assertEqual(TEKKEN4, core.iso_disc_id(str(iso)))
        tekken4, others = core.scan_isos()
        self.assertEqual([str(iso)], tekken4)
        self.assertEqual([], others)
        ok, message = core.accept_iso(str(iso))
        self.assertTrue(ok)
        self.assertIn("SLUS-20328", message)

    def test_random_bytes_named_like_tekken4_are_not_tekken4(self):
        fake = self.home / "Downloads" / "Tekken 4 (USA).iso"
        fake.write_bytes(os.urandom(64 * 1024))
        self.assertIsNone(core.iso_disc_id(str(fake)))
        self.assertEqual(([], [str(fake)]), core.scan_isos())
        ok, message = core.accept_iso(str(fake))
        self.assertFalse(ok)
        self.assertIn("not a readable PS2 disc image", message)

    def test_another_disc_named_like_tag_tournament_2_is_not_filled_in(self):
        other = make_iso(self.home / "Downloads" / "Tekken Tag Tournament 2 (USA).iso", boot="SLUS_212.34")
        good = make_iso(self.home / "Desktop" / "t4.iso")
        self.assertEqual("SLUS_212.34", core.iso_disc_id(str(other)))
        tekken4, others = core.scan_isos()
        self.assertEqual([str(good)], tekken4)
        self.assertEqual([str(other)], others)
        ok, message = core.accept_iso(str(other))
        self.assertFalse(ok)
        self.assertIn("another disc (SLUS-21234)", message)
        self.assertIn("Only Tekken 4 (USA), SLUS-20328", message)

    def test_only_other_discs_give_an_empty_tekken4_list(self):
        make_iso(self.home / "Downloads" / "Tekken Tag Tournament 2 (USA).iso", boot="SLUS_212.34")
        (self.home / "Documents" / "Tekken 4 (USA).iso").write_bytes(b"\0" * 4096)
        tekken4, others = core.scan_isos()
        self.assertEqual([], tekken4)
        self.assertEqual(2, len(others))

    def test_a_cloud_only_image_is_never_opened_by_the_scan(self):
        cloud = make_iso(self.home / "Documents" / "t4 cloud.iso")
        local = make_iso(self.home / "Downloads" / "t4 local.iso")
        real_stat = os.stat

        def stat(path, *a, **k):
            st = real_stat(path, *a, **k)
            if os.path.normcase(str(path)) == os.path.normcase(str(cloud)):
                return type("S", (), {name: getattr(st, name) for name in ("st_size", "st_mtime_ns", "st_mode")}
                            | {"st_file_attributes": 0x400000})()
            return st
        with patch.object(core.os, "stat", side_effect=stat), \
                patch.object(core, "_disc_probe", wraps=core._disc_probe) as probe:
            tekken4, others = core.scan_isos()
        self.assertEqual([str(local)], tekken4)
        self.assertEqual([], others)
        self.assertNotIn(str(cloud), [c.args[0] for c in probe.call_args_list])
        self.assertTrue(core.cloud_only.__doc__)

    def test_pal_tekken4_is_named(self):
        pal = make_iso(self.home / "Desktop" / "Tekken 4 (Europe).iso", boot="SCES_508.78")
        ok, message = core.accept_iso(str(pal))
        self.assertFalse(ok)
        self.assertIn("Tekken 4 (Europe, PAL) (SCES-50878)", message)

    def test_raw_mode1_layout_is_read(self):
        raw = make_iso(self.home / "Downloads" / "raw.iso", sector=2352, offset=16)
        self.assertEqual(TEKKEN4, core.iso_disc_id(str(raw)))

    def test_disc_without_boot2_or_compressed_image(self):
        nogame = make_iso(self.home / "Downloads" / "data.iso", boot="", cnf="NOTHING = here\r\n")
        self.assertIsNone(core.iso_disc_id(str(nogame)))
        self.assertIn("no BOOT2", core.accept_iso(str(nogame))[1])
        cso = self.home / "Downloads" / "t4.iso"
        cso.write_bytes(b"CISO" + b"\0" * 4092)
        self.assertIsNone(core.iso_disc_id(str(cso)))
        self.assertIn("CSO", core.accept_iso(str(cso))[1])

    def test_missing_file_and_missing_reader(self):
        self.assertIsNone(core.iso_disc_id(str(self.home / "nothing.iso")))
        self.assertFalse(core.accept_iso(str(self.home / "nothing.iso"))[0])
        self.assertFalse(core.accept_iso("")[0])
        iso = make_iso(self.home / "Downloads" / "t4.iso")
        os.remove(self.t4 / "tools" / "iso_extract.py")
        self.assertIsNone(core.iso_disc_id(str(iso)))     # no reader: unknown, never a crash
        self.assertFalse(core.accept_iso(str(iso))[0])

    def test_cache_follows_the_file(self):
        path = self.home / "Downloads" / "t4.iso"
        make_iso(path, boot="SLUS_212.34")
        self.assertEqual("SLUS_212.34", core.iso_disc_id(str(path)))
        make_iso(path, boot=TEKKEN4, cnf="BOOT2 = cdrom0:\\SLUS_203.28;1\r\nVER = 1.00\r\n")
        st = os.stat(path)
        os.utime(path, ns=(st.st_atime_ns, st.st_mtime_ns + 5_000_000_000))
        self.assertEqual(TEKKEN4, core.iso_disc_id(str(path)))


class EffectiveIsoTests(IsoCase):
    def test_saved_existing_path_is_returned_unchanged_without_a_disc_check(self):
        other = make_iso(self.home / "Downloads" / "Tekken Tag Tournament 2 (USA).iso", boot="SLUS_212.34")
        with patch.object(core, "_disc_probe", side_effect=AssertionError("no disc check for a saved path")):
            self.assertEqual(str(other), core.effective_iso({"iso": str(other)}))

    def test_folder_fallback_skips_only_a_proven_other_disc(self):
        make_iso(self.t4 / "a other.iso", boot="SLUS_212.34")
        self.assertEqual("", core.effective_iso({"iso": str(self.home / "gone.iso")}))
        (self.t4 / "b unreadable.iso").write_bytes(b"\0" * 4096)
        self.assertEqual(str(self.t4 / "b unreadable.iso"), core.effective_iso({}))   # unknown: kept as before
        os.remove(self.t4 / "b unreadable.iso")
        good = make_iso(self.t4 / "c tekken.iso")
        self.assertEqual(str(good), core.effective_iso({"iso": ""}))

    def test_images_outside_the_folder_are_never_the_fallback(self):
        make_iso(self.home / "Downloads" / "t4.iso")
        self.assertEqual("", core.effective_iso({}))


if __name__ == "__main__":
    unittest.main()
