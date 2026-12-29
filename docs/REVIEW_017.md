# Review follow-up for 0.1.7

Checked 2026-12-26 against t4-review-017, through 99p. This follows items 5 and 6
of REVIEW_WISHIN.md and the eight specific follow-up requests. Old patches are unchanged.

**Later performance decision for items 7 and 8.** Write watch stays enabled.
The timing comparison found worse frame spacing in some configurations, so
99u and its 99v fallback test candidate are archived outside the active series.
The build ID and results below describe the review build. See the
[performance follow-up](PERF.md#scheduler-and-presenter-waits) for the measurements.

| Item | Current finding / change | Proof and limit |
|---|---|---|
| 1. Staging upload border | Fixed in 99q, StageRegion at patch line 41. Filters and redraws use only initialized, contiguous upload strips at the same render-target version. Ordinary uploads use clamped bilinear; movie uploads retain bicubic; nearest fallback copies the exact rectangle. | Actual region helper: 5,000 generated sequences and seven boundaries pass. Offset 16x16 upload redraw outside its initialized area: bilinear 33 -> 0 texels; bicubic 68 -> 0. These are region invariants, not a visual comparison of the game. |
| 2. Movie device PCM | Fixed in 99r, MovieDeviceRing at patch line 181. Fixed newest-eight-second storage, atomically stamped stereo frames, no allocation/retry/mutex wait in the movie queue consumer. Clear waits on the producer side; the callback tries its entry gate once. Producer movie clock and normal sample sequence are unchanged. | 1,270,032 no-overflow samples exact; played/missing accounting exact. 200 seconds without pulls: old logical vector bytes 38,400,000 -> fixed 3,072,016 bytes. Concurrent overwrite test: 1.6 million produced frames, no torn stereo. The separate, pre-existing SPU DeviceQueue mutex and optional WAV/log I/O remain; this does not claim the entire audio callback is lock-free. |
| 3. Alt+Enter | Fixed in 99s, latch at patch line 19. Consumes Enter until release, including Alt released first, before default/custom/legacy keyboard mapping. | Production wndProc/sampleKeyboard/sampleKeys tests reproduce Start and custom-binding leaks before, suppress both after, preserve plain Enter. Foreground physical-key testing was not performed. |
| 4. Pad ports / lifetime | Fixed in 99t, reservations at patch line 19 and stopWorkers at line 315. Fresh-start XInput/HID/GLFW order remains; absent identities keep their port; HID paths survive disconnect; GLFW/HID aliases share a reservation; poll/discovery/test/HID workers wake and join. | 8,232 header checks plus actual host read/present, pins, disconnect/reconnect, backend transition, reused stale GLFW slot, shutdown and quick-exit tests pass. Measured test shutdown 10.016 ms. Physical identity when Windows reuses the same XInput/GLFW identity remains indistinguishable; no hardware unplug/replug claim. See INPUT.md. |
| 5. Double onSwapReturned | Already fixed by patch 96: lines 532-535 remove the second call added by 80. Current ps2_runtime.cpp has one invocation per present. | Current code and patch-chain inspection; no additional patch. |
| 6. Detached hash worker | Original static-destruction race already avoided by 99o: current main.cpp normal Windows completion calls quick_exit, other completion/caught failure calls _Exit. Neither destroys g_hw/g_np; early return paths precede hash-worker startup. Worker is still detached (tekken4_rollback_overrides.cpp:1546). | Exit-route inspection; this verdict concerns this executable, not a general reusable-library shutdown guarantee. Actual game exit results are recorded below. |
| 7. RDRAM write watch | Left: default allocation still uses MEM_WRITE_WATCH for every player. No gating change without the requested cost measurement. | The prepared cost benchmark could not acquire two timing slots; no performance claim or speculative gating change. |
| 8. Yield waits | Implemented in 99u; precision validation left. Scheduler wait at patch line 137 and shared-frame wait at 273. Long waits use a high-resolution timer with persistent notification events; scheduler tail is at most 100 us; pending GPU fences use short timer waits; original 12 ms presenter limit remains. | Actual helper tests pass: pre-signal, interruption, timeout, past deadline and 100 handoff races. One 20 ms timer returned at 20.193 ms. Left validation: the requested offline/online frame-spread and CPU/deadline comparisons could not acquire two timing slots. 99u is a review candidate, not a proven precision result. |

## Integration and reproducibility

Baseline: current runtime through 99p, built in game-DLL mode. Final program: 99q..99u
plus the same runtime modules and released game DLL. Final netplay build ID is
32dccc9636e069d9, generated with tools/t4_buildid.py after final patch texts were fixed.

Local builds and runs stay under build/review. Games are muted, backgrounded,
BelowNormal and use private profiles, temporary directories, ELF/card folders.
Networking is loopback only. Builds use -j 4. A local task guard serializes this
task's heavy work; coordination locks reserve two timing slots. Any occupied third
slot is recorded. Host desktop is 2560x1440 at 500 Hz; it is unchanged. The target
cadence is 60 Hz; physical 60 Hz scanout is not proven.

Patch gate: all 111 patches apply in name order from the pinned local commit, with
only eight approved old whitespace fallbacks; stock suite 2 tests pass. Final 99r
has an additional strict check/apply and byte-identical resultant-source check.
New input patch policy: 2 tests pass. No commit, push, server or account use.

## Measurements and game runs

Final-program rollback correctness pair: **160 compared hashes, 0 differences**, frames 30..4800.
Host/join completed 4800 logical frames; 421/486 rollbacks, 689/972 replayed frames,
maximum depth 9. Both exited 0 after WM_CLOSE, without forced termination.
Evidence: build/review/runs/pair-final-shared-elf/{meta.json,host/rb_frames.log,join/rb_frames.log}.
The pair reserved one functional-test slot with other tasks active; its displayed
frame statistics are not accepted as a precision comparison.

The first pair, build/review/runs/pair-final-one-slot, completed but had 160/160
IOP hash differences from frame 30. EE RAM and cycle counts each matched in all 160 samples.
It passed different private ELF paths to the peers. The rerun uses one shared
private ELF path, while cards/profiles remain per peer. The failure is retained;
no production hash mask, simulation option or program change was used to obtain the passing pair.

Two-slot memory/audio/deadline and before/after frame-spread results are **left**.
Other live coordination tasks continuously occupied the timing slots. The queued
attempts were stopped, without removing other tasks' locks. Snapshot and unrun
checks: build/review/remaining-validation.json. The benchmark programs and serial
runner are retained for a later quiet run: build/review/verify_runs.py and
build/review/audio/run_movie.py. No queued heavy tests are left running.

Not proven: real movie A/B lip-sync/device-WAV correlation, whole-callback
lock freedom (the pre-existing SPU queue remains), MEM_WRITE_WATCH cost,
99u frame-time spread or CPU gain, physical 60 Hz scanout, real hardware
controller identity reuse, and foreground physical keyboard behavior.

## Evidence paths

All paths below are relative to this worktree and untracked unless listed as source.

- build/review/render-tests/{compile,result,unittest}.log: staging helper pass.
- build/review/wait-tests/{compile,result,unittest}.log: host wait helper pass.
- build/review/audio/tests/{compile,result}.log: ring sample/accounting/overflow/concurrency pass.
- build/input/tests/results.json: production input before/after and lifecycle results.
- build/input/tests/pad-bindings-patch-check.log: first PowerShell wrapper reported stderr as failure, although its two unit tests passed; direct rerun exit 0.
- build/review/patch-series/unittest.log: stock suite pass; final-audio-check.json: final audio patch strict apply and source match.
- build/review/patch-series/{ownership-first,whitespace-first}.log: setup ownership/line-ending failures, corrected and rerun.
- build/review/build-before-attempt1.log: first baseline build failed because nested git apply skipped 99p; isolated Git root/assertion corrected.
- build/review/build-before.log: baseline compile/link and staging pass.
- build/review/build-after-attempt1.log: integrated compile/link pass; post-build recursive DLL search canceled, replaced by explicit released DLL path.
- build/review/build-after.log: final canonical-source compile/link/staging pass.
- build/review/render/findings.md: two initial vcvars timeouts and focused test history.
- build/review/wait-bench/{README.md,manifest.json,compile.log}: deadline/CPU benchmark compiled, not run; initial compiler-wrapper timeout and CRT/user32 link setup were corrected.
- build/review/write_watch_bench.cpp and write_watch_bench.exe: cost benchmark compiled, not run.
- build/review/watch.console.log and remaining-validation.json: timing queue stopped while locks remained occupied.
- build/review/final-cleanup.json: no own coordination/task locks retained.
- build/review/audio/findings.txt: ring test fixture correction (test backlog exceeded its intended capacity; production code unchanged).
- build/review/runs/*wait-only* and build/review/audio/*wait-only*: canceled queues, no game launched.
- build/review/audio/REPORT.txt: exact capture/wait history. The first movie capture was overlong and overlapped a build; its producer/device WAVs are retained as contended diagnostic evidence, not a clean timing baseline.

## Changed source files

- patches/99q-ps2xRuntime-initialized-staging-borders.patch
- patches/99r-Movie-device-PCM-bounded-ring.patch
- patches/99s-Keyboard-consumes-fullscreen-Enter.patch
- patches/99t-Stable-pad-ports-and-worker-shutdown.patch
- docs/perf/retired/99u-ps2xRuntime-high-resolution-host-waits.patch (archived after review)
- tools/staging_upload_test.cpp and tools/test_staging_upload.py
- tools/movie_device_ring_test.cpp and tools/test_movie_device_ring.py
- tools/input_review_test.cpp, tools/host_pad_review_test.cpp, tools/keyboard_review_test.cpp, tools/test_input_review.py
- tools/host_wait_test.cpp and tools/test_host_wait.py
- tools/test_pad_bindings.py
- docs/INPUT.md, docs/REVIEW_017.md, docs/REVIEW_WISHIN.md and docs/status.md

## Proposed commit messages

- Fix scaled upload filters reading undefined staging borders
- Bound movie device PCM without callback allocation or queue waits
- Consume fullscreen Enter chords before keyboard pad mapping
- Keep pad ports stable across hot-plug and join input workers
- Sleep on high-resolution timers during scheduler and shared-present waits

## Player-facing lines

- Fixed seams beside uploaded pictures at higher internal resolutions.
- Bounded the movie sound buffer when no audio device is pulling samples.
- Alt+Enter no longer presses Start.
- Unplugging a controller no longer moves the other player into its port.
- Reduced CPU use while waiting for frames.
