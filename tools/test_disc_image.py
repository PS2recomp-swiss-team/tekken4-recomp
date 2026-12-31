"""disc_image.to_iso with a small made-up disc: sector kinds, every .cue form, wrong and cut files, interruptions.

python -B -m unittest discover -s tools -p test_disc_image.py -v
"""
import collections
import importlib.util
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

HERE = os.path.dirname(os.path.abspath(__file__))
MODULE = os.path.join(HERE, "disc_image.py")
spec = importlib.util.spec_from_file_location("disc_image_under_test", MODULE)
di = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = di
spec.loader.exec_module(di)


def made_up_iso(boot="SLUS_200.01", sectors=40):
    """An image with a volume descriptor, a root directory and SYSTEM.CNF; the rest is numbered filler."""
    data = [bytes([n % 251]) * 2048 for n in range(sectors)]

    def entry(name, place, size):
        body = bytearray(33) + name + (b"" if len(name) % 2 else b"\0")
        body[0], body[32] = len(body), len(name)
        body[2:6], body[10:14] = place.to_bytes(4, "little"), size.to_bytes(4, "little")
        return bytes(body)
    cnf = b"BOOT2 = cdrom0:\\" + boot.encode() + b";1\r\nVER = 1.00\r\n"
    volume = bytearray(2048)
    volume[0:6] = b"\x01CD001"
    volume[156:190] = entry(b"\0", 18, 2048)[:34]
    data[16] = bytes(volume)
    data[18] = (entry(b"\0", 18, 2048) + entry(b"\1", 18, 2048) + entry(b"SYSTEM.CNF;1", 19, len(cnf))).ljust(2048, b"\0")
    data[19] = cnf.ljust(2048, b"\0")
    return b"".join(data)


