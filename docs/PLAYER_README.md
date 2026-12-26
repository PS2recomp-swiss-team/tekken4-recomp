# Tekken 4 for the PC (0.1.7-beta)

Tekken 4 (PlayStation 2, USA) as a native Windows program, made with PS2Recomp. The game's code is translated
to C++ and built on your PC from your own disc image. This folder holds **no game data**: no disc files, no game
code, no BIOS.

This is a beta: for players who want the new things early and tell us what breaks.

## What you need

- Your own Tekken 4 disc image: **USA, SLUS-20328**, as an `.iso` file. Other versions (Europe, Japan) and other
  games are refused. No BIOS is needed.
- Windows 10 or 11, 64-bit, 4 GB of memory. The first build needs about 3.5 GB of free space on the drive of this
  folder.
- A graphics card with OpenGL 3.3 or newer.
- Speed was measured with stand-ins on a fast PC. A 4-core processor from about 2012-2014 can drop below 60 fps
  on heavy stages (Mall, Arena, Building). **Estimate for a safer choice:** 6 cores from about 2018, or 4 cores
  from about 2016 with a high clock. This is not a measured minimum for real old PCs.

Everything else is in this folder: Python and the compiler (clang-cl, lld-link). You install nothing, and the
build downloads nothing.

## Start and build

Extract the complete Windows zip to a folder you can write to. Open **Tekken 4 Online.exe**.
The same launcher also opens from `Tekken4.cmd`.

1. On **Build**, choose **Browse** and select your own Tekken 4 USA (SLUS-20328) ISO.
2. Press **BUILD GAME**. The first build takes a few minutes. Keep the ISO in place for data and sound.
3. Choose **Play offline** for local modes. Use **Set up controllers…** there or in **Settings**.
   Set buttons separately for each player. Online, only the player 1 controls are used.

## Play online

Open **Play online**. Sign in with your T5DR Online account, create an account or play as a guest.
If this PC has a saved T5DR session, use **Use my T5DR Online login** on the official server.
On a shared PC, turn off **Remember me**. Log out before leaving.

Choose **Quick Match** for a casual game. **Ranked** needs an account.
You can also open or join a room, challenge a player or invite a friend. The server decides
which features are available. Use **Check my connection** if you have trouble connecting.

Check the ping and accept before time runs out. Pick a fighter in the game.
Return to the launcher to see the result. Accept a rematch or start a new search.
Players using OpenRecomp-FGC share this lobby. Both sides need a compatible game build.

## Update

In a standalone copy press **Check for updates** in the header. Finish playing and building before
you install. The launcher checks the signed download, then restarts. Keep your game, saves, settings
and ISO in place. Rebuild if prompted. If you use a managed bundle, update through its launcher.
For a manual installation use a new, empty folder. Do not extract over an older release.

## Play by IP

Open **Play online** and **Play by IP**. Direct matches do not require a login.
One player hosts, the other joins.

1. **Same version on both PCs.** Build from your own USA disc images and compare build IDs.
2. **The host makes the port reachable.** The game uses **UDP port 7400** (you can change it; it must be the same
   on both PCs).
   - Over the internet: only the host forwards UDP 7400 in the router to this PC. The joiner forwards nothing.
   - With a shared VPN (Tailscale, ZeroTier, Radmin VPN): no forwarding at all. Use the VPN address.
   - If your internet line has no public IPv4 address of its own (DS-Lite, CGNAT; often cable and mobile
     internet), forwarding cannot work: use a VPN.
3. **The host tells the joiner the address.** Play by IP shows this PC's address on your network or VPN.
   Over the internet the joiner needs the host's public IPv4 address instead: your router's status page shows it.
   Share it only with your opponent: a direct host has no password, and the first game of the same version that
   reaches the port during the wait plays with you.
