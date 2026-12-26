# Tekken 4 0.1.6-beta: known issues and limits

Scope: offline play, and rollback online by direct IP or VPN, built on each player's PC from their own USA v1.00
disc image (SLUS-20328). This version has no lobby, matchmaking or ranked play of its own (OpenRecomp-FGC's Online
page can use a Tekken 4 lobby server where one is set up).

## Direct online

* **New: tested with two games on one PC. Between two PCs it is not proven yet: tell us how it goes.**
* **No password.** A direct host plays with the first game of the same version that reaches its UDP port while it
  waits. Share your address only with your opponent.
* **Both players need a reachable UDP path.** The game does not set up your router or firewall. Over the internet
  the host forwards the UDP port (default 7400) to its PC; with a shared VPN nobody forwards anything; behind
  DS-Lite / CGNAT only a VPN works. Windows Firewall asks twice (Python for the check, then the game): allow both.
  A failed connection that leaves an offline game running is not an online session: close it and start again on
  both PCs.
* **Same version and same box on both PCs.** 0.1.5-beta and 0.1.6-beta cannot play each other. The box "Start at
  VS character select" must be the same on both PCs; the launcher says so when it differs.
* **Both players should use the same launcher.** The small launcher's direct play together with OpenRecomp-FGC's
  Direct IP page has not been tested.
* **A stopped game is noticed late.** When a game window is closed normally, the other game notices at once; when a
  game is ended with Stop session, killed or crashes, after about 20 seconds. A click on the window's X is
  sometimes not taken: click it again.
* **Online still pays the boot cost.** Every online match or new opponent starts both games again (about 20
  seconds). The rematch question in the game is off by default and not tested between two PCs.
* Online games use an empty memory card in their own log folder, not your offline save. Sound is always on online.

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

* Settings made in the small launcher (`launcher\settings.json`) are lost when OpenRecomp-FGC updates the Tekken 4
  folder.
* Run one game at a time: the small launcher and OpenRecomp-FGC use the same built game.

## Reporting a problem

Stop on a desync, different results on the two PCs, a lasting stall or a lost connection. Keep both players' logs
(`logs\net\...` and `logs\launcher\last_run.log`, or Tekken 4 > Collect logs in OpenRecomp-FGC) and say what you
were doing. Never send your disc image, game files, saves or memory dumps.