def raw(iso, mode, form2=()):
    out = []
    for n in range(len(iso) // 2048):
        sub = (bytes([0, 0, 0x28 if n in form2 else 8, 0]) * 2) if mode == 2 else b""
        out.append((di.SYNC + b"\0\0\0" + bytes([mode]) + sub + iso[n * 2048:n * 2048 + 2048]).ljust(2352, b"\xee"))
    return b"".join(out)


ISO = made_up_iso()


class DiscImage(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = temp.name
        self.out = os.path.join(self.dir, "game", "disc")

    def write(self, name, data):
        path = os.path.join(self.dir, name)
        with open(path, "wb") as stream:
            stream.write(data)
        return path

    def cue(self, text, name="Game.cue", encoding="utf-8"):
        return self.write(name, text.encode(encoding))

    def content(self, path):
        with open(path, "rb") as stream:
            return stream.read()

    def refused(self, kind, path, **more):
        with self.assertRaises(di.DiscImageError) as caught:
            di.to_iso(path, self.out, **more)
        self.assertEqual(caught.exception.kind, kind, caught.exception)
        left = os.listdir(self.out) if os.path.isdir(self.out) else []
        self.assertEqual([n for n in left if n.endswith((".part", ".iso"))], [])
        return caught.exception

    def test_both_modes_give_the_iso(self):
        for mode in (1, 2):
            with self.subTest(mode=mode):
                source = self.write("m%d.bin" % mode, raw(ISO, mode))
                seen = []
                iso = di.to_iso(source, self.out, len(ISO), lambda a, b: seen.append((a, b)))
                self.assertEqual(os.path.basename(iso), "SLUS-20001.iso")
                self.assertEqual(self.content(iso), ISO)
                self.assertEqual(seen[-1], (len(ISO), len(ISO)))
                self.assertEqual(self.content(source), raw(ISO, mode))
                self.assertEqual(di.probe(source), ("SLUS_200.01", len(ISO)))

    def test_pieces_smaller_than_the_disc(self):
        with mock.patch.object(di, "PIECE", 7):
            self.assertEqual(self.content(di.to_iso(self.write("a.bin", raw(ISO, 1)), self.out)), ISO)

    def test_an_iso_named_bin_is_not_copied(self):
        source = self.write("a.bin", ISO)
        with mock.patch.object(di, "_convert", side_effect=AssertionError("copied")):
            iso = di.to_iso(source, self.out)
            self.assertTrue(os.path.samefile(iso, source))
            self.assertTrue(iso.endswith(".iso"))
            self.assertEqual(di.to_iso(source, self.out), iso)
            with mock.patch.object(di.os, "link", side_effect=OSError(1, "no links here")):
                self.assertEqual(di.to_iso(self.write("b.bin", ISO), self.out), os.path.join(self.dir, "b.bin"))
        plain = self.write("c.iso", ISO)
        self.assertEqual(di.to_iso(plain, self.out), plain)

    def test_cue_forms(self):
        self.write("Gäme 1.bin", raw(ISO, 2))
        for n, (text, encoding) in enumerate((
                ('FILE "Gäme 1.bin" BINARY\r\n  TRACK 01 MODE2/2352\r\n    INDEX 01 00:00:00\r\n', "utf-8"),
                ('FILE "Gäme 1.bin" BINARY\n  TRACK 01 MODE2/2352\n    INDEX 01 00:00:00\n', "utf-8-sig"),
                ('file Gäme 1.bin binary\n track 01 mode2/2352\n index 01 00:00:00\n', "cp1252"),
                ('REM x\nFILE "GÄME 1.BIN" BINARY\nTRACK 01 MODE2/2352\nINDEX 01 00:00:00', "utf-8"),
                ('FILE "C:\\other pc\\Gäme 1.bin" BINARY\nTRACK 01 MODE2/2352\nINDEX 01 00:00:00', "utf-8"),
                ('FILE "\\\\server\\share\\Gäme 1.bin" BINARY\nTRACK 01 MODE2/2352\nINDEX 01 00:00:00', "utf-8"))):
            with self.subTest(n):
                self.assertEqual(self.content(di.to_iso(self.cue(text, encoding=encoding), self.out)), ISO)

    def test_the_data_track_among_sound_tracks(self):
        sound = b"\x11" * 2352 * 5
        self.write("all.bin", sound + raw(ISO, 1) + sound)
        cue = self.cue('FILE "all.bin" BINARY\nTRACK 01 AUDIO\nINDEX 01 00:00:00\nTRACK 02 MODE1/2352\n'
                       'INDEX 00 00:00:03\nINDEX 01 00:00:05\nTRACK 03 AUDIO\nINDEX 00 00:00:45\nINDEX 01 00:00:47\n')
        self.assertEqual(self.content(di.to_iso(cue, self.out)), ISO)
        self.write("t2.bin", raw(ISO, 1))
        cue = self.cue('FILE "none.bin" BINARY\nTRACK 01 AUDIO\nINDEX 01 00:00:00\nFILE "t2.bin" BINARY\n'
                       'TRACK 02 MODE1/2352\nINDEX 01 00:00:00\nFILE "t3.bin" BINARY\nTRACK 03 AUDIO\nINDEX 01 00:00:09')
        self.assertEqual(self.content(di.to_iso(cue, self.out)), ISO)

    def test_a_renamed_bin_is_found_beside_the_cue(self):
        cue = self.cue('FILE "old name.bin" BINARY\nTRACK 01 MODE1/2352\nINDEX 01 00:00:00')
        self.assertIn("old name.bin", str(self.refused("bin_missing", cue)))
        self.write("anything.bin", raw(ISO, 1))
        self.assertEqual(self.content(di.to_iso(cue, self.out)), ISO)
        self.write("second.bin", b"x")
        os.unlink(os.path.join(self.out, "SLUS-20001.iso"))
        self.refused("bin_missing", cue)
        self.write("GAME.BIN", raw(ISO, 1))
        self.assertEqual(self.content(di.to_iso(cue, self.out)), ISO)

    def test_wrong_files(self):
        self.refused("not_disc", self.write("text.bin", b"hello"))
        self.refused("not_disc", self.write("empty.bin", b""))
        self.refused("not_disc", self.write("zero.bin", bytes(2048 * 40)))
        self.refused("not_disc", self.write("sound.bin", raw(bytes(len(ISO)), 1)))
        self.refused("not_disc", self.cue('FILE "a.bin" BINARY\nTRACK 01 AUDIO\nINDEX 01 00:00:00'))
        self.refused("not_disc", self.cue("PK\x03\x04"))
        self.refused("bin_missing", os.path.join(self.dir, "gone.bin"))
        other = self.write("other.bin", raw(made_up_iso("SLUS_210.59", 50), 2))
        self.assertEqual(self.refused("not_disc", other, wanted_size=len(ISO)).boot, "SLUS_210.59")

    def test_damaged_and_cut_files(self):
        good = raw(ISO, 2)
        self.refused("unreadable", self.write("cut.bin", good[:-100]))
        self.refused("unreadable", self.write("sync.bin", good[:30 * 2352] + b"\x55" + good[30 * 2352 + 1:]))
        self.refused("unreadable", self.write("mode.bin", good[:30 * 2352 + 15] + b"\x01" + good[30 * 2352 + 16:]))
        self.refused("unreadable", self.write("form.bin", raw(ISO, 2, form2=(30,))))
        self.refused("not_disc", self.write("short.bin", good[:-2352]), wanted_size=len(ISO))

    def test_no_space(self):
        source = self.write("a.bin", raw(ISO, 1))
        usage = collections.namedtuple("usage", "total used free")(9, 9, 1000)
        with mock.patch.object(di.shutil, "disk_usage", return_value=usage):
            self.assertGreater(self.refused("no_space", source).needed, len(ISO))
        with mock.patch.object(di.os, "fsync", side_effect=OSError(28, "full")):
            self.refused("no_space", source)
        self.out = os.path.join(self.out, ".lock", "x")
        os.makedirs(os.path.dirname(self.out), exist_ok=True) if not os.path.exists(os.path.dirname(self.out)) else None
        self.write("unused", b"a file where the folder belongs")
        with self.assertRaises(di.DiscImageError) as caught:
            di.to_iso(source, self.out)
        self.assertEqual(caught.exception.kind, "no_write")

    def test_cancel_and_change(self):
        source = self.write("a.bin", raw(ISO, 1))
        self.refused("cancelled", source, cancelled=lambda: True)
        self.refused("changed", source, progress=lambda *_: os.utime(source, (1, 1)))
        self.assertEqual(self.content(di.to_iso(source, self.out)), ISO)

    def test_left_overs_of_a_killed_launcher(self):
        source = self.write("a.bin", raw(ISO, 1))
        code = ("import sys,os;sys.path.insert(0,sys.argv[1]);import disc_image as d;"
                "d.to_iso(sys.argv[2],sys.argv[3],progress=lambda *_:os._exit(7))")
        done = subprocess.run([sys.executable, "-c", code, os.path.dirname(MODULE), source, self.out])
        self.assertEqual(done.returncode, 7)
        self.assertEqual(len([n for n in os.listdir(self.out) if n.endswith(".part")]), 1)
        self.assertEqual(self.content(di.to_iso(source, self.out)), ISO)
        self.assertEqual(sorted(os.listdir(self.out)), [".lock", "SLUS-20001.iso", "SLUS-20001.iso.json"])

    def test_the_same_file_twice_and_a_new_copy(self):
        source = self.write("a.bin", raw(ISO, 1))
        iso = di.to_iso(source, self.out)
        stamp = os.stat(iso).st_mtime_ns
        with mock.patch.object(di, "_convert", side_effect=AssertionError("made again")):
            self.assertEqual(di.to_iso(source, self.out), iso)
        self.assertEqual(di.to_iso(self.write("b.bin", raw(ISO, 2)), self.out), iso)
        self.assertEqual(os.stat(iso).st_mtime_ns, stamp, "an equal ISO keeps its time: the build stays current")
        with open(iso, "r+b") as stream:            # a damaged ISO is not used again
            stream.write(b"damaged")
        self.assertEqual(self.content(di.to_iso(source, self.out)), ISO)

    @unittest.skipUnless(os.name == "nt", "Windows keeps an open file")
    def test_an_iso_a_game_holds_open_stays(self):
        iso = di.to_iso(self.write("a.bin", raw(ISO, 1)), self.out)
        other = ISO[:-1] + b"!"
        with open(iso, "rb"):
            second = di.to_iso(self.write("b.bin", raw(other, 1)), self.out)
        self.assertEqual((os.path.basename(second), self.content(second)), ("SLUS-20001-2.iso", other))
        self.assertEqual(self.content(iso), ISO)

    def test_two_at_once(self):
        source, results = self.write("a.bin", raw(ISO, 1)), []
        with mock.patch.object(di, "PIECE", 1), mock.patch.object(di, "_convert", wraps=di._convert) as convert:
            threads = [threading.Thread(target=lambda: results.append(di.to_iso(source, self.out))) for _ in range(4)]
            [t.start() for t in threads]
            [t.join(30) for t in threads]
        self.assertEqual((len(results), len(set(results)), convert.call_count), (4, 1, 1))
        self.assertEqual(self.content(results[0]), ISO)


if __name__ == "__main__":
    unittest.main()
