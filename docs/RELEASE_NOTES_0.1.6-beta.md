**Needs OpenRecomp-FGC 0.1.3 or newer.**

### Tekken 4 0.1.6-beta — test version

This is a beta. It is for players who want to try the new things early and tell us what breaks. If you want the
calm version, stay on 0.1.4.

#### New

- **Direct online with the small launcher.** `Tekken4.cmd` in the Tekken 4 folder starts the small launcher again:
  play offline, build, and online by direct IP: one player hosts, the other types the address. No server is
  needed. The Online tab shows your address, says which UDP port the host opens, and explains in plain words why a
  connection failed (other version, different "Start at VS character select" box, no answer, out of sync).
  New: tested with two games on one PC. Between two PCs it is not proven yet: tell us how it goes.
- **The Build tab takes only Tekken 4.** It reads the disc and fills in or accepts only Tekken 4 (USA),
  SLUS-20328. Before, it could fill in another game's image from your Downloads folder.
- **Widescreen offline: objects at the sides stay.** At 16:9 railings, glass and shop fronts at the left and right
  no longer pop in when you play offline. Online the game keeps its 4:3 culling on both PCs, as before.
  `TEKKEN4_WS_CULL=0` switches it off.
- **Old graphics chips.** A PC without OpenGL 4.3 now starts the game on OpenGL 3.3 (for example Intel HD 2500 /
  4000). New, not yet run on a real old graphics chip: please report. Intel HD 2000 / 3000 still cannot draw the
  game; it says so and ends.
- **2-core processors.** On PCs with exactly 2 cores the game places its two busiest threads on their own cores.
  Smoother on a 2-core test setup; not yet tried on a real old PC. `TEKKEN4_THREAD_PLACE=0` switches it off.
- **Only what build and play need.** The zip no longer carries our internal notes, developer tools and analysis
  files the build does not use.

#### Known problems

- **The intro opens with about 2 seconds of black while its music already plays.** That is how the movie on the disc
  is made. `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` holds the sound until the first scene.
- **Online, one side can stall.** One player can get seconds of waiting while the other runs fine. We have seen
  this with two games on one PC.
- **Loading pauses.** Short pauses at startup and after character select. A game that stays stuck is a bug:
  please report it.
- **Bright dots on the beach stage** in the sand at high resolution.
- **Widescreen online: objects at the sides pop in.**
- **No minimum PC for 60 fps online yet.**
- Every online match with a new opponent starts the game again (about 20 seconds).
- **Direct play has no password.** A direct host plays with the first game of the same version that reaches its
  port. Share your address only with your opponent.
- Settings made in the small launcher (`launcher\settings.json`) are lost when OpenRecomp-FGC updates the Tekken 4
  folder.

#### Online

0.1.5-beta and 0.1.6-beta cannot play each other: both players need the same version. Everybody builds once more
after updating. Updating by hand: unpack the new zip into a new, empty folder (or let OpenRecomp-FGC update it);
never unpack it over an older version.

You need your own Tekken 4 USA disc image (SLUS-20328), as before. No game data is in the download.

If something goes wrong: in the launcher, Tekken 4 > Collect logs, and send us the zip with a line on what you
were doing. Details: [known issues](KNOWN_ISSUES.md) and the README in the Tekken 4 folder.
