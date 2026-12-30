"""Offline OpenRecomp-FGC release input for package_release.

Mirror openrecomp/updater.py's production channel and tools/make_release.py's
program layout. No code from the supplied folder is imported or executed.
"""
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import sys
import zipfile

from release_payload import digest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "launcher"))
import release_sig

VERSION = "v0.1.12"
ARCHIVE = f"OpenRecomp-{VERSION}.zip"
CHANNEL = "openrecomp-fgc"
PUBLIC_KEY = bytes.fromhex("155380e01c2fd2b5b13bc4a6f3590402294db672a2ffb5c20afb402d5b0987f1")
PROGRAM = "OpenRecomp-FGC/"
FOLDERS = {"portable", "openrecomp", "games", "docs"}
FILES = {"LICENSE", "README.md", "requirements.txt", "run.cmd", "release.json"}
# run.cmd also checks python.exe before it selects the portable runtime.
REQUIRED = {"portable/python.exe", "portable/pythonw.exe", "portable/python312._pth",
            "openrecomp/__main__.py", "openrecomp/app.py"}
START_TEXTS = {"START_HERE.txt", "START_HIER.txt"}
START_CMD = "Start OpenRecomp-FGC.cmd"
MAX_ZIP = 1024 ** 3
DEVICES = ({"CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"}
           | {f"{p}{n}" for p in ("COM", "LPT") for n in "0123456789\u00b9\u00b2\u00b3"})


def _read(path, limit):
    if not path.is_file() or path.stat().st_size > limit:
        raise ValueError(f"Missing or oversized launcher input: {path.name}")
    return path.read_bytes()


def _verify_signature(raw, sums):
    envelope = json.loads(raw)
    message = f"OpenRecomp-FGC release signature v1\n{CHANNEL}\n{VERSION}\n".encode("ascii") + sums
    if (not isinstance(envelope, dict) or envelope.get("algorithm") != "ed25519"
            or envelope.get("channel") != CHANNEL or envelope.get("version") != VERSION
            or envelope.get("key_id") != release_sig.key_id(PUBLIC_KEY)
            or not isinstance(envelope.get("signature"), str)
            or not release_sig.verify(PUBLIC_KEY, message, bytes.fromhex(envelope["signature"]))):
        raise ValueError("Invalid OpenRecomp-FGC release signature")


def _verify_layout(z):
    seen, paths, total = set(), set(), 0
    files, parents = set(), set()
    for entry in z.infolist():
        name = entry.filename
        parts = name.removesuffix("/").split("/")
        mode = stat.S_IFMT(entry.external_attr >> 16)
        if (name != entry.orig_filename or "\\" in name or re.search(r'[<>:"|?*\x00-\x1f]', name)
                or any(not p or p.endswith((".", " ")) or p.split(".")[0].upper() in DEVICES for p in parts)
                or mode not in (0, stat.S_IFREG, stat.S_IFDIR) or entry.external_attr & 0x400
                or entry.flag_bits & 1 or name.rstrip("/").casefold() in seen):
            raise ValueError("Unsafe or duplicate launcher entry: " + name)
        seen.add(name.rstrip("/").casefold())
        total += entry.file_size
        if len(seen) > 100000 or total > 3 * MAX_ZIP or entry.file_size > MAX_ZIP:
            raise ValueError("Launcher archive exceeds size limits")
        if name in START_TEXTS or name == PROGRAM:
            continue
        if not name.startswith(PROGRAM):
            raise ValueError("Unexpected launcher entry: " + name)
        if parts[1] in FOLDERS:
            if len(parts) == 2 and not entry.is_dir():
                raise ValueError("Expected a launcher folder: " + name)
        elif len(parts) != 2 or parts[1] not in FILES or entry.is_dir():
            raise ValueError("Unexpected launcher entry: " + name)
        parents.update("/".join(parts[:i]).casefold() for i in range(2, len(parts)))
        if not entry.is_dir():
            files.add(name.casefold())
            paths.add(name[len(PROGRAM):])
    if files & parents:
        raise ValueError("Launcher file and folder names collide")
    if (not (FILES | REQUIRED) <= paths or {p.split("/")[0] for p in paths} != FOLDERS | FILES
            or not START_TEXTS <= set(z.namelist())):
        raise ValueError("Missing launcher files")
    manifest = json.loads(z.read(PROGRAM + "release.json"))
    if (not isinstance(manifest, dict) or manifest.get("project") != CHANNEL
            or manifest.get("channel") != CHANNEL or manifest.get("version") != VERSION):
        raise ValueError("Wrong project, channel or version in launcher release.json")
    if bad := z.testzip():
        raise ValueError("Bad launcher CRC: " + bad)


