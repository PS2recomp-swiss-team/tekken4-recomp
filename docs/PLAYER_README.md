# Tekken 4 Online 0.1.7-beta

| Download | How to start |
|---|---|
| `Tekken4-Online-v0.1.7-Windows-x64.zip` | Open **Tekken 4 Online.exe**. No other launcher or tools needed. |
| `OpenRecomp-Tekken4-v0.1.7.zip` | Same game with OpenRecomp-FGC. Open **Start OpenRecomp-FGC.cmd**. |

RecompLauncher is a separate program by another team. Use the first zip with it.
Choose your ISO in setup. **Play** opens Tekken 4 Online.

**Updating from 0.1.6 in OpenRecomp-FGC?** Before updating, close both launchers.
If `T4\launcher\settings.json` exists, copy it to `T4\settings.json`. Back up any file already there.

## Build and play

Extract the whole zip into a new, empty folder you can write to.
On **Build**, choose your own **Tekken 4 USA ISO (SLUS-20328)** and press **BUILD GAME**.
Keep the ISO in place for data and sound. Python and the compiler are included.
The build runs locally and can take several minutes. No BIOS or game files are included.

Use Windows 10 or 11 x64 with 4 GB RAM, about 3.5 GB free space and OpenGL 4.3.
Older chips can try the OpenGL 3.3 fallback.

Choose **Play offline** for local modes. Use **Set up controllers** there or in **Settings**.
Save each player's buttons. Online you use player 1's controls. F11 or Alt+Enter toggles fullscreen.

## Play online

Sign in with a T5DR Online account, register or play as a guest. Outside managed setup, you can use
a saved T5DR session if offered. On a shared PC, turn off **Remember me** and log out when you leave.

Choose **Quick Match** or join a room. **Ranked** needs an account.
Check the ping and accept the offer. Pick a fighter in the game.
Return to the launcher for the result and rematch. Features depend on the server.

For **Play by IP**, one player hosts and the other enters the host's address.
Use the same port (UDP 7400 by default) and the same **Start at VS character select** setting.
The host forwards the port or both players use a shared VPN. Only share your address
with your opponent. There is no password. Start on both PCs at about the same time.

To leave, close the window. If it stays open, click its X again. On normal exit the other game notices at once.
After **Stop session** or a crash, the other player may wait about 20 seconds.

## Updates

Finish playing first. Use **Check for updates** in Tekken 4 Online or update through the
launcher that manages your install. Rebuild when asked. Both players need the same build.
For a manual update, extract into a fresh folder and keep your old saves and settings.

## Speed and reports

Tests used stand-ins on a fast PC. A 4-core processor from about 2012-2014 can drop below 60 fps
on heavy stages (Mall, Arena, Building). Try Low or Lowest in Settings.
A safer choice for 60 fps in fights (estimate) is 6 cores from about 2018, or 4 cores from about 2016 with a high clock.
This is an estimate, not a measured minimum: results on a real old PC may vary.

Use **Check my problem** for local checks. In **Report a problem**, save the report or choose to send it.
The Save problem report option lets you review the zip first. Never send your disc, saves or login files.
The latest logs are `logs\launcher\last_run.log` and `logs\launcher\previous_run.log`.
Fight speed below 100% means the game ran slowly. The likely limit is a hint from CPU counters.
See `docs\KNOWN_ISSUES.md` for troubleshooting and `docs\LINUX_STEAM_DECK.md` for Linux.

## Licence

GPL-3.0, like PS2Recomp (see `LICENSE`). The network code is MIT. The programs and libraries in this folder keep
their own licences: `LICENSES\` and `docs\THIRD_PARTY.md`.

Tekken is a trademark of Bandai Namco Entertainment. This project is not affiliated with or endorsed by Bandai Namco.
