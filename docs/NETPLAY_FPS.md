# Netplay frame pacing: the "fps not right" report (2026-11-03/04)

Owner's two-PC test, 2026-11-03 23:25-23:42 (T4 Easy Launcher, direct over Tailscale, RTT 17 ms, input delay
auto = 1, rollback): "online works, but the fps are not right". Host log of that session, 16.5 minutes, build id
936a92ed7b4ac0de:

- The average was fine: 59,527 live frames, frame time p50 16.65 / p95 17.8 / p99 18.5 ms, 147 rollbacks (depth
  1-2), 0 mismatches.
- What a player sees as "fps not right" were single long frames (the picture held for 2-3 refreshes): 214 frames
  over 20 ms, 27 over 34 ms, max 44 ms. Their causes, by what the per-frame log shows next to them:

| cause | frames > 20 ms | what happens |
|---|---|---|
| summary lines every 600 frames (NETSUMMARY / COST / WAKES / IOP) | 74 of 98 | the percentiles were computed by sorting every sample since the start, on the game thread: 9 ms after 3 minutes, 31 ms after 16 minutes -> a hitch every 10 s that grows with the session (40-44 ms late) |
| time sync | 10 of 10 | a correction (this side 1 frame ahead) paused for one whole frame: the same picture twice (31-34 ms) |
| heavy game frames | 126 | EE time 17-23 ms in some scenes, VU1 10-13 ms of it; the same offline, not a netplay cost |
| rollbacks | 1 | re-simulation runs in the vblank wait (early rollback) and is hidden |

The first minute's 54 fps in stdout ("main loop frame 1000") is the boot/attract loading, not netplay.

## Changes (branch t4-fps)

- **Summary percentiles** (`TimeSamples` in runtime/tekken4_rollback_overrides.cpp): a fixed histogram (0.01 ms
  bins up to 100 ms, exact values outside, exact maximum) instead of re-sorted vectors. O(1) per sample, ~10 us per
  percentile; the printed values differ from the exact ones by at most 0.005 ms. The NETSUMMARY "displayed frame
  ms" percentiles now cover the whole session (they were the last 10,000-20,000 frames).
- **Time sync spread** (`TEKKEN4_NET_SYNC_SPREAD`, default 8): a correction no longer pauses one whole frame; the
  next 8 live frames each start 1/8 of it later (~2 ms each), so no picture is shown twice. `0` or `1` = the old
  single pause. Only host pacing: which inputs a frame uses and what it simulates are unchanged.

Offline play does not run this code (rollback mode is off without TEKKEN4_NET / TEKKEN4_RB_MODE).

Measurements and pair proofs: build/coordination/T4_ONLINE_FPS.md (local notes of the t4fps agent).

## 2026-11-10 (netsmooth-015): what still makes online rollback uneven, measured on this PC

Branch `netsmooth-015` (on perf-015 797163a). Goal: online as smooth as T5DR's (T5DR docs/ROLLBACK.md: rollback at
RTT 150 / 3 % loss ~58-60 fps, frame p99 ~21-24 ms).

