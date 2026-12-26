"""Build Tekken 4 Online.exe on a PC with MSVC and Windows SDK installed."""
import argparse
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import tempfile

STUB = Path(__file__).resolve().parents[1] / "launcher" / "stub"


def icon():
    """Draw a white 4 with a red crossbar on a dark rounded square, no fonts or assets."""
    sizes = (16, 32, 48, 64, 128)
    entries = bytearray(struct.pack("<HHH", 0, 1, len(sizes)))
    data = bytearray()
    for n in sizes:
        image = bytearray(struct.pack("<IiiHH6I", 40, n, 2*n, 1, 32, 0, 4*n*n, 0, 0, 0, 0))
        for row in reversed(range(n)):
            for col in range(n):
                x, y = (col + 0.5) / n, (row + 0.5) / n
                dx, dy = max(abs(x - 0.5) - 0.31, 0), max(abs(y - 0.5) - 0.31, 0)
                if dx*dx + dy*dy > 0.17**2:
                    image.extend((0, 0, 0, 0))
                elif 0.15 <= x <= 0.84 and 0.54 <= y < 0.69:
                    image.extend((53, 66, 245, 255))
                elif (0.56 < x < 0.72 and 0.13 < y < 0.86 or
                      0.13 < y < 0.54 and 0.64 < x + 0.9*y < 0.84):
                    image.extend((250, 250, 250, 255))
                else:
                    image.extend((47, 30, 24, 255))
        image.extend(bytes(((n + 31) // 32) * 4 * n))
        entries.extend(struct.pack("<4BHHII", n, n, 0, 0, 1, 32, len(image), 6 + 16*len(sizes) + len(data)))
        data.extend(image)
    return entries + data


def build(version, output):
    version = version.removeprefix("v")
    parts = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:-[a-zA-Z0-9.]+)?", version)
    if not parts:
        raise ValueError("Expected a version such as 0.1.7-beta")
    numeric = ",".join(parts.groups()) + ",0"
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    setup = ""
    if not shutil.which("cl.exe") or not shutil.which("rc.exe"):
        vs = Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        install = subprocess.check_output([vs, "-latest", "-products", "*", "-requires",
                                           "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                                           "-property", "installationPath", "-utf8"]).decode("utf8").strip()
        vcvars = Path(install) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat"
        setup = f'call "{vcvars}" >nul && '
    with tempfile.TemporaryDirectory() as scratch:
        work = Path(scratch)
        for name in ("t4_stub.c", "t4_stub.manifest"):
            shutil.copyfile(STUB / name, work / name)
        (work / "t4.ico").write_bytes(icon())
        (work / "t4.rc").write_text(f'''#include <windows.h>
1 ICON "t4.ico"
1 RT_MANIFEST "t4_stub.manifest"
1 VERSIONINFO
 FILEVERSION {numeric}
 PRODUCTVERSION {numeric}
 FILEOS VOS_NT_WINDOWS32
 FILETYPE VFT_APP
BEGIN
 BLOCK "StringFileInfo"
 BEGIN
  BLOCK "040904b0"
  BEGIN
   VALUE "FileDescription", "Tekken 4 Online launcher"
   VALUE "FileVersion", "{version}"
   VALUE "OriginalFilename", "Tekken 4 Online.exe"
   VALUE "ProductName", "Tekken 4 Online"
   VALUE "ProductVersion", "{version}"
  END
 END
 BLOCK "VarFileInfo"
 BEGIN
  VALUE "Translation", 0x409, 1200
 END
END
''', encoding="ascii")
        subprocess.run(setup + "rc.exe /nologo t4.rc && "
                       "cl.exe /nologo /MT /O2 /W4 /guard:cf t4_stub.c t4.res /link "
                       "/SUBSYSTEM:WINDOWS /MANIFEST:NO /DYNAMICBASE /NXCOMPAT /GUARD:CF user32.lib",
                       shell=True, cwd=work, check=True)
        shutil.copyfile(work / "t4_stub.exe", output)
    return output


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True)
    parser.add_argument("--output", type=Path, default=Path("build/Tekken 4 Online.exe"))
    args = parser.parse_args()
    print(build(args.version, args.output))
