# Tekken 4 on a "toaster": stand-in measurements (2026-11-10, branch toaster-018)

Owner: "wichtig für 1.0.0: es muss sauber sein und auf einem Toaster laufen."

**Short answer.** On the stand-in for a 2-core / 4-thread PC of 2012 the game starts, plays and stays in sync online,
but fights do not hold 60 fps: about 52 fps offline and 50-55 fps online, with one frame in seven over 25 ms. The same
2 cores without the slow-down hold 60. The limit is the speed of one core (the VU1 worker), not memory and not the
number of threads. A PC whose only graphics is Intel HD 2000-4000 cannot draw the game at all; it now says so instead
of showing a black window (patch 99h).

No real old PC was used. Everything below ran on the development PC.

## The toaster profile

| | toaster | closest real reports |
|---|---|---|
| Processor | 2 cores with Hyper-Threading = 4 logical processors, about 3.4 GHz, 2012 | i3-3240 (2C/4T 3.4 GHz); one class up: i5-2400 / i5-2500 (4C/4T) |
| Memory | 4 GB | |
| Graphics | none of its own (Intel HD 2500 / 4000), or a GeForce GT 730-class card | GT 730 4 GB (older chip) and GT 730 2 GB (newer chip) |

## The stand-in, and what it proves

Development PC: Ryzen 9 7950X (16 cores / 32 logical processors), 64 GB, RTX 3090, Windows 11.

- **Processors:** each game is pinned to 2 cores with their SMT siblings (host mask `0x0F00`, joiner `0xF000`: logical
  processors 8-11 and 12-15), BelowNormal priority, as `pair.py` does for other masks.
- **Core speed:** T5DR's `tools/slow_core.py` takes all of the game's processors for the first 48 % of every 4 ms.
  `tools/calibrate_slow_core.py` measured what is left for a single thread on mask `0xF000`: **57.6 % (integer) /
  57.4 % (floating point)** of the unthrottled throughput (35 % busy left 73 %, 40 % left 66-68 %, 45 % left 61 %). The
  T5DR documents name 55-60 % as the i3-3240 stand-in; a real i3-3240 is probably slower than that (its single-thread
  benchmark scores are nearer 35-45 % of this CPU: general knowledge, not measured here), so the stand-in is on the
  kind side.
- **Both sides alike:** in pairs host and joiner run the same exe on their own 2 cores, both slowed by one
  `slow_core` run over mask `0xFF00`.
- **Settings:** the launcher's "Low" preset (native 640x448 progressive, no smoothing), sound on (the real sound
  driver on the emulated IOP), speakers muted, Laboratory stage, Kazuya vs Paul, both pads mashing from frame 2700.

What it proves: how the game behaves when it has 4 logical processors on 2 cores and each gives it 57 % of a fast
core's work, in slices. What it does **not** prove:

- nothing about an Ivy Bridge core's caches, memory speed or Hyper-Threading (Zen 4 SMT gives a second thread more);
- the slices themselves (2 ms taken, 2 ms given) add wake-up jitter a steadily slow core does not have;
- **graphics:** every run drew on the RTX 3090. A GT 730's speed and driver, and the OpenGL 4.3 limit, were not
  measured; only read from the code;
- **4 GB:** the PC has 64 GB. The numbers below are what the game asks for, not how Windows behaves when memory is
  short (paging);
- disk: all files came from the file cache of an NVMe drive; a hard disk's loading times were not measured;
- BUILD GAME on a real 4 GB PC (the free-memory test hook only makes the tool choose the job count such a PC gets).

Other agents shared the PC. The numbers in the tables are from runs that held all three heavy slots (nothing else
measured or built meanwhile); 3-4 logical processors were still busy with other programs. A first round without that
(two other games drawing on the same graphics card) showed 80-110 ms picture stalls every 8-9 frames on one side in
every pair and is not used.

## Results: exe = integ-015 + perf-016 (94ba536), same exe on both sides

Fight window = frames 3300 on (pairs) / 3000 on (offline), about 50-100 s. "Frame" = time from one live frame to the
next on the game thread; "picture" = time between two presented pictures.