4. **Same box on both PCs:** "Start at VS character select" must be ticked on both, or off on both.
5. **Both press START ONLINE at about the same time.** Host: choose Host. Joiner: choose Join and type the host's
   address: four numbers with dots, as the host told you; add `:7400` (a colon and the port) if you like. Each PC
   first checks its game files (this can take a few minutes); then each waits up to 300 seconds for the other.
6. **Windows Firewall asks twice:** first for Python (the connection check), then for the game
   (`ps2EntryRunner.exe`). Allow both.
7. With the box ticked, both games go to VS character select by themselves (about 20 seconds); then each player
   picks a fighter.
   Sound is always on online.
8. To leave, close the game window (if it stays open, click its X again): the other game notices at once.
   **Stop session** ends the game at once; the other game then notices after about 20 seconds. Each new match or opponent is a new start on both PCs.

Play by IP shows what happens. If the two games are not the same version, or the box differs, it says so.
If the other game did not answer, check the address, the port, the router forwarding and the firewall, then start
again on both PCs. If the two games went out of sync: close both and send us the logs of both PCs.

Both players should use the launcher for direct play. A mix with OpenRecomp-FGC's Direct IP page has not been
tested.

## Settings and switches

In the launcher, tab **Settings**: internal resolution (Low or Lowest on old PCs), widescreen 16:9 (F9 in the
game), anti-aliasing, fullscreen (F11 or Alt+Enter in the game), sound.

Switches for special cases: set them in a command window before you start the launcher, for example
`set TEKKEN4_WS_CULL=0` and then `Tekken4.cmd`.

| Switch | What it does |
|---|---|
| `TEKKEN4_WS_CULL=0` | Widescreen offline: the old 4:3 culling, objects at the sides pop in again (default: on) |
| `TEKKEN4_THREAD_PLACE=0` | 2-core PCs: Windows places the game's threads as before 0.1.6-beta (default: on) |
| `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` | Holds the intro's sound until its first scene |

**Old graphics chips:** if the PC has no OpenGL 4.3, the game now starts on OpenGL 3.3 by itself (for example Intel
HD 2500 / 4000). New, not yet run on a real old graphics chip: please report. Use Native, Low or Lowest there. Below
OpenGL 3.3 (Intel HD 2000 / 3000) the game says it cannot draw on this PC and ends.

## Logs

- `logs\launcher\last_run.log`: the last game or online session started from the launcher (the Open last log
  and Open session log buttons).
- `logs\launcher\previous_run.log`: the run before that, kept when you start again.
- `logs\net\play_host_...` and `logs\net\play_join_...`: one folder per online game (`net.log`, `rb_frames.log`).
- `logs\build_game.log`: the last build.
- `powershell -ExecutionPolicy Bypass -File tools\collect_test_logs.ps1` (in this folder, after closing the game)
  collects the logs as plain text into `test-results\`. In OpenRecomp-FGC: Tekken 4 > Collect logs.

Fight speed is recorded automatically about every 30 seconds and at fight end. After the game closes, the small
launcher gives a short result: 87 % speed means the fight ran slower than full speed (59.94 game frames a second).
The likely limit is a hint from CPU thread counters; it is not a measurement of GPU use. To report a problem,
press **Report a problem...** in **Play offline**, then save the report or send it to the developer. Its zip includes both launcher logs where present, with common
private paths and addresses removed.

Send them with a line on what you were doing. Never send your disc image, the `game` folder or save files.

More: `docs\RELEASE_NOTES_0.1.6-beta.md`, `docs\KNOWN_ISSUES.md`, `docs\LINUX_STEAM_DECK.md`,
`docs\THIRD_PARTY.md`.

## Licence

GPL-3.0, like PS2Recomp (see `LICENSE`). The network code is MIT. The programs and libraries in this folder keep
their own licences: `LICENSES\` and `docs\THIRD_PARTY.md`.

Tekken is a trademark of Bandai Namco Entertainment. This project is not affiliated with or endorsed by Bandai Namco.