**Harness.** Two games on this PC, host on logical processors 16-23, joiner on 24-31, both BelowNormal, muted, sound
on (the IOP is in the rollback state, as players run it), the in-process network simulator (RTT/2 one way, jitter
5 ms, 3 % loss; RTT 0 without), input delay 1 at RTT 0/60 and 2 at 120/150 (the launcher's pick), a scripted VS
fight (Kazuya vs Paul, Laboratory, both pads fuzzed from frame 2700, `TEKKEN4_NET_LOCALPAD=0`), measured over logical
frames 3300-6000 (`tools/net_smooth_pair.py`, `tools/net_smooth_report.py`). Exe: 0.1.4 + patches through 99b +
the perf-015 game DLL. The PC was shared with 4-5 other games (T5DR timing runs, another T4 agent): **the GPU sat at
99 %** and the CPU was busy, so fps and p99 swing a lot between runs; only interleaved A/B with the same exe counts.

**Before (all runs, 2-6 per RTT):** 47-58 game f/s, frame p50 ~16.4 ms, p99 34-166 ms, 5-21 % of live frames
over 25 ms, 4-18 % of presented pictures more than 25 ms after the one before, 1-16 rollbacks/s of depth 1.4-4.8.

**Causes of the long frames (frames > 25 ms, cause from the per-boundary log):**

| cause | share | what happens |
|---|---|---|
| rollback overrun | ~55-70 % at RTT 120-150 | a rollback of depth 3-4 runs in the slack before the next vblank; one re-simulated frame costs 22-25 Mcycles (~5.5-6.5 ms) against 26-32 for a live one: **resim ~85 % of a live frame** (T5DR 27 %), so restore + 3 frames is 18-20 ms on top of an 8-10 ms live frame: 27-45 ms |
| GPU (VU1/GS wait at the vblank sync, `asw`) | most at RTT 0-60 | the GS worker waits for the GPU (99 % busy here); the other side then predicts deeper and has to wait or roll back. Harness artifact (see ROLLBACK_PHASE3B), not netplay |
| log flush on the game thread | the 0.1-3 s hitches | `rb_frames.log` is written in every online session (players too) with one fflush per boundary on the game thread. On a busy disk single flushes took **83-3001 ms** per run (NETFLUSH `live_max_ms`), 0.7-5.7 s per 100-s run in total; the other side then stalls for its input |
| time sync | rare | spread over 8 frames since t4-fps; the gives follow the other two causes |

Profile of re-simulated frames only (`TEKKEN4_STACKPROF_PASS=resim`, new): game code (ps2_game.dll) ~53 %,
VIF1/MFIFO processing ~20 % (5.6 % of it VIF unpacks into VU1 memory, which a cut frame never uses), EE timers and
scheduler checkpoints ~6-20 %, **log fflush 7.5 %**, **snapshot capture 6.8 %** (4.6 % the IOP state: IOP RAM 2 MB +
its owned map 2 MB + SPU2 RAM 2 MB copied in full at every boundary), IOP ~4 %. Live frames also showed a getenv per
mixed audio block (~5 %) on a PC without a playback device (this one).

**Fixes (no game-state change; switches give the old path in the same exe):**
1. `t4net::openAsyncLog` (runtime/tekken4_net.cpp): in netplay `rb_frames.log` is the write end of a 4 MB in-process
   pipe; a `t4net-log` thread writes the file. The per-boundary fflush is now a pipe write. Same bytes in the file.
   `TEKKEN4_NET_LOG_ASYNC=0` = old.
2. Patch 99e: IOP RAM, the owned map and SPU2 RAM are copied page by page: their only writers (private
   `markOwned`/`freeAllocation`, `writeSampleRam`/`clearSampleRam`) stamp 4 KB pages with a copy epoch, a snapshot
   copies/restores only the pages stamped since it was filled (as the RDRAM copies of patch 74).
   `PS2X_RB_IOP_INCREMENTAL=0` = old, `PS2X_RB_IOP_VERIFY=1` compares every copy with the whole array. The same
   patch reads `TEKKEN4_AUDIO_TEST_CLOCK` once.
3. Diagnostics: `TEKKEN4_STACKPROF_PASS=resim|live` (profile only re-simulated or only live frames),
   `TEKKEN4_STACKPROF_TOP=<n>` (n leaves plus an inclusive list).

**A/B, same exe, interleaved** (old = `TEKKEN4_NET_LOG_ASYNC=0;PS2X_RB_IOP_INCREMENTAL=0`), 2 pairs per cell, means of
both sides, frames 3300-6000:

| RTT | build | game f/s | frame p50 / p99 / max ms | frames >25 / >34 ms | picture gaps >25 ms, p99 | rollbacks/s, depth | Mcycles resim / live | capture / restore ms | rebases | longest log flush ms | hash mismatches |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | old | 52.0 | 14.8 / 103 / 187 | 9.8 % / 8.3 % | 9.8 %, 99 | 1.5, 3.3 | 21.4 / 27.6 | 0.65 / 0.56 | 87 | 83 | 0 |
| 0 | new | 50.0 | 16.6 / 120 / 1139 | 3.5 % / 3.0 % | 3.4 %, 118 | 0.6, 1.6 | 16.6 / 26.2 | **0.27 / 0.18** | 63 | **0.5** | 0 |
| 60 | old | 45.4 | 16.5 / 126 / 230 | 14.6 % / 10.6 % | 13.3 %, 125 | 5.6, 3.0 | 24.7 / 30.0 | 0.63 / 0.65 | 153 | 1604 | 0 |
| 60 | new | 42.6 | 16.5 / 147 / 223 | 13.2 % / 9.6 % | 12.1 %, 144 | 5.9, 2.4 | 24.4 / 29.3 | **0.27 / 0.27** | 193 | **0.6** | 0 |
| 120 | old | 51.5 | 16.5 / 87 / 2427 | 7.8 % / 4.7 % | 6.3 %, 84 | 11.8, 2.6 | 22.8 / 27.1 | 0.59 / 0.62 | 61 | 3001 | 0 |
| 120 | new | 50.4 | 16.3 / 116 / 239 | 11.3 % / 7.3 % | 10.0 %, 115 | 9.5, 3.1 | 24.3 / 29.5 | **0.28 / 0.29** | 98 | **1.4** | 0 |
| 150 | old | 58.8 | 16.4 / 34 / 756 | 12.3 % / 1.1 % | 3.8 %, 30 | 16.5, 2.9 | 21.7 / 26.3 | 0.54 / 0.56 | 6 | 748 | 0 |
| 150 | new | 59.4 | 16.3 / 41 / 117 | 10.2 % / 1.7 % | 4.0 %, 37 | 16.4, 2.9 | 22.4 / 26.3 | **0.25 / 0.28** | 9 | **0.5** | 0 |

- What the fixes do, clearly: the longest log flush **83-3001 ms -> 0.5-1.4 ms**; game-thread time in log flushes per
  side and run **1,662 ms -> 77 ms**; capture **0.54-0.65 -> 0.25-0.28 ms**, restore **0.56-0.65 -> 0.18-0.29 ms**
  (each happens at every boundary and every re-simulated one). Long frames with no rollback and no GPU wait (flush
  stalls, waits for a stalled peer) 261 (avg 81 ms) -> 163 (avg 40 ms) over the 16 side-runs each; no frame over
  250 ms that was not a GPU wait (old: 12; the 1139 ms new max is both games waiting 0.5-1.1 s for the GPU at the same time).
- What they do not do here: fps and p99 stay within the run-to-run noise of the shared GPU. Rollback overruns
  3015 -> 2722 frames (avg 41 -> 45 ms): the saving (~0.6 ms per rollback of depth 3) is small against 18-20 ms.
- Same game: 0 hash mismatches between host and joiner in every pair, and the NETHASH lines (final state every 30th
  frame) of all 25 pair runs of this note (old exe, new exe in both modes, RTT 0-150, delay 1-2, early-ms tests)
  are identical: **10,879 frames compared, 0 differ** (`net_smooth_report.py --ref`). `PS2X_RB_IOP_VERIFY=1` pair
  (RTT 150, 4500 frames) and rollback self-test (`TEKKEN4_RB_MODE=test`, mispredict, sound on, IOP in the state):
  0 differing copies; self-test 340 rollbacks restore ok 340, 759 re-simulated frames compared, 0 mismatches.
- Python suite `python -B -m unittest discover -s tools -p "test_*.py"`: 179 tests OK (3 skipped).

Tried and not kept: `TEKKEN4_NET_EARLY_MS=10` (rollback in the whole slack instead of 4 ms before the vblank): two
pairs each, p99 39-180 vs 76-117 ms, no consistent change under this GPU load, and it samples the local input up to
6 ms earlier (more input latency). `TEKKEN4_NET_DEFER_RESIM_FLUSH=1`: removes only the replay flushes; the live
flushes still stalled 0.4-1.4 s.

**Update (resim-015, patch 99f, docs/PERF.md "2026-11-10 (resim-015)"):** VIF1 UNPACKs into VU1 data memory kept
aside in re-simulated frames (only the 0.8-1.7 % whose bytes survive are written), MSCNT cut with the VU1, VU1 queue
syncs and EE timer updates done only when needed: resim 90-94 % -> 78-82 % of a live frame (-13 to -15 % cycles),
RTT 150 pair p99 24.6 -> 22.4 ms, frames >25 ms 2.2 -> 0.1 %; same game (0 mismatches, NETHASH equal to integ-015).
`TEKKEN4_RB_RESIM_FAST=0` = old.

**Next (biggest first):** (1) re-simulation cost: resim is ~85 % of a live frame, so at RTT 120-150 with delay 2
every rollback overruns the frame; candidates: skip VIF1 unpacks into VU1 memory in VU1-cut frames (~5 %, needs a
picture check of the first live frame after a rollback), cheaper EE timer/checkpoint work, or delay 3 above
~120 ms until resim is cheaper (fewer, shallower rollbacks for +1 frame of input delay). (2) GPU time of the GL
renderer (two games on one GPU stall each other; on two PCs this goes away, t4-gfx). (3) Measure on two real PCs:
on this PC the GPU decides the result.

## 2026-11-10 (perf-016): the rollback gets the frame's idle part (10 ms window, patch 99g)

Branch `perf-016` (on integ-015 fc79730). Goal: steady 59.94 Hz frame time, smoother rollback, no added input delay.

**Measured first (this PC, quiet moments; pairs as above, Laboratory, both pads mashing = 17 rollbacks/s):**
RTT 60 / delay 1 is already even (frame p99 18.0 ms, 0 frames over 20 ms, depth 1). RTT 150 / delay 2: 18 % of live
frames over 20 ms, all of them rollbacks of depth 3-4. A frame is EE ~5.6 ms, but the VU1 worker needs ~7.5-8 ms of
it, and a depth-3 rollback ~13.5 ms (restore 0.26 + 3 x 4.4). The boundary arrived 4 ms before its vblank time, so a
rollback could start at most 4 ms early (measured p50 2.9) and ended 8-10 ms after the vblank time in 57-91 % of the
cases; the 7-8 ms the game thread idles before that were not used.

**Change (driver + patch 99g, on by default, nothing to set):**
1. `TEKKEN4_NET_EARLY_MS` default 4 -> 10: the boundary arrives up to 10 ms before its vblank time (in practice
   ~8.5 ms: it waits for the frame's VU1/GS work), and a misprediction known by then is rolled back there.
2. The local input is **not** read earlier: it is read `TEKKEN4_NET_SAMPLE_MS` (4) before the vblank time as before,
   or at the boundary's arrival when that is later; a rollback running across that time reads it at its next
   re-simulated boundary (later, never earlier: on average 0.25-0.35 ms later per frame, at most one re-simulated
   frame). The lockstep phases read at the same time as before.
3. Patch 99g (`ps2_rollback::setPresentFloor`): the online presenter keeps each picture's place in the frame (the
   old arrival time + its lead) instead of following how early the boundary came. `TEKKEN4_NET_PRESENT_FLOOR=0` off.
4. `TEKKEN4_NET_EARLY_MS=4` = the old path in the same exe. Diagnostics: `TEKKEN4_NET_EARLY_AB=<n>` (blocks of n
   frames alternate old and new in one process, both sides alike), `TEKKEN4_NET_RB_LOG=1` (NETRB line per rollback),
   NETSAMPLE / NETEARLY in the summary lines.

**Result.** Other agents' games shared CPU and GPU during most runs, so the numbers that count are the in-process
A/B blocks (300 frames each, frames 3300-6900, both sides; "swap gap" = time between two presented pictures):

| run | window | rollback starts before vblank p50 | rollback ends after vblank p50 / p90 | ends > 8 ms late | swap gap p90 / p99 / max ms | gaps > 20 ms |
|---|---|---|---|---|---|---|
| RTT 150 `ab5` | 4 ms | 2.9 | +8.9 / +13.1 | 57 % | 17.5 / 22.1 / 34.0 | 3.4 % |
| | 10 ms | 5.0 | +6.6 / +11.2 | 37 % | 16.9 / 21.6 / 24.6 | 2.3 % |
| RTT 150 `ab6` | 4 ms | 3.0 | +10.3 / +12.5 | 91 % | 18.4 / 21.1 / 28.0 | 2.6 % |
| | 10 ms | 8.5 | +5.8 / +8.8 | 17 % | 17.2 / 21.4 / 25.3 | 2.4 % |
| RTT 150, 4 LP each `ab8` | 4 ms | 2.9 | +9.7 / +11.4 | 89 % | 18.2 / 20.5 / 24.4 | 1.5 % |
| | 10 ms | 8.4 | +5.1 / +8.1 | 10 % | 16.7 / 20.1 / 24.2 | 1.0 % |
| RTT 150 final exe `z_ab_r150` | 4 ms | 2.9 | +9.6 / +12.3 | 72 % | 18.0 / 21.9 / 38.8 | 3.1 % |
| | 10 ms | 6.5 | +5.7 / +10.3 | 24 % | 17.0 / 21.9 / 91.3 (one stall) | 2.6 % |
| RTT 60 `ab7` | 4 ms | 2.9 | +2.6 / +6.1 | 1 % | 17.2 / 18.0 / 22.9 | 0.0 % |
| | 10 ms | 8.4 | +0.6 / +4.0 | 0 % | 16.7 / 17.0 / 49.1 (one frame) | 0.1 % |

- Rollbacks end 3-5 ms earlier against the vblank time; at RTT 60 three of four now end before it (separate quiet
  runs `f_old_r60_1` / `f_new_r60_1`: ended late 100 % -> 25 %, swap gap p99 17.9-19.2 -> 17.0-17.2 ms).
- Picture cadence: p90 of the swap gap 17.2-18.4 -> 16.7-17.2 ms, gaps over 20 ms a little fewer. At RTT 150 the gain
  is small: a depth-3 rollback (13.5 ms) plus the frame (8 ms with its VU1 work) does not fit one 16.7 ms frame
  whatever the window. fps unchanged (60.0 in quiet runs).
- The `period` column of `analyze.py` (boundary arrival to arrival) is *not* comparable between the windows: with
  10 ms the arrival moves, the wait up to the vblank time absorbs it. Use the swap gaps and NETRB.
- Same game: 0 hash mismatches host vs joiner in all 17 pairs; NETHASH against the integ-015 exe (`hashcmp.py`):
  RTT 150 runs 3,650 frames compared, 0 differ; RTT 60 runs 2,030, 0 differ (old window, new window, A/B blocks).
- Not conclusive: whole separate runs at RTT 150 (`f_old_r150_*` vs `f_new_r150_*`): one of each was hit by outside
  load (57 fps / GPU waits); the quiet ones are equal within noise (swap p99 20.0 vs 20.5-22.1).

**Open (biggest first):** (1) the frame's critical path is the VU1 worker (7.5-8 ms on Laboratory, more on
Parking: `b_r150_park` 54 fps with VU1/GS waits of 60 ms under GPU load) -- it bounds both the early window and the
catch-up after a rollback; (2) re-simulation cost (4.4 ms per frame, 78-82 % of a live frame); (3) offline frame
pacing was not measured in this round; (4) two real PCs: every pair here shared one GPU with other games.
Harness note: several agents' pairs on the default UDP port 7460 disturb each other (one run here was refused with
`auto_vs_mismatch` by a foreign packet): pass `--port`.
Logs and scripts (local): `D:/t4-night/w016/perf016` (`pair.py`, `abblocks.py`, `rbstat.py`, `runs/`).