| run | fps | frame p50 / p99 / max ms | pictures > 25 ms | rollbacks/s, depth | re-simulated frame ms p50 / p90 | input delay | waits ("rebases") | hash mismatches |
|---|---|---|---|---|---|---|---|---|
| **toaster**, offline VS | 52.1 | 18.7 / 31.1 / 44.2 | 14.0 % | | | | | |
| **toaster**, RTT 60 (jitter 2, loss 1 %) | 54.7 | 17.9 / 26.0 / 33.5 (host), 17.4 / 30.2 / 38.3 (joiner) | 1.6 % / 4.7 % | 0.2 / 4.8, depth 1 | 9.4 / 11.2 | 2 | 104 (5.4 s) | 0 of 209 |
| **toaster**, RTT 150 (jitter 5, loss 3 %) | 49.9 | 18.4 / 37.3 / 52.8, 17.6 / 38.7 / 61.1 | 17.6 % / 18.4 % | 11.7 / 13.1, depth 1.3-1.4 (max 5) | 8.7 / 11.5 | 3 | 204 (11.2 s) | 0 of 209 |
| 2 cores, not slowed, offline VS | 60.0 | 17.0 / 18.5 / 124 (one frame) | 0.0 % | | | | | |
| 2 cores, not slowed, RTT 60 | 60.0 | 16.7 / 19.8 / 22.7 | 0.0 % | 17.4, depth 1 | 6.0 / 7.7 | 1 | 0 | 0 of 209 |
| 2 cores, not slowed, RTT 150 | 60.0 | 16.6 / 24.4 / 35.1, 16.6 / 25.0 / 38.0 | 0.1 % / 0.0 % | 17.4, depth 1.4-2.0 (max 4) | 6.1 / 11.4 | 3 | 0 | 0 of 209 |
| 4 cores without SMT (i5-2400 / 2500 class, mask `0x5500`), slowed the same way, offline VS | 55.2 | 16.7 / 28.7 / 1235 (one stall) | 8.7 % | | | | | |

- Frames over 25 ms on the toaster: offline 888 of 6,295 (14 %); RTT 60 58 and 156 of ~3,280; RTT 150 609 and 657
  of ~3,290 (19-20 %).
- The game is the same game: the state hash every 30 frames of the slowed pairs equals the unslowed pairs and the
  perf-016 reference run (1,284 + 834 hashes compared, 0 differ).
- Where the time goes on the toaster (offline, per frame, median / p99): the game thread is done after 15.1 /
  26.8 ms, most of that waiting for the **VU1 worker, which needs 12.6 / 22.2 ms** for the frame's VU1 programs
  (7.9 / 12.7 ms unslowed on the same 2 cores; 9.8 / 17.7 ms slowed on 4 cores without SMT: sharing a core with its
  SMT sibling costs the worker about a quarter). The game used 1.5 of the 2.3 processors' worth the stand-in
  leaves: it is not short of threads, one thread is too slow.
- Online the slow side makes both wait: "rebases" are the frames the faster-running clock gives back; 5-11 s of a
  60 s fight.

### Memory (peak, per game)

| | working set | committed |
|---|---|---|
| offline VS | 425 MB | 643 MB |
| online (rollback state, both sides) | 808-814 MB | 972-979 MB |

A 4 GB PC has room for that next to Windows. Not measured: the graphics driver's own memory on a card with 1-2 GB.

### Start-up and BUILD GAME

- Start: first frame 0.8-1.3 s after the process starts (files in the cache), title screen and menus at 60 fps on the
  toaster stand-in.
- BUILD GAME, the part that runs on the player's PC with a compiler (game code -> `ps2_game.dll`, 37 parts):
  **9.7 minutes on the stand-in** (580 s; 417 s of it compiling) with the 2,300 MB of free memory a 4 GB PC might
  have, which makes the tool run **one** compiler at a time (it allows one per 900 MB above a 1 GB reserve). The
  development PC needs 45 s with 9 compilers. Peak memory of one compiler: 0.3-0.7 GB (tools/build_game_dll.py). Ran
  beside another agent's games, so read it as "about 10 minutes". The other steps of BUILD GAME (reading the ISO:
  59 s, translating the game code: 16 s with 31 workers, both on the development PC) were not run on the stand-in;
  the whole build is likely 15-20 minutes on such a PC (estimate).

## The three blockers

1. **One core is too slow for the VU1 worker: 12.6 ms a frame (p99 22.2) on the toaster.** The frame is over when
   the worker is, so fights run at 52 fps offline, the median frame takes 18.7 ms, 63 % of the frames are over
   17.5 ms and 14 % over 25 ms. For the median frame to fit, the worker has to come down by about 2 ms (to ~10.5 ms,
   17 % less work); the slow frames (p99 22.2 ms) need far more. A core of its own alone is not enough: on 4 cores
   without SMT the worker needs 9.8 ms (p99 17.7) and the fight runs at 55 fps, 9 % of the pictures over 25 ms. This
   is the same critical path perf-016 names for fast PCs; on the toaster it decides everything.
