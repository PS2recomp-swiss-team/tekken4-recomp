"""Makes the ISO of a disc copy that is a .cue/.bin pair or a .bin alone: only the 2,048 data bytes of every sector.

to_iso(path, folder) -> path of the ISO in folder, named after the disc's serial. The player's files are only read.
Standard library only; the same code is in OpenRecomp-FGC and in the PlayStation 2 games' launcher.
"""
import contextlib
import errno
import json
import os
import re
import shutil
import time

SYNC = b"\x00" + b"\xff" * 10 + b"\x00"
RAW, DATA = 2352, 2048
OFFSET = {1: 16, 2: 24}                   # sector mode -> where its data starts
PIECE = 1700                              # sectors in one read: 4 MB
SPARE = 16 * 1024 * 1024                  # free space that stays on the drive
KINDS = ("not_disc", "bin_missing", "no_space", "unreadable", "changed", "cancelled", "no_write")
EXTENSIONS = (".cue", ".bin")


class DiscImageError(Exception):
    """kind: one of KINDS. boot: the disc's program ("SLUS_200.01") when it was found; needed: bytes to free."""

    def __init__(self, kind, detail="", boot="", needed=0):
        super().__init__(detail or kind)
        self.kind, self.boot, self.needed = kind, boot, needed


def convertible(path):
    return os.fspath(path).lower().endswith(EXTENSIONS)


def inside(path, folder):
    return os.path.normcase(os.path.dirname(os.path.abspath(path))) == os.path.normcase(os.path.abspath(folder))


# ---------------------------------------------------------------- the .cue
def _frames(text):
    minutes, seconds, frames = (int(n) for n in text.split(":"))
    return (minutes * 60 + seconds) * 75 + frames


def _cue_track(cue):
    """(file name, first sector, sector after the last or None) of the first data track."""
    try:
        with open(cue, "rb") as stream:
            raw = stream.read(1 << 20)
    except OSError as error:
        raise DiscImageError("unreadable", str(error)) from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252", "replace")
    name, found, start, end = "", "", None, None
    for line in text.splitlines():
        words = line.split(None, 1)
        if len(words) < 2:
            continue
        word, rest = words[0].upper(), words[1].strip()
        if word == "FILE":
            if found:
                break
            match = re.match(r'"([^"]*)"|(.+?)(?:\s+(?:BINARY|MOTOROLA|WAVE|MP3|AIFF))?$', rest, re.I)
            name = (match.group(1) or match.group(2) or "").strip() if match else ""
        elif word == "TRACK" and name and not found and not rest.upper().endswith("AUDIO"):
            found = name
        elif word == "INDEX" and found:
            match = re.match(r"(\d+)\s+(\d+:\d+:\d+)", rest)
            if match and start is not None:
                end = _frames(match.group(2))            # the next track of the same file starts here
                break
            if match and int(match.group(1)) == 1:
                start = _frames(match.group(2))
    if not found:
        raise DiscImageError("not_disc", "no data track in the .cue")
    return found, start or 0, end


def _cue_bin(cue, name):
    """The file the .cue names, in the .cue's own folder; renamed: the .bin of the .cue's name or the only one."""
    folder = os.path.dirname(os.path.abspath(cue))
    name = name.replace("\\", "/")
    if name.startswith("/") or re.match(r"[A-Za-z]:", name):
        name = name.rsplit("/", 1)[-1].split(":")[-1]    # a path of another PC
    path = os.path.normpath(os.path.join(folder, name)) if name else ""
    if path and os.path.isfile(path):
        return path
    try:
        bins = [n for n in os.listdir(folder) if n.lower().endswith(".bin") and os.path.isfile(os.path.join(folder, n))]
    except OSError:
        bins = []
    stem = os.path.splitext(os.path.basename(cue))[0].lower()
    own = [n for n in bins if os.path.splitext(n)[0].lower() == stem]
    if len(own or bins) == 1:
        return os.path.join(folder, (own or bins)[0])
    raise DiscImageError("bin_missing", os.path.basename(name))


