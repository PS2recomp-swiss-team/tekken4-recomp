# Tekken 4 Online 0.1.10

Play Tekken 4 on Windows with your own USA disc image. Choose one download.

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.10-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `Tekken4-Online-v0.1.10-Linux-x64.tar.gz` | For Linux and the Steam Deck: start **play-on-linux.sh**. It needs Proton, which Steam installs for free. |
| `OpenRecomp-Tekken4-v0.1.10.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

`Tekken 4 Online.exe` is Python's own signed program under another name. It only opens the launcher.

Updating from 0.1.7, 0.1.8 or 0.1.9? They all play together. Your saves, settings and built game stay.
Only OpenRecomp-FGC asks you to press BUILD GAME once after an update.
Updating from 0.1.6? Update OpenRecomp-FGC first, then Tekken 4, and build again. Your settings stay.

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA disc image (ISO or BIN/CUE, SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.

## Status

This beta supports offline play, lobby matches and direct IP. Both players need 0.1.7 or later.
Speed varies by stage and PC. See the [player guide](docs/PLAYER_README.md) and [known issues](docs/KNOWN_ISSUES.md).

Windows 10 or 11 x64, 4 GB RAM and about 3.5 GB free space are required.
Use OpenGL 4.3 if available. The OpenGL 3.3 fallback has limited hardware testing.

Tests used stand-ins on a fast PC. A 4-core processor from about 2012-2014 can drop below 60 fps
on heavy stages (Mall, Arena, Building). Try Low or Lowest in Settings.
A safer choice for 60 fps in fights (estimate) is 6 cores from about 2018, or 4 cores from about 2016 with a high clock.
This is an estimate, not a measured minimum: results on a real old PC may vary.

## Building from source

The game uses [PS2Recomp](https://github.com/ran-j/PS2Recomp) to translate the US v1.00 executable to C++.
Use the [developer build guide](docs/E2E_BUILD.md) for a checkout. The download above includes its own tools.
See [project layout](docs/PROJECT_MAP.md), [launcher maintenance](docs/ONLINE_LAUNCHER.md)
and [release packaging](docs/RECOMPLAUNCHER.md).

## Thanks

- [ran-j/PS2Recomp](https://github.com/ran-j/PS2Recomp): the recompiler and runtime everything here builds on.
- [Waffle565/God-Of-War-Native-Port](https://github.com/Waffle565/God-Of-War-Native-Port): a reference port
  whose notes saved a lot of guesswork.
- [PCSX2](https://pcsx2.net/): the ground truth for how the hardware behaves.
- [chaoticgd/ghidra-emotionengine-reloaded](https://github.com/chaoticgd/ghidra-emotionengine-reloaded) and
  GhidraMCP.

## License

GPL-3.0, like PS2Recomp (the patches and overrides are derived from its code). See [LICENSE](LICENSE).
Copied components and unresolved provenance are listed in [docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
The VU1 generator (`tools/vu1/vu1n_gen.py`, from the God of War native port) is used under GPL-3.0 with its author's
permission (2026-11-10); it is not part of the player zip.
Tekken is a trademark of Bandai Namco Entertainment; this project is not affiliated with or endorsed by them.