2. **Online, a re-simulated frame costs 8.4-9.4 ms (p90 11.5) on the toaster** (5-6 ms unslowed), next to a live
   frame that is already late. RTT 60: 54.7 fps, input delay 2 instead of 1, 5 s of waits per minute. RTT 150:
   49.9 fps, 18-19 % of the pictures over 25 ms, worst frame 53-61 ms, 11 s of waits per minute. The games stay in
   sync (0 mismatches); it is slow, not broken. Not measured: a toaster against a fast PC (the fast one would wait).
3. **Graphics without OpenGL 4.3: the game cannot draw.** That is every Intel HD 2000 / 2500 / 3000 / 4000, so the
   "no graphics card" toaster with an i3-3240 or i5-2400 is out; a GT 730 has OpenGL 4.6 and should start, its speed
   is unknown. Until this branch such a PC got a black window with sound; now it gets a message and the game ends
   (below). The limit itself stays.

Not a blocker: memory (0.43 GB offline, 0.81 GB online working set; 0.98 GB committed) and the number of threads.

## Fixed on this branch

**Patch 99h: the renderer cannot start -> the game says why and ends** (`patches/99h-GL-renderer-cannot-start-say-why-and-stop.patch`).
Before, a PC without an OpenGL 4.3 core context (or with a GL function or the shaders missing) wrote one line to
stderr and ran on with a black window and sound. Now: the reason on stderr, one message box ("Tekken 4 cannot draw
on this PC. It needs a graphics card with OpenGL 4.3 or newer ... Intel HD 2000, 2500, 3000 and 4000 graphics are too
old ... install the newest driver ..."), exit code 4. `PS2X_NO_MESSAGE_BOX=1`: no box (as for the game-DLL errors);
`PS2X_GL_FAIL_CONTINUE=1`: the old behaviour. Test hook: `PS2X_GL_MAX_MINOR=2` (below 3 = no context at all; 3..6
as before).

Proof (exe built from this branch's tree: integ-015 + perf-016 + 99h):

- hook + `PS2X_NO_MESSAGE_BOX=1`: exit code 4 after 1.8 s, both stderr lines; hook alone: the box (title "Tekken 4",
  the text above) appears, closing it ends the game with exit code 4; hook + `PS2X_GL_FAIL_CONTINUE=1`: the game is
  still running after 12 s with only the old stderr line (what every such PC got before).
- Only the failure path changed. Two rollback pairs with the new exe on both sides (RTT 150 unslowed, RTT 60 on
  the toaster stand-in): host vs joiner 179-199 and 159 hashes compared, **0 mismatches**; against the reference
  pairs of the exe without 99h (same scripted session, state hash every 30 frames): **740 hashes compared, 0
  differ**. Both runs shared the PC with two other agents' games and a build and were stopped by their time limit
  near frame 5,000-6,000 of 6,300, so they prove the state, not a frame time.

The launcher does not know exit code 4 yet (it is not in this repository); the message box does not need it.

Nothing else was changed: no speed-up found today is safe enough to ship without a real old PC. Levers, in the order
of what the stand-in says: the VU1 worker's work per frame (blocker 1), then a core for the worker on 2-core PCs
(12.6 -> ~9.8 ms on the stand-in, but Hyper-Threading on a real i3 is not Zen SMT: test there first), then the cost
of a re-simulated frame.

## Not measured

- a real 2-core PC, a real GT 730, any Intel graphics, a hard disk, a PC with 4 GB;
- the intro movie and every stage but Laboratory (Parking, Jungle and Arena cost the VU1 worker more: docs/PERF.md);
- a toaster against a fast PC (both sides were slowed alike);
- BUILD GAME from the ISO as a whole on the stand-in (only the compile step).

## Reproduce

Local harness (not in git, it needs the disc image): `D:\t4-night\w018\toaster-runs` -- `trun.py pair|single`
(masks, `slow_core`, all heavy slots, peak memory, per-process GPU use), `analyze.py` / `offstat.py` /
`hashcmp.py`, `calib2/calibration.json`, runs `q_*`.

## 2026-11-11: blocker 1, a first step (branch vu1-perf-018)

Patch 99i makes the VU1 worker's flag path cheaper: on the stand-in (logical processors 16-19) the worker needs
10.2-10.4 instead of 11.2-11.3 ms a frame (p99 24.2-24.8 instead of 26.9-27.2) and the offline fight runs at 60 instead
of 55 game frames a second; 10 % of the frames are still over 25 ms (13-14 % before). Same game state and the same VU1 output byte for byte.
Measurements and proof: [PERF.md](PERF.md) "2026-11-11 (vu1-perf-018)". Not tried on a real old PC.
