# Tekken 4 Online 0.1.10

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

## Build and play

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA disc image (ISO or BIN/CUE, SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.

Use Windows 10 or 11 x64 with 4 GB RAM, about 3.5 GB free space and OpenGL 4.3.
Older chips can try the OpenGL 3.3 fallback.

Choose **Play offline** for local modes. Use **Set up controllers** there or in **Settings**.
Save each player's buttons. Online you use player 1's controls. F11 or Alt+Enter toggles fullscreen.

## Play online

Sign in with a T5DR Online account, register or play as a guest. Outside managed setup, you can use
a saved T5DR session if offered. On a shared PC, turn off **Remember me** and log out when you leave.

Choose **Quick match** or join a room. **Ranked match** needs an account.
Check the ping and accept the offer. Pick a fighter in the game.
Return to the launcher for the result and rematch. Features depend on the server.

For **Play by IP**, one player hosts and the other enters the host's address.
Use the same port (UDP 7400 by default) and the same choice for **Start at VS character select on both PCs**.
The host forwards the port or both players use a shared VPN. Only share your address
with your opponent. There is no password. Start on both PCs at about the same time.

To leave, close the window: the other game notices at once.
After **Stop session** or a crash, the other player may wait about 20 seconds.

## Updates

Finish playing first. Use **Check for updates** in Tekken 4 Online or update through the
launcher that manages your install. Rebuild when asked. Both players need the same build: 0.1.7 to 0.1.10 have the same one.
For a manual update, extract the new zip into a fresh folder. To keep your saves and settings, copy
`save\`, `game\disc\mc0`, `game\disc\mc1` and `launcher\settings.json` from the old folder into it,
then build again. In an OpenRecomp-FGC install the settings file is `settings.json` in the Tekken 4 folder.

## Speed and reports

Tests used stand-ins on a fast PC. A 4-core processor from about 2012-2014 can drop below 60 fps
on heavy stages (Mall, Arena, Building). Try Low or Lowest in Settings.
A safer choice for 60 fps in fights (estimate) is 6 cores from about 2018, or 4 cores from about 2016 with a high clock.
This is an estimate, not a measured minimum: results on a real old PC may vary.

Use **Check my problem...** for local checks. In **Report a problem...**, send the report or save it.
**Save report** lets you review the zip first. Never send your disc, saves or login files.
The latest logs are `logs\launcher\last_run.log` and `logs\launcher\previous_run.log`.
An online match from the lobby also writes `save\net.log` and `save\rb_frames.log`.
Fight speed below 100% means the game ran slowly. The likely limit is a hint from CPU counters.
See `docs\KNOWN_ISSUES.md` for troubleshooting and `docs\LINUX_STEAM_DECK.md` for Linux.

## Licence

GPL-3.0, like PS2Recomp (see `LICENSE`). The network code is MIT. The programs and libraries in this folder keep
their own licences: `LICENSES\` and `docs\THIRD_PARTY.md`.

Tekken is a trademark of Bandai Namco Entertainment. This project is not affiliated with or endorsed by Bandai Namco.
