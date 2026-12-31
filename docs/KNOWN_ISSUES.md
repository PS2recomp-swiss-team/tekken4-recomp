# Tekken 4 Online 0.1.9 known issues

Use your own USA v1.00 disc image (SLUS-20328). Lobby features depend on the server.
Both players need 0.1.7 or later. Two-PC internet play still needs testing.

## Direct online

* **New: tested with two games on one PC. Between two PCs it is not proven yet: tell us how it goes.**
* **No password.** A direct host plays with the first game of the same version that reaches its UDP port while it
  waits. Share your address only with your opponent.
* **Both players need a reachable UDP path.** The game does not set up your router or firewall. Over the internet
  the host forwards the UDP port (default 7400) to its PC; with a shared VPN nobody forwards anything; behind
  DS-Lite / CGNAT only a VPN works. Windows Firewall asks twice (Python for the check, then the game): allow both.
  A failed connection that leaves an offline game running is not an online session: close it and start again on
  both PCs.
* **Same version and same box on both PCs.** 0.1.7, 0.1.8 and 0.1.9 play together. 0.1.6-beta and older do not. The box
  "Start at VS character select on both PCs" must be set the same way; the launcher says so when it differs.
* **Both players should use the same launcher.** The Tekken 4 launcher's direct play together with OpenRecomp-FGC's
  Direct IP page has not been tested.
* **A stopped game is noticed late.** When a game window is closed normally, the other game notices at once; when a
  game is ended with Stop session, killed or crashes, after about 20 seconds.
* **Online still pays the boot cost.** Every online match or new opponent starts both games again (about 20
  seconds). The rematch question in the game is off by default and not tested between two PCs.
* Online games use an empty memory card, not your offline save: `save\mc0` in a lobby match, the session's own
  folder under `logs\net\` in Play by IP. Sound is always on online.

## Game

* **The intro opens with about 2 seconds of black while its music already plays.** The movie on the disc opens
  with 1.77 s of black pictures while its sound track plays at full level from the start; the game starts sound
  and picture together. `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` holds the sound until the first scene. A test switch,
  `TEKKEN4_INTRO_EARLY=1` (offline only, ignored online), shows the first scene about 0.4 s sooner and starts the
  music with it; not yet checked by ear.
* **One side can stall online.** Some pairs of two games on one PC had seconds of waiting on one side while other
  runs of the same build were balanced. Whether it happens between two real PCs is what this beta should show.
* **Startup and loading can pause.** Short pauses at startup and after character select. A game that stays stuck
  is a bug: please report it.
* **Bright dots on the beach stage** in the sand at high resolution.
* **Widescreen online: objects at the sides pop in.** At 16:9 the game shows more at the left and right than it was
  made for. Offline the game now culls the stage for the 16:9 view (railings, glass, shop fronts stay;
  `TEKKEN4_WS_CULL=0` switches that off). Online both PCs keep the game's 4:3 culling, so a 16:9 and a 4:3 player
  can play together, and objects at the sides can still appear late.
* **Glass and reflections flickering** was reported; we could not reproduce it yet.
* **No measured minimum PC for 60 fps in fights.** Only stand-ins on a fast PC were measured, not real old PCs.
  A 2-core stand-in ran fights at about 50-55 fps online. A 4-core processor from about 2012-2014 can drop below
  60 fps on heavy stages (Mall, Arena, Building). **Estimate for a safer choice:** 6 cores from about 2018, or
  4 cores from about 2016 with a high clock.
* **2-core processors:** the game now places its two busiest threads on their own cores
  (`TEKKEN4_THREAD_PLACE=0` switches it off). Smoother on a 2-core test setup; not yet tried on a real old PC.
* **OpenGL 3.3 on old graphics chips:** new, not yet run on a real old graphics chip: please report. Its speed there
  is unknown; keep the internal resolution at Native, Low or Lowest. Intel HD 2000 / 3000 (OpenGL 3.1) still
  cannot draw the game.
* DualShock 4 / DualSense pads read directly and the flicker fix for some graphics cards (0.1.5-beta) are still not
  tried on real hardware.

## Launchers

* Updating from 0.1.6? Update OpenRecomp-FGC to 0.1.10 first, then Tekken 4. Your settings stay.
* Staying on 0.1.9? Before updating, back up any existing `T4\settings.json` and copy `T4\launcher\settings.json` there if present.
* Run one game at a time: the Tekken 4 launcher and OpenRecomp-FGC use the same built game.

## Reporting a problem

Stop on a desync, different results on the two PCs, a lasting stall or a lost connection. Keep both players' logs
before the next match and say what you were doing:

* always `logs\launcher\last_run.log`;
* after a lobby match `save\net.log` and `save\rb_frames.log` (the next match writes them again);
* after Play by IP the newest folder under `logs\net\`.

**Report a problem...** in the launcher packs the first two for you, with addresses and folder names removed. In
OpenRecomp-FGC use Tekken 4 > Collect logs. Never send your disc image, game files, saves or memory dumps.
