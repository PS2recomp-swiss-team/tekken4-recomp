# Tekken 4 Online on Linux and the Steam Deck

This is new. So far we have tested it on Ubuntu 24.04 with GE-Proton 11-20 and proton-cachyos 11.0: the launcher, building
the game and playing. That was a virtual machine without a real graphics card.
Graphics cards, sound, controllers and the Steam Deck are not tested yet, so please tell us how it goes, also when it
works: **Report a problem...** in the launcher packs the logs for you.

You need Proton, which Steam installs for free. GE-Proton and proton-cachyos work, too. If Proton is missing, the start
script says so and offers to install it.

1. Download the file that ends in `Linux-x64.tar.gz` and extract it to a folder in your home folder. The Windows zip has
   the same content and works as well.
2. Start `play-on-linux.sh`: right-click it and choose "Run as a program", or type `bash play-on-linux.sh` in a
   terminal in that folder. The first start takes a minute.
3. In the launcher, choose your own USA disc image (SLUS-20328) and press **BUILD GAME** once. Then press **PLAY OFFLINE**.

**Steam Deck and Steam:** in desktop mode, choose "Add a Non-Steam Game" in Steam and pick `play-on-linux.sh`. Do not
set a compatibility tool for it: the script does that itself.

**Menu entry:** `bash play-on-linux.sh --shortcut`

**It does not start, or the picture is wrong:** try another Proton. `bash play-on-linux.sh --list` shows what is there,
`bash play-on-linux.sh --use NAME` takes it from now on, `--use auto` goes back. `--reset` sets up Proton's folder again. `--stop` ends the
program if it hangs.
The log is `logs/launcher/linux-start.log`.

Online play uses the same program as on Windows, so you can meet Windows players. Updates come through the launcher.
The game needs a graphics card with OpenGL 4.3; older ones can try the OpenGL 3.3 fallback.
