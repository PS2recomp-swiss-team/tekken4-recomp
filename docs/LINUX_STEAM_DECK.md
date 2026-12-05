# Tekken 4 on Linux and the Steam Deck (Proton, Wine)

Tekken 4 is a Windows program. The build, the direct-online check and Host / Join run on the Windows Python that
comes in this folder, so they need no PowerShell. A real Wine / Proton or Steam Deck build and game session has not
been tested by us yet; native Linux builds do not exist. Please tell us how it goes.

## Building inside a Wine / Proton prefix

Use the Windows Python, compiler, CMake and Ninja of this folder, in the same prefix as the launcher. Start in
Desktop mode and build from your own USA disc image (SLUS-20328). Windows paths given to the tools must be visible
in that prefix. Nothing is downloaded during the build.

From the Tekken 4 folder:

```text
python\python.exe -I tools/build_game.py -Iso "your US disc.iso" -WhatIf
python\python.exe -I tools/build_game.py -Iso "your US disc.iso"
python\python.exe -I tools/net_play.py -Host -Iso "your US disc.iso" -Port 7400 -PreflightTimeoutSeconds 300
python\python.exe -I tools/net_play.py -Join <host-IPv4> -Iso "your US disc.iso" -Port 7400 -PreflightTimeoutSeconds 300
```

`-WhatIf` is a dry run: it checks and writes only the log. Start the Windows interpreter through your Wine / Proton
environment. The small launcher is `python\pythonw.exe -I launcher\t4_launcher.pyw` (what `Tekken4.cmd` starts).
Both players need the same version and the same "Start at VS character select" setting (`-NoAutoVs` on both, or on
neither).

## PowerShell tools that remain

`tools\build_game.ps1` and `tools\net_play.ps1` only hand over to the Python tools. `tools\collect_test_logs.ps1`
is still a PowerShell script; without PowerShell, collect the folders under `logs\net\` yourself (see below).

## Playing and direct online

The game uses raylib / GLFW and OpenGL for the picture, miniaudio / WASAPI for sound, XInput and raylib gamepads for
controls and Winsock for online play. The table says what we expect from the code; none of it is measured on Linux.

| Part | Expected under Wine / Proton |
|---|---|
| Picture | Wine passes OpenGL through WGL to the Linux driver; no DXVK / vkd3d is needed |
| Sound | WASAPI through Wine's audio backend |
| Pads | Steam Input can show the Deck's controls as an Xbox controller |
| Rollback | uses GetWriteWatch, which Wine emulates; its cost is not measured |
| Direct online | Python checks the build, the disc image and the connection, then starts the Windows game |

The built game holds data from your own disc and stays on your PC.

## If you test it

1. Write down Linux / SteamOS, the Proton / Wine version and the graphics chip.
2. Start in Desktop mode and run the dry build (`-WhatIf`). Keep its log.
3. Build from your own disc image and note any failure.
4. Check offline picture, sound, controls and smoothness.
5. Try direct online with a friend, both on the same version, and keep both players' log folders.

Logs: `logs\build_game.log`, `logs\launcher\last_run.log`, `logs\net\` and, if needed, a Proton log. Check them for
personal paths before you share them.
