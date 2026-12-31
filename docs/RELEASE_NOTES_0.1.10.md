# Tekken 4 Online 0.1.10 (beta)

New: **your disc image can be an ISO or a BIN/CUE.** If your ISO already works, you can skip this update.

The game itself did not change. **0.1.7 to 0.1.10 all play together,** also Linux with Windows.

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.10-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `Tekken4-Online-v0.1.10-Linux-x64.tar.gz` | Start **play-on-linux.sh**. It needs Proton, which Steam installs for free. |
| `OpenRecomp-Tekken4-v0.1.10.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

## ISO or BIN/CUE

On **Build**, press **Browse** and choose your `.iso`, `.cue` or `.bin` file.
From a `.cue` or `.bin`, the launcher makes an ISO in the game's own folder. That needs about 3 GB of free space.
Your files stay as they are. After that the game only needs the new ISO.

OpenRecomp-FGC can do the same from version 0.1.13.

## Linux

Updating inside the launcher now also works when the game is in a folder that Steam's Proton shows as a drive of its own.
Real graphics cards, sound, controllers and the Steam Deck are still not tested by us. Please tell us how it goes, also
when it works. More in `docs/LINUX_STEAM_DECK.md`.

## Update

In Tekken 4 Online, use **Check for updates**. In OpenRecomp-FGC, press **Update** at Tekken 4.
Your settings, saves and built game stay. In Tekken 4 Online you can play at once, without a new build.
OpenRecomp-FGC asks for **BUILD GAME** once after every update.
Updating from 0.1.6? Update OpenRecomp-FGC first, then Tekken 4, and build again.

## New here?

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA disc image (SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.
