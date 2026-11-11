**Needs OpenRecomp-FGC 0.1.3 or newer.**

### Tekken 4 0.1.5-beta — test version

This is a beta. It is for players who want to try the new things early and tell us what breaks. If you want the
calm version, stay on 0.1.4.

#### New

- **HON-MARU stage.** Heihachi's hall is on the stage select in VS and Practice, offline and online, without
  clearing Tekken Force first.
- **Faster rollbacks online.** When the game has to correct a frame, it now does so earlier, in the part of the
  frame where the PC has nothing else to do. Corrections finish 3-5 ms sooner, so they show less often as a hitch.
- **A clear message on old graphics.** A PC whose only graphics is an old built-in Intel chip (HD 2000 to HD 4000)
  cannot draw the game. It now says so when the game starts. Before, the window stayed black.
- **DualShock 4, DualSense and DualSense Edge are read directly**, over USB and Bluetooth (also after Steam or
  DS4Windows switched a Bluetooth pad to its extended mode). Not tried with a real pad yet.
- **Picture fix for stages that flickered on some graphics cards** (backdrop and HUD vanishing on Shinjuku and
  Building, dots from overlapping draws). Not tried on an AMD card yet.
- **Laptops with two graphics chips** now start the game on the faster one.
- **Faster on weak processors.** The 3D geometry work takes less time (on a 2-core stand-in the Mall stage went
  from 40 to 44 frames a second).
- **60 pictures a second even when the window is covered** or behind other programs (Windows used to slow a hidden
  game window down to about 22).
- **Rematch question in the game (off for now).** The game can ask "Rematch?" after an online match and play on
  without a new start. It is switched off by default in this beta: it still needs a test between two real PCs.

#### Known problems

- **The intro opens with about 2 seconds of black while its music already plays.** That is how the movie on the disc
  is made (1.77 s of black pictures, the sound track at full level from the start); the game starts sound and
  picture together. `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` holds the sound until the first scene (in OpenRecomp-FGC
  0.1.7: Tekken 4 settings > Delay intro sound).
- **Online, one side can stall.** One player can get seconds of waiting while the other runs fine. We have seen
  this with two games on one PC; whether it happens between two real PCs is what this beta should show.
- **Loading pauses.** Short pauses at startup and after character select. A game that stays stuck is a bug:
  please report it.
- **Bright dots on the beach stage** in the sand at high resolution.
- **Widescreen: objects at the sides pop in.** At 16:9 the game shows more at the left and right than it was made
  for, and some objects appear late there.
- **No minimum PC for 60 fps online yet.** We have not measured which processor holds 60 fps online. On a stand-in
  for a 2-core PC from 2012, fights ran at about 50-55 fps.
- **Online is by direct IP or VPN only.** There is no lobby, no matchmaking and no ranked play in this beta. Both
  players need a UDP port the other can reach; the game does not set up your router or firewall.
- Every online match with a new opponent starts the game again (about 20 seconds).

#### Online

0.1.4 and 0.1.5-beta cannot play each other — both players need the same version. Everybody builds once more
after updating.

You need your own Tekken 4 USA disc image (SLUS-20328), as before. No game data is in the download.

If something goes wrong: in the launcher, Tekken 4 > Collect logs, and send us the zip with a line on what you
were doing. Details: [known issues](KNOWN_ISSUES.md).