# ---------------------------------------------------------------- the sectors
class _Source:
    """The data track of an open file: layout (sector size, mode), first sector and number of sectors."""

    def __init__(self, stream, start=0, end=None):
        self.stream = stream
        total = os.fstat(stream.fileno()).st_size
        stream.seek(start * RAW)
        head = stream.read(16)
        if head[:12] == SYNC and len(head) == 16:
            self.sector, self.mode = RAW, head[15]
            if self.mode not in OFFSET:
                raise DiscImageError("not_disc", "sector mode %d" % self.mode)
        else:
            self.sector, self.mode = DATA, 0
        self.first = start * self.sector
        size = min(total, end * self.sector) if end else total
        self.count, rest = divmod(max(0, size - self.first), self.sector)
        volume = self.read(16)
        if volume[1:6] != b"CD001":
            raise DiscImageError("not_disc", "no CD001")
        if rest:
            raise DiscImageError("unreadable", "the file ends inside a sector")
        self.whole = self.sector == DATA and not self.first and size == total      # an ISO with another name
        self.boot = self._boot(volume)

    def read(self, number, count=1):
        """The data of `count` sectors; every sector's sync and mode is checked. Short at the end of the file."""
        self.stream.seek(self.first + number * self.sector)
        raw = self.stream.read(count * self.sector)
        if self.sector == DATA:
            return raw
        if len(raw) != count * RAW:
            return b""
        at, view, out = OFFSET[self.mode], memoryview(raw), []
        for pos in range(0, len(raw), RAW):
            # Mode 2: bit 5 of the subheader marks form 2, a sector without the 2,048 bytes of an ISO.
            if raw[pos:pos + 12] != SYNC or raw[pos + 15] != self.mode or (self.mode == 2 and raw[pos + 18] & 0x20):
                raise DiscImageError("unreadable", "damaged sector %d" % (number + pos // RAW))
            out.append(view[pos + at:pos + at + DATA])
        return b"".join(out)

    def _boot(self, volume):
        """The program SYSTEM.CNF starts, "SLUS_200.01"; "" for a disc without one."""
        with contextlib.suppress(DiscImageError, IndexError):
            place, size = int.from_bytes(volume[158:162], "little"), int.from_bytes(volume[166:170], "little")
            table, pos = self.read(place, min(64, (size + DATA - 1) // DATA)), 0
            while pos < len(table):
                length = table[pos]
                if not length:
                    pos = (pos // DATA + 1) * DATA
                    continue
                entry = table[pos:pos + length]
                if entry[33:33 + entry[32]].split(b";")[0].upper() == b"SYSTEM.CNF":
                    text = self.read(int.from_bytes(entry[2:6], "little"))[:int.from_bytes(entry[10:14], "little")]
                    match = re.search(rb"BOOT2\s*=\s*cdrom0:[^A-Z]*([A-Z]{4}_\d{3}\.\d\d)", text, re.I)
                    return match.group(1).decode("ascii").upper() if match else ""
                pos += length
        return ""


def _locate(path):
    if os.fspath(path).lower().endswith(".cue"):
        name, start, end = _cue_track(path)
        return _cue_bin(path, name), start, end
    return os.path.abspath(path), 0, None


def probe(path):
    """(boot name or "", bytes its ISO has) of a .cue, .bin or .iso. Reads a few sectors; DiscImageError else."""
    path, start, end = _locate(path)
    try:
        with open(path, "rb") as stream:
            source = _Source(stream, start, end)
            return source.boot, source.count * DATA
    except OSError as error:
        raise DiscImageError("unreadable", str(error)) from None


# ---------------------------------------------------------------- the folder
@contextlib.contextmanager
def _locked(folder, cancelled):
    """One conversion at a time in this folder, also between two launchers; a crash frees it (the system does)."""
    with open(os.path.join(folder, ".lock"), "a+b") as stream:
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    stream.seek(0)
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as error:
                if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                    raise
                if cancelled and cancelled():
                    raise DiscImageError("cancelled") from None
                time.sleep(.1)
        try:
            yield
        finally:
            if os.name == "nt":
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _stamp(path):
    try:
        info = os.stat(path)
        return [info.st_size, info.st_mtime_ns]
    except OSError:
        return None


def _record(iso):
    try:
        with open(iso + ".json", encoding="utf-8") as stream:
            value = json.load(stream)
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError):
        return {}


def _same_bytes(one, two):
    try:
        if os.path.getsize(one) != os.path.getsize(two):
            return False
        with open(one, "rb") as a, open(two, "rb") as b:
            while True:
                left = a.read(1 << 22)
                if left != b.read(1 << 22):
                    return False
                if not left:
                    return True
    except OSError:
        return False


def _publish(part, folder, name):
    """part becomes folder/name.iso. An equal one stays (its time names a finished build); one that a running game
    holds open stays too, and the new one gets the next number."""
    for number in range(1, 10):
        target = os.path.join(folder, name + ("" if number == 1 else "-%d" % number) + ".iso")
        if _same_bytes(part, target):
            os.unlink(part)
            return target
        for attempt in range(10):                       # a virus scanner may hold the new file for a moment
            try:
                os.replace(part, target)
                return target
            except PermissionError:
                if os.path.exists(target) and attempt > 2:
                    break
                time.sleep(.3)
    raise PermissionError(errno.EACCES, "the ISO cannot be renamed", part)


def _convert(source, part, progress, cancelled):
    with open(part, "wb") as out:
        done = 0
        while done < source.count:
            if cancelled and cancelled():
                raise DiscImageError("cancelled")
            number = min(PIECE, source.count - done)
            try:
                data = source.read(done, number)
            except OSError as error:
                raise DiscImageError("unreadable", str(error)) from None
            if len(data) != number * DATA:
                raise DiscImageError("unreadable", "the file is shorter than before")
            out.write(data)
            done += number
            if progress:
                progress(done * DATA, source.count * DATA)
        out.flush()
        os.fsync(out.fileno())
    if os.path.getsize(part) != source.count * DATA:
        raise OSError(errno.EIO, "the ISO was not written completely")


def to_iso(path, folder, wanted_size=0, progress=None, cancelled=None):
    """The ISO of the disc copy `path` (.cue or .bin), in `folder`. DiscImageError(kind) when that is not possible.

    wanted_size: bytes the right ISO has; another disc is refused before anything is written. progress(done, total)
    in bytes; cancelled() -> True stops. A file that is an ISO already is not copied: it gets a second name in
    `folder` (a hard link), or is returned as it is when the drive cannot do that."""
    binary, start, end = _locate(os.path.abspath(path))
    before = _stamp(binary)
    try:
        stream = open(binary, "rb")
    except OSError as error:
        raise DiscImageError("bin_missing" if isinstance(error, FileNotFoundError) else "unreadable", str(error)) from None
    with stream:
        try:
            source = _Source(stream, start, end)
        except OSError as error:
            raise DiscImageError("unreadable", str(error)) from None
        size = source.count * DATA
        if wanted_size and size != wanted_size:
            raise DiscImageError("not_disc", "%d bytes instead of %d" % (size, wanted_size), boot=source.boot)
        if source.whole and binary.lower().endswith(".iso"):
            return binary
        name = source.boot.replace("_", "-").replace(".", "") or "disc"
        folder = os.path.abspath(folder)
        try:
            os.makedirs(folder, exist_ok=True)
            with _locked(folder, cancelled):
                return _make(source, binary, [os.path.normcase(binary), start] + (before or []), folder, name,
                             progress, cancelled)
        except OSError as error:
            if source.whole:
                return binary
            full = error.errno == errno.ENOSPC or getattr(error, "winerror", 0) in (39, 112)
            raise DiscImageError("no_space" if full else "no_write", str(error), needed=size if full else 0) from None


def _make(source, binary, made_from, folder, name, progress, cancelled):
    size = source.count * DATA
    for left in sorted(os.listdir(folder)):
        path = os.path.join(folder, left)
        if left.endswith(".part"):                      # of a crash or a closed launcher: we hold the lock
            with contextlib.suppress(OSError):
                os.unlink(path)
        elif left.lower().endswith(".iso"):
            if source.whole and os.path.samefile(path, binary):
                return path
            record = _record(path)
            if record.get("source") == made_from and record.get("iso") == _stamp(path) and os.path.getsize(path) == size:
                return path                             # made from this very file before
    part = os.path.join(folder, "%s-%d.part" % (name, os.getpid()))
    if not source.whole and shutil.disk_usage(folder).free < size + SPARE:
        raise DiscImageError("no_space", needed=size + SPARE)
    try:
        if source.whole:
            os.link(binary, part)
            return _publish(part, folder, name)
        _convert(source, part, progress, cancelled)
        if _stamp(binary) != made_from[2:]:
            raise DiscImageError("changed")
        iso = _publish(part, folder, name)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(part)
    with contextlib.suppress(OSError):                  # without the note the next choice only converts again
        with open(iso + ".json", "w", encoding="utf-8") as stream:
            json.dump(dict(source=made_from, iso=_stamp(iso)), stream)
    return iso
