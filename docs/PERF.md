# Performance: every stage at 60 fps (US build SLUS-20328, GL GS backend, native VU1)

Updated 2026-12-26. The goal is every fight on every stage at a stable 60 fps with headroom, because rollback re-simulates
frames on top of the live frame (docs/ROLLBACK_PHASE2.md, docs/ROLLBACK_PHASE3.md).

These are measurements on development PCs and slower-PC stand-ins, not a measured minimum for real old PCs.
A 4-core processor from about 2012-2014 can drop below 60 fps on heavy stages (Mall, Arena, Building).
Estimate for a safer choice: 6 cores from about 2018, or 4 cores from about 2016 with a high clock.

## Normal fight logs (0.1.7)

`[fight-perf]` needs no environment variable. It writes separate windows about every 30 seconds and an end record
for the remainder, with live game fps, speed against 59.94 fps, presented pictures per second (including repeats),
the share of frame intervals over 20/33 ms, and the longest interval. Rollback replays are not extra live frames.
The last fight snapshot excludes later loading/cleanup time. An empty remainder is only an `empty_tail=1` marker.
The old main-loop rate is labelled "since startup" and includes menus/loading.

The game thread only snapshots counters and pushes a fixed-size record to a bounded queue. A background writer
formats the text and calls stdout/file output and flush; the game thread never waits for that I/O. If the queue
fills, it drops records and the writer reports the loss. This bounds queue memory, not file output latency.
Normal shutdown drains the queue after the game thread has joined.

`limit_source=thread_cycles` means a coarse comparison of CPU thread cycles for EE, VU1, GS and GL. It identifies
a likely busy local component, not GPU hardware use or a proven cause. Near full speed (at least 97 %) is `none`;
similar costs are `mixed`. Slow online windows are `unknown`, because a peer/network wait cannot be diagnosed by
local cycles. Existing session statistics are kept separately. The stage is known only for the VS selection;
other modes use an unknown stage. Combat object/rule checks and a movie guard exclude Story prologues; Story also
waits for an advancing round timer. Other modes can use an infinite timer.

The small launcher summarizes recorded fight windows after play and keeps `last_run.log` plus one `previous_run.log`.
Its **Save problem report** includes these logs with the same privacy scrubbing as the other report text.
Field meanings and reporting steps: [FIGHT_SPEED_LOG.md](FIGHT_SPEED_LOG.md).

## 0.1.7 performance follow-up (2026-12-26, issue #2)

### Scheduler and presenter waits

**Retired 99u.** The 8-processor offline test used less CPU but had a worse p99 and
more intervals over 17.5 ms. The 4-processor result was better. The acceptance
criterion required no regression, so the active series keeps the original 1500 us
default. The unchanged experiment and its 99v fallback are in
[`perf/retired/`](perf/retired/), outside the runtime patch series. If testing
that experiment, apply both in order. The fallback checks creation of the actual
thread-local timer, before attempting a coarse timer. The helper test injects
creation failure and checks 1500 us on failure and 100 us on success.

99t vs 99u, same released game DLL, Laboratory VS, sound emulation on, muted,
native resolution, window in the background, BelowNormal. Eight logical processors
available on a Ryzen 9 7950X. Affinity was 0xff or 0x0f, shared by both processes
for a pair. Three rounds per configuration, order AB, BA, AB. Normal offline runs
use posted keys to two private keyboard pads on the same tick schedule. Posted keys
can land on adjacent ticks. The rollback measurement hook changes the offline
scheduler to the cycle-ordered wait, so the two measure-mode pilots are excluded.
The normal path calls `pacedWaitUntil`. Netplay uses the cycle-ordered wait but
still exercises the shared presenter. Pairs use a shared private ELF, separate
profiles and cards, scripted pads and simulated 60 ms RTT with 2 ms jitter on
loopback.

Each cell is the median of the per-run statistics for guest vblank intervals
between ticks 1900 and 2530, 630 intervals per process. Both peers contribute
to a pair. CPU is the sum of process user and kernel seconds per wall second
in that window. The separate `[fight-perf]` windows check stage, game rate and
thread cycles. Two other game processes were active despite free coordination
slots. These measurements include large stalls and do not isolate their cause.
They are not a prediction for the reported laptop or a comparison with PCSX2.

| Mode | LPs | Median ms, 99t → 99u | p99 ms | Over 17.5 ms | CPU, logical processors |
|---|---:|---:|---:|---:|---:|
| Offline | 8 | 16.67 → 16.56 | 104.98 → 147.18 | 4.44% → 5.56% | 1.95 → 1.66 |
| Offline | 4 | 16.67 → 16.56 | 124.89 → 113.56 | 8.73% → 5.87% | 1.72 → 1.55 |
| Rollback | 8 | 15.79 → 15.83 | 115.01 → 108.98 | 32.22% → 33.65% | 3.63 → 3.30 |
| Rollback | 4 | 16.48 → 15.96 | 95.79 → 100.85 | 44.21% → 41.83% | 2.76 → 2.57 |

