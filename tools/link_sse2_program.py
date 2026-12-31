"""Links ps2EntryRunner-sse2.exe (the game's program for processors without SSE4.1) again from a finished build.

    python tools/link_sse2_program.py --build <work>\\T4\\deps\\ps2recomp\\out\\host-sse2 --version 0.1.11 --out <folder>

tools/build_release_runtime.py makes the build. Used for 0.1.11: the same compiled files, but without folding equal
functions (/OPT:NOICF), without a debug entry, and with version details. A virus scanner had wrongly reported the
0.1.7 to 0.1.10 file. The new file's SHA-1 belongs into tools/t4_buildid.py SAME_PROGRAM."""
import argparse
import re
import subprocess
from pathlib import Path

VCVARS = r"C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat"
DETAILS = '''1 24 "{manifest}"
1 VERSIONINFO
 FILEVERSION {numbers}
 PRODUCTVERSION {numbers}
 FILEFLAGSMASK 0x3fL
 FILEFLAGS 0x0L
 FILEOS 0x40004L
 FILETYPE 0x1L
 FILESUBTYPE 0x0L
BEGIN
  BLOCK "StringFileInfo"
  BEGIN
    BLOCK "040904b0"
    BEGIN
      VALUE "CompanyName", "Tekken 4 Online project"
      VALUE "FileDescription", "Tekken 4 Online: the game's program for processors without SSE4.1"
      VALUE "FileVersion", "{version}"
      VALUE "InternalName", "ps2EntryRunner-sse2"
      VALUE "LegalCopyright", "GPL-3.0, source code: github.com/TheWishin/Tekken4Recomp"
      VALUE "OriginalFilename", "ps2EntryRunner-sse2.exe"
      VALUE "ProductName", "Tekken 4 Online"
      VALUE "ProductVersion", "{version}"
    END
  END
  BLOCK "VarFileInfo"
  BEGIN
    VALUE "Translation", 0x409, 1200
  END
END
'''


def link_command(build, ninja):
    """The build's own link line of ps2EntryRunner, as Ninja runs it."""
    text = subprocess.run([ninja, "-C", str(build), "-t", "commands", "ps2EntryRunner"], capture_output=True, text=True, check=True).stdout
    line = next(l for l in reversed(text.splitlines()) if "lld-link.exe" in l and "ps2EntryRunner" in l)
    return re.search(r'("[^"]*lld-link\.exe"|\S*lld-link\.exe)', line)[1].strip('"'), line.split("lld-link.exe", 1)[1].lstrip('"').split(" && ")[0]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for name in ("build", "version", "out"):
        ap.add_argument("--" + name, required=True)
    ap.add_argument("--ninja", default="ninja")
    ap.add_argument("--vcvars", default=VCVARS)
    a = ap.parse_args()
    build, out = Path(a.build).resolve(), Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    manifest = build.parents[1] / "ps2xRuntime/src/ps2EntryRunner.manifest"
    rc, res, exe = out / "details.rc", out / "details.res", out / "ps2EntryRunner-sse2.exe"
    rc.write_text(DETAILS.format(manifest=str(manifest).replace("\\", "\\\\"), version=a.version,
                                 numbers=",".join((a.version.split(".") + ["0"] * 4)[:4])), encoding="utf-8")
    lld, args = link_command(build, a.ninja)
    for pattern, new in ((r"/out:\S+", f'"/out:{exe}"'), (r"/implib:\S+", f'"/implib:{out / "ps2EntryRunner.lib"}"'),
                         (r"\S+ps2EntryRunner\.rc\.res", f'"{res}"')):
        args, n = re.subn(pattern, lambda _: new, args)
        assert n == 1, pattern
    args = re.sub(r" /pdb:\S+| /debug\b| /INCREMENTAL\b(?!:)", "", args) + " /INCREMENTAL:NO /OPT:REF /OPT:NOICF"
    go = out / "link.cmd"
    go.write_text(f'@call "{a.vcvars}" >nul 2>&1\n@rc /nologo /fo "{res}" "{rc}" || exit /b 3\n@"{lld}" {args}\n')
    subprocess.run(["cmd", "/d", "/c", str(go)], cwd=build, check=True)
    print(exe, exe.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
