# Tekken 4 Online 0.1.11 (beta)

A small update against a false virus alarm. Everything else is as in 0.1.10.

One of our programs, `ps2EntryRunner-sse2.exe`, was wrongly reported by Windows Defender's guess on some PCs. It is the
game's program for old processors without SSE4.1, but it is in every download. It is built new now, from the same code.
We checked every program of ours in this package at VirusTotal before the release, and none was reported.

**0.1.7 to 0.1.11 all play together,** also Linux with Windows.

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.11-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `Tekken4-Online-v0.1.11-Linux-x64.tar.gz` | Start **play-on-linux.sh**. It needs Proton, which Steam installs for free. |
| `OpenRecomp-Tekken4-v0.1.11.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

## Update

In Tekken 4 Online, use **Check for updates**. In OpenRecomp-FGC, press **Update** at Tekken 4.
Your settings, saves and built game stay. In Tekken 4 Online you can play at once, without a new build.
Only a PC with an old processor without SSE4.1 is asked for **BUILD GAME** once.
OpenRecomp-FGC asks for **BUILD GAME** once after every update.
Updating from 0.1.6? Update OpenRecomp-FGC first, then Tekken 4, and build again.

If Windows Defender still reports a file: do not allow it by hand. Please send us its name with a screenshot.

## New here?

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA disc image (ISO or BIN/CUE, SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.