Presenter p99 (same order as the table) was 116.93 → 147.70, 140.17 → 123.72,
103.69 → 102.47 and 89.26 → 94.05 ms. The 12 accepted pairs had 1,034 hash
comparisons and no differences. Seven additional 99u pair attempts failed all
86 comparisons each from frame 30. Retained those attempts as failures and
excluded them from the timing table. The first differing component was IOP,
despite using the same ELF path. A similar failure predates this experiment
([DIRECTFIGHT_T4.md](DIRECTFIGHT_T4.md#L398)). This is another reason to
avoid shipping the candidate. The original logs do not prove the cause.

Across all 602 failed comparisons, RAM and EE cycles matched. A separate
native test of `LibsdState` in `ps2xIOP/src/emulator/iop_emulator.cpp`
(layout near line 1738, serialization at 1869, hashing at 1989) found two
uninitialized padding bytes in the hashed snapshot. With nine allocation
fills, eight hashes differed from the zero-fill reference. Explicitly
initializing those bytes in a scratch build reduced that to zero and
still detected all nine guest-field changes. The failed pairs have no
byte-level snapshots to confirm this explanation. No IOP or hash changes
are in the active series. See `build/iop/README.md` and `build/perf/iop-check.log`.

Local evidence is in `build/measure/individual.csv`, `grouped.csv` and
`runs/<name>/{meta.json,host/,join/}` under the same directory. The first
normal-play pilot entered Story. Its replacement missed the close message.
Both were excluded. Later runs retry the close message during shutdown.

### Write watch (review item 7)

Kept `MEM_WRITE_WATCH` enabled. Ran the review team's 32 MiB benchmark three
times, rotating heap, plain VirtualAlloc and watched VirtualAlloc over 25 rounds
each. The median of the 75 within-round watched/plain changes was −3.76% for
one byte per page (300 passes) and +1.18% for full fills (50 passes). Neither
steady-state cost cleared 2%. Absolute medians were 6.447 → 6.206 ns per page
and 1.190 → 1.187 ms per fill. First touch did rise from 3.451 to 9.086 ms,
paid once at startup. This measures the allocator without rollback resets,
not a whole-fight FPS change. See `build/perf/watch-{1,2,3}.csv` and `watch.log`.

### Current offline profiles

Profiled 99t after removing 99u. Used the GL backend, native VU1, two scripted
pads with fixed seed 1, VS mode and four logical processors (mask 0x0f).
The weak setup additionally runs `slow_core.py` on those same processors
from about tick 1400, requesting 48% busy time in each 4 ms period. This
simulates scheduling pressure and can add artificial jitter. Both setups
share the background load described above.

T5DR's `thread_sampler.py` ran on mask 0xf0 from about tick 1900 for nine
seconds at 2 kHz. Percentages are outermost symbol samples out of 18,000
per thread, including waits. The first four columns are on GSThread, the
last two on VU1Worker. The sampler was off during timings and hash checks.

| Stage and setup | WriteRun | ReadCT32 | ClutHash | LoadClut | finSlow | stickySlow |
|---|---:|---:|---:|---:|---:|---:|
| Laboratory, four | 8.36% | 2.85% | 2.14% | 1.88% | 5.84% | 1.82% |
| Laboratory, weak | 12.14% | 4.23% | 2.94% | 2.19% | 9.32% | 3.07% |
| Mall, four | 5.17% | 5.95% | 2.75% | 3.23% | 6.87% | 1.96% |
| Mall, weak | 4.68% | 5.94% | 2.52% | 3.31% | 5.87% | 1.64% |

### Texture and VU1 changes

* **99y** reads groups of 16 CT32 palette entries directly from CSM1 blocks.
  It checks both halves of every loaded entry before reusing a cached hash.
  Any change forces the original ordered hash on the next query. Reset,
  renderer callbacks and generic loads invalidate the cache. This removes
  individual ReadCT32 calls on the common path without assuming a page
  stayed unchanged.
* **99z** handles exact signed zeros and exact add/subtract cancellations
  in `vl::fin` using the normalized inputs. Rounded zeros can indicate
  underflow, so uncertain lanes still go through the original helpers.
  Overwriting a MAC flag does not prove its sticky status contribution
  is dead. All flag writes and product sticky bits are retained. Rebuild
  the lifted VU code in the game DLL to pick up this header change.

### Offline timing comparison for 99y and 99z

Each block uses three rounds in forward, reverse, forward order. Changes
are cumulative from 99t. Input logs were checked for identical pad values
through tick 2530 within each stage. Frame times use the same 630 guest
intervals as the wait test, with the offline measurement hook active.
The GL and VU1 columns are thread CPU ms per frame from Windows thread
times around that window. The last column uses the live frames divided by
elapsed seconds across the full `[fight-perf]` combat records. Each cell
is the median of three run statistics. At the 60 fps cap, use the affected
worker's CPU time and corroborating millions of cycles per frame to judge
the 2% cutoff. More CPU headroom need not increase capped FPS.

| Stage and setup | Through | Median ms | p99 ms | GL CPU ms | VU1 CPU ms | Fight fps |
|---|---|---:|---:|---:|---:|---:|
| Laboratory, four | 99t | 16.595 | 23.401 | 6.32 | 4.93 | 60.01 |
| | 99y | 16.585 | 24.070 | 4.94 | 4.66 | 60.00 |
| | 99z | 16.602 | 30.205 | 5.06 | 3.60 | 60.00 |
| Laboratory, weak | 99t | 16.182 | 42.636 | 5.93 | 4.54 | 57.45 |
| | 99y | 16.028 | 35.203 | 5.10 | 5.02 | 59.99 |
| | 99z | 16.230 | 22.010 | 5.38 | 3.37 | 60.02 |
| Mall, four | 99t | 16.896 | 76.845 | 13.90 | 7.72 | 40.39 |
| | 99y | 14.082 | 72.157 | 14.30 | 7.76 | 45.04 |
| | 99z | 14.978 | 81.690 | 14.78 | 6.51 | 48.25 |
| Mall, weak | 99t | 29.307 | 61.675 | 11.60 | 8.56 | 30.86 |
| | 99y | 24.133 | 81.097 | 8.21 | 8.81 | 36.15 |
| | 99z | 23.676 | 59.340 | 8.09 | 6.46 | 39.01 |

**99y** reduced GL CPU per frame by 21.92% on four-processor Laboratory,
13.99% on weak Laboratory and 29.21% on weak Mall. On four-processor
Mall, GL CPU rose 2.89% while the median GL worker elapsed time fell
from 16.74 to 13.94 ms and fight speed improved 11.52%. **99z** reduced
VU1 CPU by 22.79%, 32.97%, 16.09% and 26.70% in table order. The VU1
cycle reductions from `[fight-perf]` were 23.29%, 25.63%, 25.91% and
24.91%. Both changes cleared 2% on the targeted work across the test set.

With both patches, Mall ran 19.47% faster on four processors and 26.40%
faster under the weak setup. It still missed 60 fps. Short catch-up
intervals can lower the median while the fight remains slow. The weak
setup improved p99 on both stages. On four processors p99 **rose** by
6.80 ms on Laboratory and 4.85 ms on Mall. Individual four-processor
Mall runs ranged from 39.88 to 56.41 fps at baseline and 42.82 to 58.07
fps with both changes. The variable background load makes the size of
the speedup uncertain. These measurements do not establish a universal
improvement in pacing.

### Rejected upload experiment

Dropped 99x. It transposed packed rows of 32 PSMT4 pixels with SSE2
and preserved neighbouring nibbles. All 22,048 synthetic tests passed.
The initial three-round comparisons against 99t saved 11.45% GL CPU on
Laboratory with four processors, 13.40% on weak Laboratory and 5.32% on
weak Mall. Four-processor Mall instead used 14.04% more GL CPU and fell
from 56.31 to 42.38 fps. This was the only change whose worker savings
reversed on that stage.

Repeated Mall in three more swapped rounds per setup, holding 99y and
99z fixed. The table shows the effect of **adding 99x**. In particular,
the four-processor GL regression repeated (+9.27% CPU, +8.57% cycles).
The two other games consumed approximately 2.2–3.8 logical processors
in these windows, so the size of the FPS change is uncertain.

| Mall setup | Median ms | p99 ms | GL CPU ms | VU1 CPU ms | Fight fps |
|---|---:|---:|---:|---:|---:|
| Four | 14.08 → 13.02 | 88.87 → 94.09 | 13.03 → 14.24 | 6.08 → 6.24 | 51.26 → 41.77 |
| Weak | 23.49 → 21.02 | 44.18 → 66.56 | 9.04 → 8.03 | 6.30 → 6.53 | 41.22 → 39.39 |

See `build/profile/confirm{,-four}.json` and `build/perf/pressure.csv`.
The initial series with 99x and the repeat comparisons are in the
`main` and `confirm` groups of `build/perf/medians.csv`. The active
series has a separate set of runs labelled `final`.

### Output checks

Each of the two retained builds was compared to 99t separately on
both stages. For every comparison, all 2,530 state records (including VU1)
and all 2,530 VU1 kick records (packet count, bytes and output hash) matched.
All 11 GS pixel hashes and byte-for-byte BMP comparisons per run matched
at ticks 1900 through 2500 in steps of 60. Total differences were zero
in 10,120 state comparisons, 10,120 kick comparisons and 44 image comparisons.
The images sample the fight, while the VU1 checks cover the whole script.

Two mixed loopback rollback pairs used a common test build tag so the
different executables could connect. Production build identity still
includes the patch series. The 99t host against 99z on Laboratory made
331/209 rollbacks (host/join). The 99z host against 99t on Mall made 274/52.
Both pairs matched all 86 logged network hashes from frame 30 through
2580, including the final record. All four processes exited normally.
The two pairs are `mixed-t-yz-laboratory` and `mixed-yz-t-mall`. Separate
earlier checks with the rejected 99x experiment also matched, including
the two mixed pairs labelled `xyz`.

Native checks covered 7,780 palette operations with
identical 8,031,024-byte traces, and 6,881,280 FMAC vectors on each of
SSE2 and SSE4.1. The vector test compares result bits, MAC, current status
and sticky product flags across seven operations, all nonempty masks
and 16 combinations of rounding, flush-to-zero and denormals-are-zero.
No differences. The SSE2 build emits four existing intrinsic macro warnings.
Run `tools/test_gs_texture_perf.py` and `tools/test_vu_zero.py` with
`TEKKEN4_SRC` set to the patched runtime tree and `T4_TEST_COMPILER_HELPER`
pointing to a Python wrapper that invokes clang-cl with the Windows SDK.
The archived timer test uses the same wrapper via `tools/test_host_wait.py`.

Local results and reproduction files stay under `build/`. See
`perf/RESULTS.md` for links to all 151 game runs including failures,
`perf/run-index.csv` for every game attempt, `perf/medians.csv` for
the timing groups, `profile/runs/<name>/host/` for parameters, logs,
traces and sampler output, `profile/compare-*.json` for hash checks,
`measure/runs/mixed-*/meta.json` for paired results and
`perf/checks/*/results.log` for the test suite. The timing and hash
runners are `profile/run.py` and `profile/compare.py`. The rollback and
normal-play runner is `measure/run.py`.

## Historical measurements

**Result: 9 of 10 stages at a steady 60 fps (were 2 of 10); the worst, Arena, 30 -> 60 fps; Building 49 -> 57.**
The GL thread went from 10-28 ms to 7-11 ms per frame, the game (EE) thread from 13.5-32 ms to 11-17.6 ms. Game
results unchanged: rollback self-test 0 mismatches (sound off and on), live-frame state hashes identical with the
changes on and off. 14 commits on PS2Recomp branch `t4-perf`, exported as `docs/perf/patches/43..56-*.patch` (against
t4-us 239c212 = patches 01-42; checked: t4-us + 43..56 gives exactly the tree of t4-perf).

## 2026-11-04: VU1 + GS on worker threads (patch 89), old PCs (patch 90)

Owner: "keep working on performance", "T4 should run on old PCs", "faster than an emulator on the same PC".
Measured with sound ON (the real Namco driver on the emulated IOP, what players run), fights of a scripted VS
match (both pads fuzzed), `TEKKEN4_RB_MODE=measure` without the frame hash, per frame: EE thread time and its
**processor cycles** (`mcyc`, QueryThreadCycleTime: other programs do not inflate it), VU1 / GS / VIF time.
PC: Ryzen 9 7950X + RTX 3090, shared with other agents' games (30-70 % load): interleaved A/B pairs only.

### What a fight frame cost before (EE thread, sound on)

| part | ms per fight frame (mean) | share |
|---|---|---|
| EE thread total | 13.0-15.2 (p99 18.8-22.6); 1,555 of 5,311 frames over 16.7 ms | 100 % |
| VIF1 processing incl. VU1 microprograms (native blocks + their timing model) | 7.4-8.0, of it VU1 6.0-6.9 | ~55 % |
| GS frontend (GIF packets: PATH1 XGKICK, PATH2, PATH3) | 1.8-2.3 (inside the VIF time for XGKICKs) | |
| sound: IOP interpreter (Namco driver) + SPU2 mixer | ~5 (15.2 with sound vs 10.1 silent HLE) | ~33 % |
| game code (recompiled EE C++), scheduler, timers | the rest, ~3 | |

So the "emulated" parts -- not the recompiled game code -- were the cost: VU1 + GS + IOP/SPU2 ~13 of ~15 ms.

### Patch 89: VU1 and the GS frontend on their own threads (`PS2X_VU1_ASYNC`, default on)

On the PS2 the VU1 and the GS run beside the EE. Here the EE thread ran them inside its own DMA writes. Now the EE
thread records that work in order (VIF1 UNPACKs with the VIF registers they read, MPG uploads, MSCAL/MSCNT with
TOP/ITOP and MXCSR, every GIF packet) and a **VU1 worker** runs it; with 3+ logical processors a **GS frontend
worker** takes the GIF packets (`PS2X_GS_SPLIT=0`: one worker). The EE waits for empty queues before it could
see their results: every VBlankStart (the presenter's latch), GS privileged register reads/writes, EE loads/stores
to VU1 memory, the GS stubs, rollback capture/restore/hash and every change of the rollback cuts. Frames with
rollback cuts and VU runs with D/T stop bits stay synchronous. Design + rules: `ps2xRuntime/include/runtime/ps2_vu1_async.h`.

| fight, all 32 logical processors, interleaved (`v2_all`) | before (`PS2X_VU1_ASYNC=0`) | after |
|---|---|---|
| EE thread ms per frame mean / p99 | 13.0 / 18.8 | **6.3 / 16.0** |
| EE thread Mcycles per frame mean / p99 | 56.2 / 79.1 | **27.1 / 41.1** (-52 %) |
| fight frames with EE work > 16.7 ms | 233 of 3,376 | **25 of 3,385** |
| guest frames > 20 ms (menus -> fight, 45 s) | 10 | **1** |
| repeated frames per minute (picture shown twice) | 26.7 | **1.3** |
| 4c/4t stand-in (mask 0x55): EE Mcycles, frames > 16.7 ms, guest > 20 ms | 53.3, 98, 23 | **27.3, 21, 1** |

The VU1 (6-7 ms) and GS frontend (2-4 ms) now run beside the game code. A 2-core PC (masks 0x5 = 2c/2t, 0xF =
2c/4t) stays CPU-bound: the whole frame is EE ~6 + VU1 ~7 + GS frontend ~4 + GL thread ~8 ms of a fast core,
more than two cores of an old CPU give in 16.7 ms; the remaining levers are the VU1 timing model and the sound
(agents t4vurecomp: VU1 microprograms lifted to native code; t4iop: IOP/SPU2) and the GL thread.

Determinism: `TEKKEN4_RB_MODE=measure` with the **full per-frame state hash** (RDRAM, scratchpad, VU0/VU1 memory
and registers, scheduler, device and GS privileged registers): 6,005 / 6,071 / 6,093 frames identical to the old path
(three builds of the change). Netplay pairs: see "Pairs" below.

### Patch 90 + tools: old PCs

**Hard requirements found in the build (before):**

| | what the build needed | why | now |
|---|---|---|---|
| CPU instruction set | **SSE4.1 + SSSE3** (Core 2 Penryn 2008+, any Core i, AMD Bulldozer 2011+; NOT AMD Phenom II / Athlon II, Core 2 65 nm) | intrinsics in the recompiled code's macros (`_mm_blendv_ps` at 2,494 sites, `_mm_extract_epi32`, `_mm_mullo_epi32`, `_mm_shuffle_epi8`, `_mm_abs_*`) | default build unchanged; **`PS2X_SIMD_BASELINE=ON` = SSE2 only (any x86-64 CPU)**, chosen by BUILD GAME on a CPU without SSSE3/SSE4.1 (`tools/cpu_needs_baseline.ps1`, `TEKKEN4_SIMD_BASELINE=1/0` forces) |
| AVX / AVX2 / FMA / BMI | **none required**: the exe's AVX/AVX2/BMI/POPCNT code is all MSVC runtime-dispatched (STL vector algorithms, auto-vectorized loops behind `__isa_available` checks); the few "AVX" hits inside recompiled functions are jump tables read as code | `/arch:AVX2` exists only in `ReleaseMode.cmake` for CMAKE_BUILD_TYPE=Release, which no T4 build uses (RelWithDebInfo) | checked by disassembling both exes with their PDBs (D:\t4perf\isa_count.py) |
| GPU API | an **OpenGL 4.6** core context was requested; the renderer uses GL 4.3-4.5 functions (glBufferStorage, glClearBufferData, glTextureBarrier; a compute shader only for a frame-hash diagnostic); shaders `#version 430` with GLSL 3.30-level features | | asks 4.6, 4.5, 4.4, then 4.3 (`[gs-gl]` logs the version); minimum now **OpenGL 4.3 + ARB_buffer_storage + texture barrier**: NVIDIA GeForce GTX 400 (2010)+, AMD Radeon HD 5000/6000 with their last drivers (GL 4.4) or HD 7000 (2012)+, Intel HD 4600 (Haswell, 2013, GL 4.3) maybe, Intel HD 2000-4000 (2nd/3rd gen Core iGPU, GL 3.1-4.0) **no** |
| RAM | see "Pairs" (working set of one game) | | |
| cores | stand-ins only; core count alone does not establish a minimum for 60 fps in fights | | |

SSE2 baseline cost: EE Mcycles +0.5 % (all LPs) / +5 % (2c/4t), VU1 worker +8-9 % (`blab_*`): small, so it is used
only where it is needed. Same game state: measure-mode full state hash 6,115 of 6,115 frames identical to the
default build; `tools/t4_buildid.py` leaves PS2X_SIMD_BASELINE out of the build id so both meet online (pairs below).

An old-GPU path (OpenGL 3.3 / Direct3D 10, Intel HD 2000-4000): the shaders already use only texelFetch / unsigned
samplers; it would need the GL 3.3 context with `#version 330` + the texture-barrier extension (blending feedback),
plain glBufferData instead of the persistent vertex ring, no glClearBufferData, and the hash diagnostic off --
roughly 2-3 agent-days, but it cannot be tested on this PC (no such GPU; NVIDIA hands out its newest context for
any request), so it is not done.

**Low preset (launcher):** Internal resolution "Low: 480p native, no smoothing (old PCs)" = `TEKKEN4_INTERNAL_RES=native`,
`TEKKEN4_AA=off`, `TEKKEN4_ANISO=1`; picked on the first start of a PC with at most 4 logical processors. (The new
OpenRecomp launcher's T4 adapter should offer the same three variables.)

### Native code vs emulated parts (for the "recomps are slower than emulators" question)

| part | how it runs in T4 today | origin |
|---|---|---|
| EE game code (Namco's MIPS R5900 program) | **statically recompiled to C++** ahead of time (PS2Recomp, built on the player's PC from their ISO), VU0 macro instructions inline | PS2Recomp (ran-j), GPL-3.0 |
| VU1 microprograms | **translated ahead of time to C++ blocks** (tools/vu1/vu1n_gen.py from the game's micro memory), but run inside an exact VU timing model (pipeline/flag rings, resetScheduler per MSCAL); since patch 89 on their own thread | God of War native port (Waffle565), runtime GPL-3.0, generator licence unresolved (docs/THIRD_PARTY.md) |
| VU0 micro mode | interpreter (rare) | same |
| VIF1 / DMA / MFIFO / GIF | emulated device model (HLE-level, no cycle-exact DMA) | PS2Recomp + our patches |
| GS | emulated: frontend (registers, primitives) + OpenGL hardware renderer | GoW port / sotc-port lineage |
| IOP (sound driver, CD, pads, memory card) | **R3000A interpreter** running Namco's IRX + HLE kernel/libraries | PS2Recomp ps2xIOP |
| SPU2 | native mixer at the libsd API level (no register-level SPU2) | GoW port; DSP algorithms described "as in PCSX2 and psx-spx" (comments), no PCSX2 code copied that this tree records |
| BIOS / kernel | HLE syscalls, no BIOS | PS2Recomp |

PCSX2: no PCSX2 source is part of T4 according to docs/THIRD_PARTY.md and the code's comments (some algorithms are
documented as matching PCSX2's behaviour). PCSX2's own Tekken 4 page lists no open issues; its fixed ones were
vertical lines in hardware mode (fixed in PCSX2 1.5.0; the T4 port had the same kind of seam and fixed it itself:
patch 70, docs/GRAPHICS.md) and a freeze when choosing Story/Arcade (not seen here); a 2015 forum report of
invisible fighters in hardware mode belongs to the same vertical-line cause.

Faster than an emulator? The recompiled game code is a small part of a frame (~3 ms). What still costs is emulated
hardware (VU1 timing model, IOP interpreter, GS); patch 89 moves the VU1/GS half off the game's critical path, the
VU1 recompile (t4vurecomp) and the IOP/SPU2 work (t4iop) are the next big items. No PCSX2 run was done here (no
PCSX2/BIOS on this PC by rule), so no side-by-side fps number exists.

## 2026-10-30: Building to 60, smoothness (patches docs/perf/patches/80-82 against t4-us 702a93a)

**Building 57 -> 60.0 fps (min second 60, two runs), every stage 60.0 fps; fight present p99 16.9-17.2 ms, no frame
repeated or skipped.** PS2Recomp branch `t4-perf80` = t4-us 702a93a + 80-82 (applies cleanly; the measurements below
are from `t4-perf` = the previous t4-us + the same changes + the presenter-on-tick commit 344b8f7, which t4-us's own
"present 2 ms after each guest vblank" presenter supersedes, so it is not exported). Game override (uncommitted, not
a PS2Recomp patch): `runtime/tekken4_perf2_overrides.cpp`.

What it was: the main loop's vsync wait FUN_0022a140 polls 0x1ccafb7 at 0x22a150; the vblank fires by EE cycles, so
the wait burned ~4.0 M of the 4.9 M EE cycles per frame in 32-cycle checkpoints (each advancing EE timers + IOP).
- `runtime/tekken4_perf2_overrides.cpp`: normal play uses the scheduler's idle-loop skip (the one the rollback modes
  use since phase 2) for 0x22a150 (`TEKKEN4_PERF_IDLE=0` off). Building EE 17.6 -> 15.1 ms/frame (`idle0_building` vs
  `idle1_building`, `p3_building1/2`).
- patch 81: the skip caches the thread record (it runs at every checkpoint now; ~1.6% of the game thread); the vblank
  host chain keeps at most `PS2X_VBLANK_CATCHUP` (2) frames of backlog in normal play: after a stage load the game ran
  unpaced (61-80 fps for seconds) until it had caught up the boot-anchored chain.
- patch 82: pacing waits sleep to 1.5 ms before the deadline and yield to it (`PS2X_PACING_SPIN_US`, 0 = old); guest
  frames were 15.7-17.5 ms apart (1 ms timer). The window thread's message wait also wakes on each guest vblank.
- patch 80: `[frames]` line per second (PS2X_PERF_STATS): every present / guest vblank interval, repeated / skipped
  guest frames; `tools/perf_smooth.py` summarises (fight window, or `--from/--to` for boot/menus).

| stage (Practice, Kazuya vs Yoshimitsu, seconds 3..28 of the fight) | fps (min) | EE ms/f | present p50/p95/p99/max ms | repeated/skipped per min | guest frames > 25 ms |
|---|---|---|---|---|---|
| building before (`p3off_building`, all switches off) | 56.5 (55) | 17.1 | 16.7/17.7/18.2/20.3 | 219 / 9 | 0 |
| building (`p3_building1`, `p3_building2`) | 60.0 (60), 60.0 (60) | 15.1, 15.1 | 16.6/16.7/16.9/21.9, -/-/17.1/21.7 | 0 / 0 | 0 |
| laboratory before / after (`p3off_laboratory`, `p3_laboratory_b`) | 60.0 / 60.0 | 11.0 / 9.0 | 16.6/17.7/18.1/19.0 -> 16.6/16.7/17.0/17.7 | 0 / 0 | 0 |
| airport, mall_a, mall_b, shinjuku, beach, laboratory, parking, underground, arena (`p3_*`) | 60.0 each (min 59-60) | 9.0-14.7 | p99 16.9-17.2, max 17.6-25.4 | 0 / 0 | 1 (beach, 25.3 ms, one EE stall mid-fight) |

Boot -> menus -> char select (stats seconds 9..30 of the same runs): guest frames steady (p99 16.9-17.1), no
repeats/skips with the tick present, but presents 12-20 ms apart in 9 of 11 runs (p95 ~20 ms): the window-thread latch
races the guest's buffer swap after vblank. Before (paced clock): p99 19-20 ms and 6-11 repeat+skip pairs per minute.
Uncommitted experiment (`logs/perf/p80/WIP-ee-latch-at-vblank.diff`, PS2X_EE_LATCH): the EE thread latches the picture
at VBlankStart; parking menus present p95 20.4 -> 16.9 ms, p99 22.6 -> 17.6 (`p4_parking` vs `p4_parking_nolatch`);
determinism and other stages not checked, and t4-us's new presenter may make it moot.
Not hitches: no first-use shader compiles (one ubershader built at GS init), no GS drains in fights, no blocking waits
in the IOP/audio path; stage loads run the EE at 100% for ~2 s (33-43 vsyncs/s, a loading screen).

Determinism (`logs/perf/rb/*5`, `logs/perf/p3_results.md`): rollback self-test sound off 232 rollbacks / 514 frames /
**0 mismatches**, sound on 202 / 447 / **0**; measure-mode state hashes switches on vs off **0 of 5945** frames differ,
this build vs the previous perf build 0 of 5945. Measure mode already used the idle skip; measured against iterating
(TEKKEN4_RB_IDLE=0) the skip shifts EE cycles by up to 24 (scheduler/timer state) and RDRAM differs in 7 of 5925
frames (transient): normal play now follows the same timeline as rollback/netplay, not the old 32-cycle interleaving.
Environment: other agents' game instances ran during most runs (contention column "BUSY 1-2").

## Stage sweep

Practice, Kazuya vs CPU Yoshimitsu, each stage, sound on, the fight's seconds 3..28 (`tools\perf_fight.ps1`,
`tools\perf_sweep.ps1`, table by `tools\perf_table.py`). Per frame: fps = game frames per second (TEKKEN4_PERF_LOG);
EE = game-thread busy time (wall minus the scheduler's pacing waits; includes its waits on the GS queue);
GL = GS worker thread busy time (GL calls, texture decodes); back-pressure = EE time blocked on a full GS queue.
Run lock held, no compiler or other game instance during the window (column "contention" in the raw tables; runs
with contention were repeated). Debug panel visible in all runs (run_capture's F1 arrives before the window exists);
counters on (PS2X_PERF_STATS, PS2X_PERF_STATS_VU: ~0.4 ms of EE time per frame).

| stage | before fps (min) | after fps (min) | EE ms/f before -> after | GL ms/f before -> after | GS back-pressure ms/f before -> after | GL batches/f |
|---|---|---|---|---|---|---|
| arena | **30.0** (30) | **60.0** (60) | 31.8 -> 12.6 | 28.2 -> 9.8 | 16.9 -> 0.0 | 1198 -> 1206 |
| airport | 46.8 (46) | 60.0 (58) | 21.4 -> 16.1 | 17.3 -> 10.6 | 2.4 -> 0.0 | 1309 -> 1262 |
| building | 48.9 (48) | 57.0 (56) | 19.8 -> 17.6 | 15.8 -> 10.5 | 0.2 -> 0.0 | 953 -> 985 |
| shinjuku | 53.4 (53) | 60.0 (60) | 18.1 -> 15.2 | 13.8 -> 9.7 | 0.3 -> 0.0 | 1068 -> 1062 |
| mall_a | 53.6 (53) | 60.0 (60) | 18.1 -> 14.7 | 14.2 -> 10.5 | 0.7 -> 0.0 | 1037 -> 1031 |
| mall_b | 54.1 (53) | 60.0 (60) | 17.9 -> 14.4 | 14.7 -> 10.9 | 1.1 -> 0.0 | 1164 -> 1160 |
| beach | 57.2 (56) | 60.0 (60) | 16.9 -> 14.0 | 11.4 -> 7.7 | 0.5 -> 0.0 | 774 -> 723 |
| underground | 57.6 (57) | 60.0 (60) | 16.8 -> 12.7 | 12.4 -> 9.5 | 1.6 -> 0.0 | 750 -> 749 |
| parking | 60.0 (60) | 60.0 (60) | 15.6 -> 11.7 | 12.0 -> 7.6 | 1.7 -> 0.0 | 846 -> 835 |
| laboratory | 60.0 (60) | 60.0 (60) | 13.5 -> 10.9 | 9.9 -> 7.1 | 0.6 -> 0.0 | 727 -> 723 |

Before = `logs/perf/base2_*` (arena: `base3_arena`; base2's arena run had two foreign game instances), exe
`out\perfbase` (t4-us before patches 41/42 + the counters of patch 43; 41/42 are rollback/netplay hooks). After =
`logs/perf/after2_*` (building: `ab10_building`, after patch 55), exe `out\perf` (t4-us + 43..55). At 60 fps the EE
"after" includes the vsync wait loop's own time up to the deadline, so it is an upper bound of the real work.

Headroom after: the GL thread has 6-10 ms per frame left on every stage; the EE thread 0-6 ms (Building is EE-bound:
~17 ms, ~57 fps). Without the VU counters (PS2X_PERF_STATS_VU=0) Building runs 56.7 fps, EE 17.0 ms
(`ab10_building_novu`; the old exe the same way: 49.1 fps, EE 20.4 ms, `base10_building_novu`).

## What changed (and the evidence)

In commit order. A/B with one exe through the env switch where there is one (each switch's "off" is the old path).

| patch | change | switch (old path) | evidence |
|---|---|---|---|
| 43 | per-second counters: `[perf]` line (EE busy, GIF time, GS queue waits/drains, GS worker busy, batches, draws, texture decodes, VU1/VIF1 time); the scheduler's host waits are measured in every mode | `PS2X_PERF_STATS=<s>` turns it on | basis of every table here |
| 44 | FINISH, Flush (presenter latch) and the sceGsSwapDBuff clears are queued instead of waiting for the GS worker | `PS2X_GS_SYNC_DRAIN=1` | EE-side drains 3/frame -> 0; small alone (most waits were the presenter's, see 49) |
| 45 | upload invalidation walks only the valid textures, not the whole cache | - | same textures invalidated |
| 46 | GL state filter (redundant enables, blend, depth, uniforms per program, bindings per unit, texture parameters per texture dropped; deletions forget), batch key without registers the draw does not use, 64 MB persistently mapped vertex ring with fenced quarters | `PS2X_GL_STATE_CACHE=0`, `PS2X_GL_BATCH_KEY=0`, `PS2X_GL_VERTEX_RING=0` | filter: airport GL 16.8 -> 16.0 ms (`ab1_airport_nocache` vs `_nokey`); batch key: no fewer batches (they end on real TEX0/CLAMP/ABE changes) |
| 47 | counter: GS round trips by caller (`drains_by`) | - | showed the presenter reading the picture back every vsync |
| 48 | padding-free batch key (the first version split batches at random); host->local uploads that leave the bytes unchanged keep their textures | `PS2X_GL_UPLOAD_SAME=0` | ~6600 same-byte uploads per 5 s on airport kept their textures |
| 49 | **shared presentation**: the GoW port's zero-copy present was never armed (no CaptureHostContext; the GS context was created before the window), so every vsync the presenter drained the GS queue, glReadPixels'd the picture (a full GPU sync on the GL thread) and uploaded it again. Now the window draws the GS's shared texture; after a latch it waits <= 12 ms for that picture, so it is as recent as before; frame shots read back on demand | `PS2X_GS_DIRECT_PRESENT=0` | arena 30.0 -> 32.1 fps, drains 1.9/frame -> 0 (`ab3_arena_shared` vs `_readback`) |
| 50 | index textures keep up to 8 earlier decodes per VRAM slot by content hash | `PS2X_GL_TEX_VERSIONS=0` | ~250 hits/s on arena; small |
| 51 | TEKKEN4_SOUND_TRACE read once (no static guard per sample block) | - | ~1% of the EE thread |
| 52 | **tall index textures decoded only in the rows the draws sample** | `PS2X_GL_PARTIAL_ROWS=0` | GL profile (arena): GSMem::ReadIndexRun 47% of the GL thread: the game declares T8/T4 textures of 1024x1024 and 128x1024 and samples a small part; every upload into such an area re-decoded the declared size (~41 decodes/frame). Arena 35.3 -> 49.8 fps (`ab5_arena_all` vs `_nopartial`) |
| 53 | partial textures in both axes; REGION_REPEAT range [UFIX, UMSK\|UFIX] whatever the coordinates (most of the Arena's 1024x1024 draws); REPEAT edge-exact | (same) | arena 49.8 -> 60.0 fps, GL 17.0 -> 10.2 ms (`diag9_arena`); `PS2X_GL_DECODE_LOG=1` lists the most-decoded slots and draws that still decode a big texture whole |
| 54 | **no audio drain after an IOP advance that mixed no sample** (it ran after every EE checkpoint, ~100k per frame, locking the output mutex) | - | EE profile: drainOutput + its inlined debug check ~8% of the game thread; airport 53.6 -> 60.0, building 50.2 -> 56.8 (`after1_*` vs `ab8_*`) |
| 55 | VU1 round-toward-zero set through MXCSR instead of fegetround/fesetround per run (~3000 runs/frame) | - | ~2% of the game thread; building 55.9 -> 57.0; state hashes identical to the build before (5940 frames) |
| 56 | the same-bytes upload check of 48 off by default: with partial decodes, hashing every upload twice cost more than it saved | `PS2X_GL_UPLOAD_SAME=1` turns it on | arena, two runs each: GL 9.5-10.2 ms/frame with it, 8.5-8.7 without (`ab11_arena_same*` vs `_nosame*`) |

### A/B of the small switches (arena, all changes, 20 s each)

| run | GL ms/f | EE ms/f |
|---|---|---|
| all on (`ab11_arena_same1`, `_same2`) | 10.2, 9.5 | 13.3, 12.3 |
| PS2X_GL_UPLOAD_SAME=0 (`_nosame1`, `_nosame2`) | 8.5, 8.7 | 12.6, 12.3 |
| PS2X_GL_STATE_CACHE=0 | 10.6 | 13.1 |
| PS2X_GL_VERTEX_RING=0 | 10.4 | 12.4 |

Final build (patch 56) check runs: arena 60.0 fps (GL 9.5, EE 13.3), airport 59.9 (GL 9.9, EE 16.5), building 57.1
(GL 9.7, EE 17.5) (`final_*`); old exe the same day: airport 46.4, building 48.5 (`base_*_shot`). Frame shots of
`final_*` and `base_*_shot` at 62 s show the same picture.

### Profiles

- GL thread, arena before (`prof3_arena_gs`, TEKKEN4_PROFILE + TEKKEN4_PROFILE_THREADS=GSThread): ReadIndexRun 46.6%,
  hashBlocks 5.9%, WriteRun 4.5%, driver ~6%, idle 8%. After patch 52 (`prof6_arena_gs`): ReadIndexRun 33%, idle 22%;
  after 53 the thread is idle ~40% of a frame.
- GL thread, airport before the shared presentation (`prof1_airport`): DrvPresentBuffers + DDIEscape +
  GetDeviceState ~27% (the per-vsync readback stall), ReadIndexRun 16%.
- EE thread (TEKKEN4_STACKPROF; `prof3_airport_ee`, `prof8_building_ee`): flat. Top after the changes (building):
  processVIF1Data 5.0%, VU1 runNative 5.0%, VU1 resetScheduler 3.8%, applyEeTimerTicks 2.7%, VU1 block timing
  (walkHistory/blockTiming) 3.7%, SPU2 IRQ service per IOP advance 2.3%, ps2_vu_mac_apply 2.2%, the vsync wait loop
  2.2%. VU1 including its XGKICK GS work is ~7.8 ms of a Building frame.

## Game results unchanged

- Rollback self-test with the perf build (docs/ROLLBACK_PHASE2.md `p2c` script: TEKKEN4_RB_MODE=test, all cuts,
  mispredict, sound off): **232 rollbacks, 514 re-simulated frames compared, 0 mismatches**, restores 232/232
  (`logs/perf/rb/p2c_perf2`); after patch 55: 202 rollbacks, 447 frames, 0 mismatches (`p2c_perf3`); sound on
  (`s2a` script): 202 rollbacks, 447 frames, **0 mismatches** (`s2a_perf2`).
- Live frames, perf changes on vs all switches off (same exe, TEKKEN4_RB_MODE=measure, full state hash per frame:
  RDRAM, scratchpad, VU memories, scheduler, device registers incl. GS privileged registers): **0 differing frames of
  5399** (`mref_on2` vs `mref_off2`); patch 54 build vs the build before: 0 of 5954; patch 55 vs before: 0 of 5940.
- Picture: frame shots before/after on the arena (`ab3_arena_shared` vs `_readback`, `ab5_arena_all` vs
  `_nopartial`, `diag9_arena/frame_62s`): same scene, cage, crowd, fighters and HUD; the window shows the shared
  texture (window capture `ab3_arena_shared/shot_60s.png`).

## Not done / next

- (done 2026-10-30, see above) Building was EE-bound at ~17 ms (57 fps). The EE time is spread over VU1 (timing simulation per native block, the
  scheduler reset per MSCAL), VIF1 unpack, the IOP/SPU2 advanced per checkpoint and game code. Next candidates: VU1
  `resetScheduler` / block timing, the IOP advanced per 32-cycle checkpoint in the vsync wait loop (batching it changes
  the IOP/EE interleaving: needs care for determinism), SPU2 mixing off the game thread.
- GL batches are still ~1000-1300 per frame (they end on real TEX0/CLAMP/ABE changes); the GL thread has headroom now.
- Direct-colour texture decodes (ReadCT32 ~4% of the GL thread) could use the same partial decode.
- run_capture's F1 (hide the debug panel) arrives before the window exists, so all test runs show the panel.

## Reproduce

```
:: build (worktree D:\tekken4-fork-perf, branch t4-perf; stages generated code + HEAD overrides, applies no patches)
tools\perf_build.cmd
:: one stage (fight from ~50 s; -Env for switches, -Build perfbase for the old exe)
powershell -ExecutionPolicy Bypass -File tools\perf_fight.ps1 -Stage arena -RunDir logs\perf\x_arena -Env PS2X_GL_PARTIAL_ROWS=0
:: all stages + table (logs\perf\<label>_table.md)
powershell -ExecutionPolicy Bypass -File tools\perf_sweep.ps1 -Label after2
python -I tools\perf_table.py logs\perf\after2_arena logs\perf\base3_arena
:: profiles: GL thread / EE thread
...perf_fight.ps1 ... -Env "TEKKEN4_PROFILE=56:15,TEKKEN4_PROFILE_THREADS=GSThread"   or   -Env "TEKKEN4_STACKPROF=56:15"
:: rollback self-test and live-frame comparison with the perf build (tools\perf_rb_run.ps1)
powershell -ExecutionPolicy Bypass -File tools\perf_rb_check.ps1
```
Never pipe these scripts through `Select-Object -First`: the stopped pipe blocks run_capture and the game stays open.
New env switches: PS2X_PERF_STATS, PS2X_PERF_STATS_VU, PS2X_GS_SYNC_DRAIN, PS2X_GL_STATE_CACHE, PS2X_GL_BATCH_KEY,
PS2X_GL_VERTEX_RING, PS2X_GL_UPLOAD_SAME (default off), PS2X_GL_TEX_VERSIONS, PS2X_GL_PARTIAL_ROWS, PS2X_GL_DECODE_LOG
(PS2X_GS_DIRECT_PRESENT existed). To make the patches part of the normal build, move `docs/perf/patches/43..56-*.patch`
to `patches/` (or cherry-pick t4-perf onto t4-us).

## 2026-11-07 (perf-015): why weak/8-thread PCs stutter (0.1.4 measurements, Ryzen 9 7950X)

Method: scripted offline VS fight in `TEKKEN4_RB_MODE=measure` (Kazuya vs Paul, both pads fuzzed, same inputs every run),
60 s window per run, per-thread CPU from an external sampler (GetThreadTimes + thread names), affinity masks for
8 LP (0xFF = 4 cores + SMT) and 4 LP (0x55), slow-core stand-in (`tools/slow_core.py` of T5DR, 50-58 % busy per cycle of 1 ms).
Findings: (1) fights hold 60 fps on average but have VU1-bound episodes (Parking facade view, Jungle, Arena): the VU1 worker goes
from ~5 to ~17 ms per frame, the EE thread waits on it (~700 ms/s), sound is produced by the EE thread, so the device queue
runs dry (`TEKKEN4_AUDIO_STATS=1`: up to 40 % silent frames in a 5 s window). (2) Lowering the VU1/GS worker spin (64/256)
made things worse (8 LP + slow cores 57.5 -> 48 fps), spin 2000/4000 on 4 LP also worse (54.6 -> 40.9): the current
policy (< 8 LP short spin) is right. (3) `PS2X_GS_SPLIT=0` and `PS2X_VU1_ASYNC=0` are worse on slow cores. (4) The exe now exports
`NvOptimusEnablement` / `AmdPowerXpressRequestHighPerformance` (hybrid laptops start on the discrete GPU).

### VU1 bursts: where the EE waits, which program costs (perf-015, patch 99b, `PS2X_SYNC_SITES=1`)

Parking, 32 LP, scripted fight, 1 s samples. Outside a burst the EE waits ~1 ms/s in total. In a burst (50 of 50 frames) **all**
of the ~700 ms/s wait is the VBlankStart sync (`EeScheduler.cpp:2068`, ~14 ms per frame); the other five syncs per frame
(`ps2_memory.cpp:1196`, GS register access) cost ~1 ms/s together. The VU1 worker is at ~100 % (890 ms/s of VU1 time for ~50 frames):
the queue is not full (`full=0`), the VU1 chain is simply slower than a frame. Per program (start PC, time per second): burst
adds **pc 0x328: 8k -> 27-31k runs/s, 95 -> 460-510 ms/s (~16 us per run, ~55 % of the VU1 time in a burst)** and pc 0x14a8
100 -> 150 ms/s; steady costs: 0x2c68 ~120 ms/s (3.6k runs, 34 us each), 0x32a0 ~80, 0x14a8 ~80-100, UNPACK ~30-45. So a deeper
queue only moves the stall (a deficit of 7-10 % fills any 1-2 frame slack in ~0.5 s; a burst lasts ~8 s) and would add picture
latency; the lever is the cost of program 0x328 (and the per-run overhead of the small, very frequent ones).
Build/run determinism: measure-mode full-state hash, original 0.1.4 exe vs this build, 4,394 frames, 0 differences.

## 2026-11-07 (perf-015, step 1): the lit-facade program left the lifted code at a JR (VU lifter, no runtime patch)

Target: Intel i3-3240 (2C/4T, AVX only) in slow motion. The "per-run overhead" of VU1 program 0x328 was not overhead: `PS2X_VULIFT_STATS=1`
showed **`pc 0328: lifted 17165 bailed 209364`** (Parking, 32 LP, 10 s) -- 92 % of its runs hand the rest of the program to the
exact engine at pc 0x1300 (`[vulift] ... handed to the exact engine at pc 1300 (why 2)`, why 2 = JR to a value that is not a
known target). The exact engine costs 12.9 ns per VU cycle, the lifted code 3.5 ns: that tail was the 16 us per run.
Cause: the program fills a jump table at 0x158..0x278 (`IADDIU vi2,vi0,imm` + `ISW vi2`) with 16 entries; `infer_jr_targets`
accepted a constant only when it is a discovered program start, and 0x1010, 0xfa8 and 0x1300 are mid-image labels.
Fix (`tools/vu/vu_lift.py`, test in `tools/vu/test_vu_lift.py`): a constant the program stores right after loading it (within two pairs)
is a JR candidate even when it is no entry (non-empty pair in range; a group that does not lift with them is lifted again with the
old set). The JR is still guarded by an exact equality test and the default case still hands over, so a wrong guess costs
nothing but code size. Only the one `switch (jtv)` of the group containing 0x328 changes (+3 cases, 114 -> 120 blocks).
Same runtime exe, only `ps2_game.dll` differs (rebuilt in 30 s: one of 37 parts).

Result, Parking 32 LP: `pc 0328: lifted 200055 bailed 0`, 900 ms for 200k runs (3945 ms for 226k before; both with the
verifier running on 300k runs, so the real cost is lower still).

Proof (exe 0.1.4 + 99b, old DLL vs new DLL, scripted Kazuya vs Paul, `TEKKEN4_RB_MODE=measure`, `TEKKEN4_RB_FRAMEHASH=1`):
- `PS2X_VULIFT_VERIFY=300000` (every verified run executes the exact engine and the lifted code from the same entry state and compares
  registers, VU memory and the XGKICK packet bytes): **300,000 runs, 0 mismatches**, 0 bailed runs.
- Full-state hash (RDRAM, scratchpad, VU memories, scheduler, devices) per frame, 5,981 frames old vs new: **0 differing**.
- Presented picture hash at frames 3600/4000/4400/4800/5200/5600 (`TEKKEN4_RB_SHOTS`): all six equal.

Stand-in for the i3-3240: affinity 0x0F (2 physical cores + their SMT siblings on one CCD) plus `slow_core.py` at 58 % busy per 1 ms
(game below normal), scripted fight, game frames per second from `rb_frames.log` (frames per wall second, seconds 55..94 of
the run, not presented fps), one run each, exe `ps2EntryRunner.exe` 0.1.4+99b, `CLEAN=1 PS2X_PERF_STATS=1`:

| stage | game f/s before -> after | min (p10) before -> after | VU1 worker | GL thread | process |
|---|---|---|---|---|---|
| Parking | 26.1 -> **33.3** (+28 %) | 16 -> 26 (16 -> 27) | 53 % -> 48 % | 34 % -> 46 % | 1.66 -> 1.87 cores |
| Forest (jungle) | 27.4 -> **33.4** (+22 %) | 16 -> 26 (17 -> 27) | 55 % -> 47 % | 36 % -> 48 % | 1.78 -> 1.88 cores |
| Arena | 36.5 -> 34.7 (no bailed programs there; GL-bound, difference is run-to-run noise) | 26 -> 27 | 47 % -> 46 % | 57 % -> 56 % | 1.94 -> 1.90 cores |

The stand-in is harsher than a real i3-3240 on some stages and still far from 60: the VU1 worker is no longer the longest
chain on Parking (the GL thread rose from 34 to 46 % because the EE now gets further per second), so step 2 (GL draws) is next.
Not tested: a real Ivy Bridge, the SSE2 DLL, other stages (Laboratory/Mall have no bailed program in the
10 s stats of the earlier runs, not re-checked), online play (the DLL, hence the build ID, changes with the lifter output).

## 2026-11-07 (perf-015, step 2): GL thread measurements, WIP (no runtime change, nothing proven)

Stopped by the coordinator before any change to the GL backend; this is what was measured, so the next session starts from it.
Stand-in as in step 1 (affinity 0x0F + slow_core 58 %), Parking, exe `rt_new` (0.1.4 + 99b + step 1 DLL), `GOW_GS_HW_STATS=1`:
- Per frame about 460 GL batches for about 10k primitives (25 per batch). The batches end on `state` (95-116k per 5 s = 92-96 %),
  and of the state diffs 92-98 % are `tex0` and `clamp` (a texture change), `texsize` ~50 %, `abe` ~20 %. Primitives with the same
  state are already merged; the remaining splits are real texture changes, so "merge more draws" would need texture arrays or an
  atlas (large, changes the shader), not a key tweak.
- GL thread sampling (`TEKKEN4_PROFILE=56:20`, `TEKKEN4_PROFILE_THREADS=GSThread`, 12k samples): 38 % ZwDelayExecution + 11 %
  NtWaitForSingleObject + 1 % wait = idle; busy work is `GSMem::WriteRun` 10.5 % (VRAM writes of uploads), `ReadCT32` 4.5 %,
  `GSTextureStore::LoadClut` 3.9 % + `ClutHash` 1.8 %, `ReadIndexRun` 2.4 %, readPixel 2.0 %; the draw path itself
  (`draw` 1.6, `addVertex` 1.4, `submit` 1.3, state cache `uniformChanged` 1.3, `batchKey` 0.8 %) is small. So fewer binds/draws
  would gain little; the levers are the upload/CLUT/texture-decode work (WriteRun, LoadClut/ClutHash, ReadCT32) -- not tried.
- Run-to-run spread is large on this PC (same stand-in, Parking: 52 game f/s in `g2_park_base` against 33 in the step 1 run, other
  load differs), so only interleaved A/B pairs count.
Left: step 2 (upload/CLUT work above), step 3. Logs: D:\t4-night\perf015\runs\g2_park_base, g2_park_prof.

## 2026-11-10 (resim-015): cheaper re-simulated frames (patch 99f)

Branch `resim-015` (on integ-015 14e5f66). Problem (docs/NETPLAY_FPS.md 2026-11-10): one re-simulated (rollback) frame
cost ~85-90 % of a live frame on the EE thread, so a depth-3 rollback adds 13-15 ms. T5DR gets ~27 % by skipping its
draw entry points; T4's live frame is already lean on the EE thread (VU1 and GS run on workers since patch 89, and
re-simulated frames already cut GS draws, VU1 MSCAL runs and the presenter), so the rest is mostly work that feeds the
game state.

**Where a re-simulated frame went** (netplay pair RTT 150, `TEKKEN4_STACKPROF_PASS=resim`, raw samples split by the first
runtime function on the stack, integ-015 exe): game code 30.5 %, IOP (in the rollback state since phase 3, so it
re-runs) 12.2 %, EE timer update at every checkpoint 7.5 %, guest branch dispatch 7.0 %, **VIF1 UNPACKs into VU1 data
memory 6.7 %**, MFIFO tag walk/copy 4.1 %, other checkpoint work 4.0 %, snapshot capture 4.0 %, VIF1 parsing 3.4 % (of it
**MSCNT still running the VU1**, lifted code + XGKICK, ~2.2 %), DMAC handlers 2.8 %, SPR->MFIFO copy 2.7 %, IO reads
2.7 %, **VU1 queue syncs 2.6 %**, GS PATH2 packets 2.6 %, idle-loop skip 2.3 %. Picture-only host work left in a cut
frame: ~14 %; the GS part (2 %) was not cut (its register state carries into the next live frame and the GS frontend is
not in the snapshot).

**Patch 99f** (runtime + driver; game state unchanged; `TEKKEN4_RB_RESIM_FAST=0` turns all of it off):
1. `CutVuData` (re-simulated frames): UNPACKs into VU1 data memory are kept aside (VIF registers + source bytes) instead
   of written. Before anything can see VU1 data memory (VU1 run, EE access, snapshot capture/restore, hash, the first
   VIF1 transfer of a frame without the cut) they are written in order, skipping each one whose qwords are all
   overwritten by a later whole-qword UNPACK: the memory is byte for byte what writing every UNPACK gives. ROW is
   updated at once; mode 2 with a partial vector (ROW reads VU1 memory) writes everything kept and runs as before.
   In fights only **0.8-1.7 % of the kept UNPACKs are written**. `PS2X_RB_VUDATA_VERIFY=1` checks every flush.
2. `CutMscnt`: with the VU1 cut, MSCNT does not run the VU1 either (MSCAL was cut, so MSCNT continued a stale program).
3. `ps2_vu1_async::sync()` returns at once when neither queue head moved since a sync found both empty.
4. EE timers: checkpoints are summed until the checkpoint that reaches the next compare/overflow interrupt (exact EE
   cycles, recomputed after every apply and timer register write) or until a timer read/write or a device-state save
   (snapshot/hash) applies them; counts, flags and interrupt checkpoints as one update per checkpoint
   (`PS2X_EE_TIMER_VERIFY=1` runs the old update on a copy and compares every checkpoint; `PS2X_EE_TIMER_BATCH=0` off).
   T4 reads a timer register about once per 2.5 checkpoints, so this saves ~60 % of the updates, not all.
5. Driver: `TEKKEN4_RB_CUT` knows `mscnt` and `vudata` (default on; off for the drawn tail), `VUDATA` / `EETIMER` lines
   every 600 frames, `TEKKEN4_RB_RESIM_AB=1` = every other rollback / test cycle with the old cut set (one process
   measures both; the `cut` column tells them apart).

**Cost, interleaved A/B, same exe** (old = `TEKKEN4_RB_RESIM_FAST=0`; pairs as in NETPLAY_FPS.md: host LPs 16-23,
joiner 24-31, BelowNormal, sound on, IOP in the state, 3 % loss, jitter 5 ms, Kazuya vs Paul, frames 3300-6000; 2 pairs
per cell = 4 side-runs; a T5DR game shared the GPU at ~70 %):

| RTT | build | game f/s | frame p50 / p99 / max ms | frames >25 ms | rollbacks/s, depth | resim ms/frame p50 | Mcycles resim / live | resim / live | hash mismatches |
|---|---|---|---|---|---|---|---|---|---|
| 60 | old | 60.0 | 16.7 / 18.2 / 21 | 0.0 % | 15.5, 1.11 | 5.0 | 19.8 / 21.1 | 94 % | 0 |
| 60 | new | 60.0 | 16.7 / 18.1 / 19 | 0.0 % | 16.4, 1.07 | 4.3 | **16.8** / 20.5 | **82 %** | 0 |
| 150 | old | 59.8 | 16.7 / 24.6 / 418 | 2.2 % | 17.2, 2.81 | 4.7 | 19.6 / 21.7 | 90 % | 0 |
| 150 | new | 60.0 | 16.9 / **22.4** / 31 | **0.1 %** | 17.3, 2.83 | 4.2 | **17.0** / 21.8 | **78 %** | 0 |

- Re-simulated frame -13 to -15 % EE cycles (~0.5 ms); live frames unchanged (-3 / +0.5 %). Self-test in one process
  with the cut set alternating per cycle (`TEKKEN4_RB_RESIM_AB=1`, two processes): cut frames 18.90 -> 17.10 and 22.72 ->
  20.68 Mcycles (-9.5 / -9.0 %) from items 1-2 alone.
- After the patch (resim profile): UNPACKs 6.7 -> 1.0-1.3 % (the copy), VU1 syncs and MSCNT runs gone, EE timers 7.5 ->
  4.3 %. Left: game code ~30 %, IOP ~13 %, dispatch ~7 %, capture ~6 %, IO reads 4-6 %, MFIFO/SPR copies ~7 %.
- Not reached: T5DR's 27 %. What is left feeds the game state (guest code, IOP, timers, DMA); going further needs
  game-level draw cuts, which change RDRAM packet buffers and EE cycles (both in the netplay hash), so not without a
  gameplay hash.

**Same game:**
- Rollback self-test (`TEKKEN4_RB_MODE=test`, `start=2800,every=25,depth=6,mispredict=1`, sound on, IOP in the state,
  full state hash per boundary vs the first, uncut pass): new cuts 6 runs, 3,947 + 2,274 (alternating) re-simulated
  frames compared, **0 mismatches**, every restore ok; old mode 0 too.
- Pairs: 0 hash mismatches between host and joiner in all 13 (RTT 60/150, old and new mode, verify and profile runs);
  NETHASH (final state every 30th frame) of the 12 pairs of the new exe against a run of the integ-015 exe: **4,866
  frames compared, 0 differ** (`hashcmp.py`).
- `PS2X_RB_VUDATA_VERIFY=1`: 7,913 flushes in two pairs + 465 in a self-test, 0 differences. `PS2X_EE_TIMER_VERIFY=1`:
  ~530 M timer checks (self-test + RTT 60 pair), 0 differences.
- Picture: self-test with `TEKKEN4_RB_SHOTS` at frames 3300-3420 (121 distinct pictures, 159 shots incl. the live frames
  right after each test rollback): old exe and new exe identical.
- Python suite: 183 tests OK (3 skipped).

Logs and scripts (local): `D:\t4-night\w015\resim015` (`runs/`, `abpair.sh`, `abtable.py`, `tools/profcat.py`,
`tools/passcost.py`).

## 2026-11-10 (perf-016): rollback in the frame's idle part (patch 99g)

Netplay only, see docs/NETPLAY_FPS.md "2026-11-10 (perf-016)": the boundary arrives up to 10 ms before its vblank time (was 4),
the local input is read at the same time as before (never earlier), the online presenter keeps each picture's place in the
frame. Rollbacks end 3-5 ms earlier against the vblank time (RTT 60: 3 of 4 before it), swap gap p90 17.2-18.4 -> 16.7-17.2 ms;
same game (0 hash mismatches, NETHASH equal to integ-015). `TEKKEN4_NET_EARLY_MS=4` = old. Open: VU1 worker time per frame
(7.5-8 ms, the frame's critical path), re-simulation cost, offline pacing not measured in this round.

## 2026-11-10 (toaster-018): 2 cores / 4 threads at 57 % core speed

See [TOASTER.md](TOASTER.md): fights 52 fps offline, 50-55 fps online on the stand-in (VU1 worker 12.6 ms a frame), 60 fps on
the same 2 cores unslowed; 0 hash mismatches; patch 99h (no OpenGL 4.3: a message instead of a black window).

## 2026-11-11 (vu1-perf-018): the VU1 worker's flag path (patch 99i)

Branch `vu1-perf-018` (on t4-intro-set-018 0821216). Target: blocker 1 of [TOASTER.md](TOASTER.md), the VU1 worker on a
2-core PC. Stand-in as there, on logical processors 16-19: 2 cores with SMT, `slow_core` 48 % of every 4 ms, BelowNormal,
"Low" preset, sound on, Laboratory, Kazuya vs Paul, offline VS in measure mode, fight window = frames 3000 on. All three
heavy slots held for every timing run.

**Where the worker's time went** (T5DR `tools/thread_sampler.py`, 2,000 samples a second for 40 s of the fight, thread
`VU1Worker`, exe with its PDB; 30 % of the samples are the worker waiting or switched out):

| share of samples | what | where |
|---|---|---|
| 31.5 % | the lifted microprograms themselves | `ps2_game.dll` (built on the player's PC from `tools/vu/vu_lift.py`) |
| 24.3 % | the exact flag path of FMAC results: `vl::fmacExact` 9.4, `vl::finSlow` 7.6, `vl::productStickyExact` 3.6, `vl::stickySlow` 1.8, C library `_ldsign` / `signbit` 2.0 | `ps2xRuntime/src/lib/vu/ps2_vu_lift.cpp`: fmacExact line 35, productStickyExact 81, finSlow 110, stickySlow 123 |
| 3.1 % | VIF1 UNPACK into VU1 memory | `ps2_vif1_interpreter.cpp:434` `applyVif1Unpack` |
| 2.0 % | the XGKICK transfer | `ps2_vu1_core.cpp:1038` `progressXgkick` |

`vl::fin()` (inline in the lifted code) leaves its fast path when a DEST lane of an ADD/SUB/MUL/MADD/MSUB/OPMSUB result
is not a normal number. A zero is enough -- w of a normal, an unused coordinate -- so the slow path ran about 200,000
times a frame (1.8 G calls in a 150 s run): four aligned stores, a call per helper, per lane a switch, double
arithmetic and a C-library `signbit` call.

**Patch 99i** (runtime only; signatures and exports unchanged, so the game DLL and the build id stay):
`finSlow` first looks at the operands' bits. The class of a slow lane usually follows from them: a product with a zero
factor, a sum of two zeros, x - x (an exact zero from terms of opposite signs is -0 when rounding down and +0 in every
other rounding mode), and for MUL / OPMULA two normal factors whose exponents keep the product inside the float range
(only its sign counts). When every slow lane is of that kind the flags and the result lanes are set without
arithmetic: 99.9 % of the calls of a fight (536,389,020 of 536,870,912, counted with a temporary build). Everything
else runs the reference's double operations on the same lanes under the same MXCSR, four lanes at once (SSE2), and the
reference's compare chain. `stickySlow`: four lanes at once. `fmacExact` / `productStickyExact` stay as the reference.
`PS2X_VULIFT_FLAGS=ref` = the old functions, `=check` = all versions on every call, differences counted
(`[vulift-flags]`); `PS2X_VULIFT_FLAGS_FUZZ=<n>` = n random inputs before the game starts.
`PS2X_VU1_KICK_HASH=<file>`: per vblank the number of XGKICK packets the VU1 has sent, their bytes and a running hash.

**Speed** (three interleaved pairs old exe / new exe, 121 s of fight each, 3.0-3.2 other logical processors busy):

| | game frames/s | frame ms p50 / p90 / p99 | frames > 25 ms | VU1 worker ms per frame p50 / p99 |
|---|---|---|---|---|
| before (0821216) | 55.2 / 54.9 / 55.0 | 16.0 / 28.4 / 36.0, 16.1 / 28.4 / 36.0, 16.1 / 28.6 / 36.2 | 13 / 13 / 14 % | 11.2 / 26.9, 11.3 / 26.9, 11.3 / 27.2 |
| after (99i) | 60.0 / 60.0 / 59.8 | 15.2 / 25.2 / 32.8, 15.2 / 25.1 / 32.7, 15.3 / 25.3 / 33.3 | 10 / 10 / 10 % | 10.2 / 24.3, 10.3 / 24.2, 10.4 / 24.8 |

The worker needs 8-9 % less per frame (p99 9-10 % less) and the fight goes from 55 to 60 game frames a second on the
stand-in; one frame in ten is still over 25 ms. The same 2 cores unslowed (with the output hash running): 8.2 / 18.5 ms
-> 7.4 / 17.1 ms. After the patch the flag path is 17.6 % of the worker's samples at 59.5 frames a second instead of
24.3 % at 55.2 (a third less per frame): what is left is the call from the lifted code, its four stores and the
short test. Frame = the game thread's time for one frame; the presented pictures were not usable as a measure here
(48-51 a second before and after in these runs, 55 -> 60 in the two profile runs: the test windows of several agents
cover each other).

**Same game** (old = exe of 0821216, new = the same tree + 99i, the same game DLL):
- VU1 output: exe of 0821216 + the hash switch against the new exe, same scripted run, 2 cores unslowed:
  **9,024 vblanks (5,878 with packets), 8,380,306 XGKICK packets, 7.37 GB: 0 vblanks differ**, same final hash.
- Full state hash per frame (RDRAM, scratchpad, VU memories, scheduler, devices) of those runs: **9,046 frames, 0 differ**.
- `PS2X_VULIFT_FLAGS=check` in a fight (reference, short path and four-lane version on every call):
  **1,845,493,760 calls, 0 differ**, and its 9,046 frame hashes equal the old exe's.
- `PS2X_VULIFT_FLAGS_FUZZ`: 600 M random inputs on the final code, the four rounding modes in turn, every kind and
  lane set, normalised operands with many zeros and values at the ends of the float range: 0 differ (1,000 M on the
  four-lane version alone before). With NaN operands, which no caller passes, the four-lane version can return
  another NaN sign than the reference (found by a first fuzz without normalised operands); the short path leaves
  lanes with a NaN or infinity to it.
- Rollback pairs, old exe against new exe (2 cores each, unslowed): RTT 60 (jitter 2, loss 1 %; host old, joiner new)
  and RTT 150 (jitter 5, loss 3 %; host new, joiner old): **209 hashes compared per side, 0 mismatches** in both;
  NETHASH of all four sides against an old/old pair: **856 compared, 0 differ**. (These pairs ran at 53.5 game
  frames a second with 6 s of waits, the old/old pair too: not looked into.)

Not verified: a real 2-core PC (everything ran on the Ryzen 9 7950X stand-in), the SSE2-only build (the new code uses
SSE2 intrinsics only; not built), other stages than Laboratory, a slowed pair online, VU0 (same functions, far fewer
calls). Left for the worker: the lifted code itself (37 % of the samples now; a change there changes the DLL and the
build id -- e.g. the zero test inline in `vl::fin()` instead of a call, which would remove most of the remaining
17.6 %), UNPACK (3.7 %), the XGKICK transfer (2.2 %).

Logs and scripts (local): `D:\t4-night\w018\vu1perf-runs` (`trun.py`, `prof.py`, `cmp.py`, `queue1.sh`, `queue2.sh`,
`queue3.sh`; final exe = `rt_new3`: runs `kh_new3`, `chk_new3`, `t_base7-9` / `t_new7-9`, `pr3_mix*`, profiles `p1_base` / `p4_new3`).

## 2026-11-11 (t4-perf-019): VU1 patch on the beta base, "32 pictures a second", thread priority, POPCNT

Branch `t4-perf-019` = `vu1-perf-018` (67df7d0, on t4-intro-set-018 0821216 = integration-beta-018 a0c2dfd + beta-prep +
intro setting) + patch 99k. The POPCNT patch of `sse2-probe-018` is renumbered to 99j on `sse2-probe-019`: both
branches had named a patch 99i (patches apply in name order; `tools/t4_buildid.py` hashes each patch's name and text).
The VU1 patch keeps 99i. Note: every patch, 99i and 99k too, changes the netplay build id (patches are hashed); the game
DLL does not change.

**99i on a second stage (Mall, the heavy one: VU1 worker 10.8-12.7 ms a frame unslowed on 2 cores vs ~7.5 on
Laboratory).** Exe of 0821216 with the hash switch (`rt_kh`) vs 99i (`rt_new3`), 2 cores / 4 logical processors,
unslowed: VU1 output of 8,640 vblanks (5,833 with packets, 13.5 M packets, 10.5 GB) 0 differ, same final hash; full
state hash per frame vs the 0821216 exe: 8,757 frames, 0 differ. Rollback pair 0821216 host / 99i joiner on Mall,
RTT 60 (jitter 2, loss 1 %): 209 hashes per side, 0 mismatches. Timing on the 2-core stand-in (slow_core 48 %, as
vu1-perf-018), Mall, 121 s of fight, order old / new / new / old:

| exe | game frames/s | frame ms p50 / p90 / p99 | frames > 25 ms | VU1 worker ms p50 / p99 | EE ms p50 |
|---|---|---|---|---|---|
| 0821216 | 40.3, 40.4 | 23.9 / 31.0 / 34.7, 24.0 / 30.7 / 32.7 | 36 %, 36 % | 17.0 / 24.9, 17.1 / 24.5 | 20.3, 20.3 |
| 99i | 44.1, 43.7 | 21.9 / 28.3 / 31.4, 22.4 / 28.4 / 31.4 | 19 %, 20 % | 15.0 / 21.8, 15.3 / 21.9 | 18.9, 19.1 |

+9 % on Mall (worker -11 % a frame), but Mall stays far below 60 on this stand-in, where Laboratory now holds 60: the
stage decides how weak a PC may be.

**"32 pictures a second" (measure-mode runs of several agents): Windows 11, not the presenter's logic.** Windows 11
ignores a process's `timeBeginPeriod(1)` while its window is fully covered / minimized / invisible (and may use EcoQoS
for a background process). The offline presenter waits in 1 ms steps for its swap time (2 ms after each vblank); on the
15.6 ms system tick it showed ~22 pictures a second (gaps of 30 and 107 ms, 38-41 vblanks a second never shown) while
the game simulated 60. Netplay already opts out (`tekken4_net.cpp`); offline did not. Of the day's 38 offline runs before this branch (vu1-perf-018, sse2-probe-018), 31
showed 21-29 pictures a second in menus, 1 showed 46 and 6 showed 60, with the same parameters (`t4perf-runs/early.py`): it depends on
whether the test window was covered. A player whose window is visible gets 60 (clean run with nothing else heavy: 60.0-61
a second in menus and fight); one whose window is covered, minimized or behind another program gets ~22, which matters
for window capture / streaming and, through EcoQoS, for a weak PC whose game is not the foreground window.

Patch **99k** (runtime only, `ps2_runtime.cpp`): at window creation the process opts out of power throttling
(`SetProcessInformation(ProcessPowerThrottling)`, EXECUTION_SPEED | IGNORE_TIMER_RESOLUTION, as the netplay and T5DR's
runtime do); `TEKKEN4_POWER_THROTTLE=1` keeps Windows' default; `[present-config] power_throttling=off|default|failed`.
Same scripted session, 4 cores / 8 threads, interleaved, the test window as it lay on the screen (35-75 s also under a
topmost window, `cover.py`):

| run | exe | pictures a second (20 s windows) | vblanks never shown a second |
|---|---|---|---|
| `cov_old` 15:11 | 99i, no 99k | 20-36 | 25-42 |
| `cov_fix` 15:13 | 99k (first build) | 60.0-64.7 | 0-4 |
| `cov_fix_sw` 16:55 | 99k, `TEKKEN4_POWER_THROTTLE=1` | 21-33 | 27-42 |
| `cov_fix2` 16:57 | 99k (first build) | 59.9-60.2 | 0-0.2 |
| `fin_fix2` 17:05 | 99k (final build, the patch on this branch) | 59.9-60.3 | 0-0.2 |

Same game: full state hash per frame of `cov_old` vs `cov_fix`, `cov_fix_sw`, `cov_fix2`, `fin_fix2`: 6,593 frames each,
0 differ. Rollback pairs: 99i host / 99k joiner RTT 60 (jitter 2, loss 1 %) and 99k (final) host / 99i joiner RTT 150
(jitter 5, loss 3 %, 818-946 rollbacks a side): 209 hashes per side, 0 mismatches in both. Python suite 197 OK (3
skipped); the first version edited `ps2_input_latency.cpp`, which `test_pad_bindings` reserves for the pad patch, so the
call moved to `ps2_runtime.cpp`.

**Thread priority on the 2-core stand-in (not shipped).** Per-thread processor time in a Laboratory fight (2 cores /
4 logical processors, `slow_core` 48 %, 99i + 99k): GameThread 0.51-0.56 of a processor, GSThread (GL) 0.41-0.44,
VU1Worker 0.37-0.39, GSFrontWorker 0.18-0.19, two unnamed 0.02-0.11; 1.6-1.7 processors in all of the ~2.3 the stand-in
leaves. GameThread and VU1Worker run at normal priority (only GSThread is above normal). Set from outside
(`tweak.py`), two rounds A B C / C B A, 121 s of fight each:

| variant | fps | frame p50 / p99 / max ms | frames > 34 ms | EE p99 | VU1 p99 |
|---|---|---|---|---|---|
| A as shipped | 60.0 / 60.0 | 16.0 / 32.0, 31.5 / 105, 55 | 39, 23 | 28.2, 27.7 | 21.8, 21.7 |
| B GameThread + VU1Worker HIGHEST | 60.0 / 60.0 | 16.0 / 28.6, 28.2 / 224, 227 | 3, 1 | 25.0, 24.3 | 20.3, 20.6 |
| C B + ideal processors on two cores | 60.0 / 60.0 | 16.0 / 28.5, 28.4 / 46, 37 | 1, 1 | 24.9, 24.8 | 20.3, 20.4 |

p99 -3.5 ms and nearly no frame over 34 ms; the median and fps do not move (99i already holds 60 on this stand-in on
Laboratory). B had one 225 ms frame at the same place in both runs (frame ~8015) that A and C did not: raising the two
threads alone can starve something the game waits for. Not implemented: the gain is in the tail only, C needs the
processor topology (which logical processors share a core), and a starvation risk on a real 2-core PC is not something
to ship untested. Next step if wanted: C as a runtime change, then the same A/B plus a pair.

**POPCNT (99j): not needed for the beta.** The shipped programs are built with clang-cl, which writes `__popcnt64` as
shifts and masks: the SSE4.1 program has 4 POPCNT, all inside the C library's CPUID-dispatched routines
(`outside_dispatch` 0, T5DR `tools/isa_audit.py`). Only an MSVC build would stop on a processor without POPCNT. The
processors without POPCNT that could run T4 at all (Core 2 Penryn / Yorkfield, Phenom II has POPCNT) are 3-10 times too
slow per core for 60 fps (`docs/SSE2_PROBE.md`). Keep 99j as source hardening for a later release; it changes the build
id, so not tonight.

Logs and scripts (local): `D:\t4-night\w018\t4perf-runs` (`trun.py` with `--hook`, `cover.py`, `tweak.py`,
`threadcpu.py`, `fstat.py`, `early.py`, `q1-q8.sh`), build tree `D:\t4-night\w018\t4perf-bt` (ps2recomp commit
4f5a3ed = 01..99i + 99k), exes `rt_fix2` (final) / `rt_fix`.

## 2026-11-11 (t4-sched-020): thread placement on 2-core PCs (patch 99m)

Branch `t4-sched-020` = `release-t4-015-final` (2bf211d, the 0.1.5-beta candidate: 01..99i + 99k) + patch **99m**
(runtime only). 99j is the POPCNT patch of `sse2-probe-019`, 99l the OpenGL 3.3 path of `t4-gl33-020`; 99m applies after
99j and 99l (checked with `git apply` on ps2recomp 4f5a3ed + 99j + t4-gl33-020's 99l: applies cleanly; not built).
The t4-perf-019 measurement above (variant C: GameThread and VU1Worker at the highest priority, ideal processors on two
different cores, set from outside) is now done by the runtime itself, and only where it is safe.

**What 99m does** (`runtime/ps2_thread_placement.h`, a pure plan; `src/lib/ps2_thread_placement.cpp` reads the
process's logical processors with GetLogicalProcessorInformationEx, filtered by the process affinity mask; each hot
thread applies its part right after it names itself):

| PC (cores / logical processors) | what happens |
|---|---|
| 1 core, 3 or more cores, hybrid P/E cores, several processor groups | nothing: left to Windows |
| exactly 2 cores of one kind | ideal processors (hints, not pins): GameThread and VU1Worker each on its own physical core, never the hyper-thread sibling of the other; the core of logical processor 0 (interrupts) second |
| ... with 4 logical processors (2C/4T) | also GameThread and VU1Worker at THREAD_PRIORITY_HIGHEST (GSThread keeps above normal, GSFrontWorker normal). A 2-core PC without hyper-threading gets the ideal processors only: no two processors left for GSThread, the presenter and audio, and not measured |

The first version (commit 50de072) also acted on 3-5 cores (all four hot threads on their own cores, two raised). The
4-core runs below showed no gain over Windows' own placement, so 3+ cores are now left alone (`kMaxCoresPlaced` 2);
`TEKKEN4_THREAD_PLACE=force` still plans them (measuring only).

Examples (tests): i3-3240 2C/4T: GameThread LP 2, VU1Worker LP 0, both highest, GS threads to Windows. i5-2500 4C/4T:
nothing (forced: GameThread 1, VU1Worker 2, GSThread 3, GSFrontWorker 0). Raising without placement is never done (variant B of
t4-perf-019 had a 225 ms frame). Log: `[thread-place] <plan>` once, `[thread-place] GameThread: ideal 0:16 ok,
priority 2 set` per thread. Switches: `TEKKEN4_THREAD_PLACE=0` off, `=force` plans with 3+ / hybrid cores too
(measuring only), `PS2X_THREAD_PRIORITY=0` keeps all priorities (placement only). Host scheduling only.

Tests: `tools/test_thread_placement.py` builds `tools/thread_placement_test.cpp` against the header from the patch:
named layouts (i3-3240, Core 2 Duo, Phenom II X3, i5-2500, i7-2600, 6C/12T, 7950X and both stand-ins, i5-1215U,
a 1P+4E Pentium, a 1P+1E chip, two processor groups, switches) and 4,000 random layouts against the rules (placed
threads on distinct cores, priority only for GameThread/VU1Worker with 4+ logical processors, LP 0's core last,
nothing for 3+/hybrid/groups unless forced): 47,217 checks, 0 failed. Python suite 200 OK (3 skipped).

**Timing** (exes built the same way in the same tree: old = `rt_fix2` = 0.1.5-beta runtime, new = + 99m; same game DLL),
`trun.py single`, slow_core 48 % on the game's processors, 121 s of fight from frame 3000, order old / new / new / old.
2-core stand-in = 2 cores / 4 logical processors (mask 0x000F0000), 4-core stand-in = 4 cores / 4 logical processors
(0x00550000, one thread of each core, like an i5-2500):

| stand-in, stage | exe | game frames/s | frame ms p50 / p90 / p99 / max | frames > 34 ms | presents > 34 ms gap | EE p99 | VU1 p99 |
|---|---|---|---|---|---|---|---|
| 2-core, Laboratory | old | 59.99, 60.01 | 16.0 / 24.0 / 32.2 / 52.1, 16.0 / 23.9 / 31.8 / 106.8 | 38, 45 | 21, 27 | 28.4, 27.8 | 22.3, 22.4 |
| | new | 60.00, 60.00 | 16.0 / 23.4 / 28.5 / 87.9, 16.0 / 23.8 / 29.1 / 49.8 | 3, 6 | 3, 6 | 24.8, 25.9 | 20.6, 20.9 |
| 2-core, Mall | old | 44.75, 45.43 | 22.1 / 27.1 / 31.4 / 59.1, 21.6 / 26.8 / 30.4 / 54.0 | 14, 5 | 21, 4 | 27.4, 26.6 | 20.4, 19.9 |
| | new | 45.51, 45.76 | 21.4 / 27.4 / 30.6 / 56.4, 21.5 / 26.9 / 29.9 / 36.3 | 7, 1 | 8, 2 | 26.8, 26.3 | 18.1, 18.1 |
| 4-core, Laboratory | old | 62.38\*, 59.52 | 16.0 / 21.2 / 33.1 / 715.2, 16.0 / 24.0 / 44.0 / 636.6 | 61, 139 | 89, 169 | 30.6, 40.5 | 14.2, 14.6 |
| | new (first version: 4 threads placed) | 60.09, 60.00 | 16.0 / 21.6 / 33.9 / 166.1, 16.0 / 22.9 / 35.1 / 72.2 | 70, 100 | 89, 109 | 30.9, 31.7 | 14.0, 14.3 |
| 4-core, Mall | old | 59.79 | 16.0 / 21.9 / 30.7 / 119.9 | 31 | 45 | 27.4 | 13.7 |
| | new (first version) | 59.88 | 15.9 / 21.9 / 31.9 / 168.6 | 33 | 41 | 28.2 | 14.1 |

\* catching up after a 715 ms stall. The 4-core runs (23:27-00:40) had 3.4-9.7 other processors busy on the PC (another
agent's release gate, games), against ~4.7 for the 2-core runs; the old Laboratory runs' 600-700 ms stalls are most
likely that load (not checked). Mall 4-core is one old and one new run only: the queue was stopped for the release agent's slot (m4_new2,
m4_old2 and a second Laboratory round not run). Read: on 4 cores / 4 threads 99m's first version is not better --
p99 within the noise (33.9 / 35.1 vs 33.1 / 44.0; Mall 31.9 vs 30.7), frames over 34 ms 70 / 100 vs 61 / 139 and 33
vs 31. The 4-core stand-in leaves each core's second hyper-thread to other programs, so it is noisier than a real
i5-2500.

Starvation check: no long frame at the same place in both new runs (variant B's signature); on 4 cores the frames
over 70 ms of the new runs (3323, 5919, 7106, 4174; Mall 6176) are not at one place either, and the 3306 / 4991 Mall
frames are long in old and new alike. The longest new frames:
Laboratory 87.9 / 62.3 ms at frames 3630 / 3677 of one run (the fight's first second; old runs have 72-97 ms frames
there and later too: 3635, 6035, 7661), 49.8 ms at 7895 of the other; Mall 56.4 / 36.3 ms. Old runs' maxima 52-107 ms.

**Game unchanged.** Full state hash of every frame, each run vs the first old run of its set: Laboratory 2-core
10,224 frames x 3 runs, Mall 2-core 8,420 x 3, Laboratory 4-core 10,137 x 3, Mall
4-core 10,118: 0 differ. Rollback pairs (2-core stand-in each side, no slow_core): old host / new joiner, Laboratory, RTT 60 (jitter 2, loss 1 %): 1,011 / 893 rollbacks, 209 hashes per
side, 0 mismatches; new host / old joiner, Mall, RTT 150 (jitter 5, loss 3 %): 805 / 808 rollbacks, 209 hashes, 0
mismatches. Like every patch, 99m changes the netplay build id (patches are hashed), not the game DLL.
`TEKKEN4_THREAD_PLACE=0` in the game: not run (queue stopped for the release agent); the plan side is covered by
the unit tests. The narrowed version (2 cores only) was not rebuilt or run: on 2 cores it takes the same code path as
the measured exe `rt_sched`, on 3+ cores it does nothing (the old exe's behaviour).

**Verdict.** Keep 99m for the next T4 version in its narrowed form (2 cores only). On 2-core / 4-thread PCs (the
i3-3240 class) it is what the measurements support: the tail gain of t4-perf-019's variant C from the runtime itself,
no starvation frame, game and rollback unchanged. On 4 cores the first version gained nothing, so 3+ cores keep
Windows' placement. Still open before shipping: one run of the narrowed exe on the 2-core stand-in (log line and
timing), the `TEKKEN4_THREAD_PLACE=0` run, and the 2-core-without-hyper-threading case (ideal processors only, not
measured); no real old PC tried.

Logs and scripts (local): `D:\t4-night\w018\t4sched-runs` (`q.sh`, `summ.py`, `trun.py`, `tweak.py`, `lock.py`),
build tree `D:\t4-night\w018\t4sched-bt` (ps2recomp 4f5a3ed + 9758c07 = 99m narrowed); the measured exe `rt_sched`
is the first version (71c0ba0).

### 2026-11-12 (release-t4-016-dev): the narrowed 99m on the 2-core stand-in, and TEKKEN4_THREAD_PLACE=0

Exe `rt_sched2` = the narrowed 99m (t4sched-bt, ps2recomp 9758c07), the same game DLL; same stand-in (mask
0x000F0000, slow_core 48 %), Laboratory, 121 s of fight from frame 3000. Log line in every default run:
`[thread-place] 2 cores / 4 logical processors, hyper-threading: placed, GameThread and VU1Worker at highest priority
| GameThread 0:16 highest | VU1Worker 0:18 highest`, then `ideal 0:16 ok` / `ideal 0:18 ok, priority 2 set`. With
`TEKKEN4_THREAD_PLACE=0`: `off (TEKKEN4_THREAD_PLACE=0)` and every thread at its old priority.

| run (other processors busy, median / max) | game frames/s | frame p50 / p90 / p99 / max | frames > 34 ms |
|---|---|---|---|
| on #1 (3.6 / 4.8) | 60.00 | 16.0 / 23.1 / 28.1 / 76.8 | 9 |
| off #1 (4.1 / 21.5) | 55.71 | 16.3 / 25.8 / 34.7 / 80.8 | 76 |
| on #3 (4.5 / 5.7) | 60.17 | 16.0 / 24.0 / 29.1 / 88.3 | 19 |
| off #3 (4.7 / 6.7) | 59.95 | 15.9 / 23.9 / 32.4 / 38.7 | 41 |

A second pair (#2) is not counted: something else on the PC stalled the off run for 6 s and kept 13 processors busy
in the on run. Quiet pair #3: p99 32.4 -> 29.1 ms, frames over 34 ms 41 -> 19, as the first version measured
(31.8-32.2 -> 28.5-29.1). The on runs' single 77-88 ms frames sit in the fight's first second like before. Full state
hash of every frame vs l2_old1: 0 differ in all four runs. Cosmetic: the off line names the switch twice.