@dataclass(frozen=True)
class Launcher:
    # Copy only the snapshot whose checksum was verified, even if the release folder changes later.
    data: bytes
    unsigned: bool

    def add_to(self, out, version, receipt):
        # tools/bundle carries the three T4-specific files from OpenRecomp-FGC's
        # tools/t4_test_bundle.py. Its standalone launcher zip explains a different installation.
        for name in sorted(START_TEXTS | {START_CMD}):
            text = (HERE / "bundle" / name).read_text(encoding="utf-8")
            out.writestr(name, text.replace("\n", "\r\n") if name == START_CMD else text)
        note = ("OpenRecomp-FGC + Tekken 4 (build notes)\n"
                "Tekken 4: the T4 folder\n"
                "Tekken 5 DR: install it in the launcher (Tekken 5 > Install)\n"
                f"OpenRecomp-FGC {VERSION} (zip SHA256 {hashlib.sha256(self.data).hexdigest()})\n"
                f"T4 source SHA256SUMS {digest(receipt)} (USA SLUS-20328)\n"
                f"T4 release tag: v{version}\n")
        if self.unsigned:
            note += "REHEARSAL ONLY. Unsigned OpenRecomp-FGC launcher. Do not publish.\n"
        out.writestr("BUNDLE.txt", note)
        with zipfile.ZipFile(io.BytesIO(self.data)) as src:
            for entry in src.infolist():
                if entry.filename.startswith(PROGRAM) and not entry.is_dir():
                    out.writestr(entry.filename, src.read(entry))


def checked_launcher(folder, *, rehearsal=False):
    folder = Path(folder)
    sums = _read(folder / "SHA256SUMS", 65536)
    signature = folder / "SHA256SUMS.sig"
    unsigned = not os.path.lexists(signature)
    if unsigned and not rehearsal:
        raise ValueError("Missing launcher SHA256SUMS.sig (unsigned input requires --rehearsal)")
    if not unsigned:
        _verify_signature(_read(signature, 4096), sums)
    checksums = {}
    for line in sums.decode("ascii").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  ([^/\\]+)", line)
        if not match or match[2] in checksums:
            raise ValueError("Malformed or duplicate launcher SHA256SUMS entry")
        checksums[match[2]] = match[1]
    data = _read(folder / ARCHIVE, MAX_ZIP)
    if checksums.get(ARCHIVE) != hashlib.sha256(data).hexdigest():
        raise ValueError(f"Launcher SHA256SUMS does not match {ARCHIVE}")
    # The installer is not bundled. If the complete release folder was supplied,
    # verify its installer checksums too, without requiring these optional files.
    for kind in ("Setup", "Full-Setup"):
        setup = folder / f"OpenRecomp-FGC-{kind}-{VERSION[1:]}.exe"
        if setup.exists() and checksums.get(setup.name) != digest(setup):
            raise ValueError(f"Launcher SHA256SUMS does not match {setup.name}")
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        _verify_layout(z)
    status = "REHEARSAL ONLY. Unsigned launcher. Do not publish." if unsigned else "Signature verified."
    print(f"OpenRecomp-FGC {VERSION}: {status} SHA256SUMS and layout verified.", flush=True)
    return Launcher(data, unsigned)
