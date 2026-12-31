# Tekken 4 Online 0.1.9 (beta)

New: a start file for Linux and the Steam Deck. **On Windows nothing changes, you can skip this update.**

The game itself did not change. **0.1.7, 0.1.8 and 0.1.9 play together,** also Linux with Windows.

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.9-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `Tekken4-Online-v0.1.9-Linux-x64.tar.gz` | Start **play-on-linux.sh**. It needs Proton, which Steam installs for free. |
| `OpenRecomp-Tekken4-v0.1.9.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

## Linux and the Steam Deck

Extract the file into a folder in your home folder and start `play-on-linux.sh` (right-click, "Run as a program", or
`bash play-on-linux.sh` in a terminal). It finds Proton by itself and opens the same launcher as on Windows.
Then choose your own ISO and press **BUILD GAME** once.

This is new. We tested it on Ubuntu 24.04 with GE-Proton and proton-cachyos in a virtual machine: the launcher, building
the game and playing. Real graphics cards, sound, controllers and the Steam Deck are not tested yet. Please tell us how it
goes, also when it works. More in `docs/LINUX_STEAM_DECK.md`.

## Update

In Tekken 4 Online, use **Check for updates**. In OpenRecomp-FGC, press **Update** at Tekken 4.
Your settings, saves and built game stay. In Tekken 4 Online you can play at once, without a new build.
OpenRecomp-FGC asks for **BUILD GAME** once after every update.
Updating from 0.1.6? Update OpenRecomp-FGC first, then Tekken 4, and build again.

## New here?

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA ISO (SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.
