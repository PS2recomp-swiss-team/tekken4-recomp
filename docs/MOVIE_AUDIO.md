# Intro movie audio: decoding, pacing and verified original level

Worktree `t4-movie-audio`; all changes remain uncommitted. No commit, push,
server connection, real-account login or change to the owner's game data/build
was made. WAVs, game-derived evidence and experimental binaries stay ignored
under `build/` and `deps/`.

## Result and the owner's “LOUD and CHOPPY” report

The stereo corruption and movie queue starvation are reproduced and corrected.
The final callback capture has zero digital-silence gaps over 5 ms, zero newly
introduced resampler/mixing saturation events, and matches the correctly decoded
source at the verified original sustained intro gain throughout 119 seconds.

**Excessive nominal gain was not reproduced.** The old default `0.7` was already
below the original game's gain. Restoring the original level therefore raises
clean movie audio relative to that old setting. This must not be described as
making the intro quieter or proving the owner's subjective “too loud” complaint
resolved. Wrong decoding produced distorted audio and elevated noise/RMS, but
that is distinct from excessive volume. No double movie mix was found.

## Causes and changes

1. The Namco movie container holds MPEG-2 video and SPU ADPCM in sector units;
   it is not an ordinary PSS audio PES track. The original driver copies each
   4096-byte audio unit unchanged, then transfers 512-byte channel chunks.
   The layout is `[L512 R512]` repeated four times: 3584 stereo frames/unit.
   The old HLE alternated channels every 16 bytes, corrupting each channel's
   predictor history. The original checker repeated that same wrong assumption.
   The override and legacy checker now use the verified 512-byte layout.
2. The guest-clock producer WAV hid a separate host-clock underrun. Normal
   vblank catch-up rebasing discarded movie time after stalls, while the audio
   callback continued consuming 48 kHz. The scheduler now preserves deadlines
   while host movie PCM is active. Fight catch-up and cycle-ordered netplay
   scheduling retain their existing behavior. The host flag is not guest state,
   serialized data or a hash exclusion.
3. Cubic interpolation clipped to s16 **before** applying gain. Even with the
   corrected layout it generated overshoot. Streaming linear interpolation now
   matches this port's native SPU voice path, stays between source samples and
   applies gain before the final conversion. Saturation counters cover resampling,
   producer mixing and final callback movie mixing.
4. The HLE bypassed original movie voice/category/master volume and substituted
   the guessed `0.7` gain. It now reads the selected original driver volume record
   and current movie-category value, applies original master/envelope scaling,
   and validates the optional absolute `TEKKEN4_MOVIE_GAIN` override as finite
   and within 0..1. Invalid values fall back to original scaling.

The actual intro probe found original base volume `0x3fff`, movie-category
volume 128/128, master `0x3f00`, and native maximum envelope 32767/32768:

```
gain = (16383 / 16384) * (16128 / 16384) * (32767 / 32768)
     = 0.9842848796106409  (-0.137584 dB)
```

The original default reaches full stream volume after a short two-tick onset
ramp. This change restores the **sustained intro level**; it does not implement
full consumption-time dynamic fade equivalence. Category volume is sampled
while reading ahead, so later volume changes can be delayed by buffered audio.
Only this intro/mode-0 capture was verified. Other attract tracks and mode-1
layout remain unverified. No original volume lookup table or decoded audio is
embedded in source; the original loaded driver's selected record is read only.
Local supporting evidence: `build/movaudio/original-volume-evidence.txt` and
`build/movie-audio/driver-layout-evidence.txt`.

## Peak, RMS, clipping and gaps

All movie rows cover source movie time 1..120 s (119 s). dBFS uses 32768 as full
scale. Silence means both channels within 2 LSB for **strictly more than 5 ms**;
counts are divided by actual measured duration, not rounded movie duration.
Natural silence is counted too; the corresponding original span contains none.
Rail counts are observable WAV samples, not automatically clipping events.

| Capture/reference | Peak dBFS | RMS dBFS | s16 rail samples | Gaps >5 ms/min |
|---|---:|---:|---:|---:|
| Correct original ISO decode, native PCM sampled at movie playback time | 0.000 | -11.409 | 7 | 0 |
| Before: wrong layout, old catch-up, gain 0.7; callback WAV | -3.098 | -14.113 | 0 | 43.866 |
| Previous fix: correct layout/clock, gain 0.7; callback WAV | -3.098 | -14.525 | 0 | 0 |
| Final: original gain + bounded interpolation; callback WAV | -0.184 | -11.612 | 0 | 0 |
| Fight BGM/voices/effects before, producer seconds 35..46 | -0.137 | -13.588 | 0 | 0 |
| Fight BGM/voices/effects prior after, producer seconds 35..46 | -0.137 | -13.635 | 0 | 0 |

The final producer movie WAV has the same peak and RMS as the final callback
within rounding. Source-native 44.1 kHz seconds 1..120 give RMS -11.412 dBFS;
-11.409 above uses the existing playback clock 44144.144 Hz. Linear interpolation
and original scaling account for the final -11.612 dBFS. It matches the expected
original-level reconstruction, rather than normalizing movie loudness to fights.
The original movie is about 2 dB above the measured mixed fight section in RMS.
Fight rows are scene-level mixed audio, not isolated BGM masters or bit-identical
fight proofs.

Before has **87 gaps**, totaling **4479.75 ms**, maximum **325.04 ms**. The final
callback has none. Its whole-movie queue counter reports **0 missing frames**,
versus **232322 frames / 4840.04 ms** in the old baseline. The before WAV's
119-second span excludes movie boundaries, hence its smaller total than the
whole-movie counter. Its producer falsely reported zero gaps.

The final run logs **resampler clipped samples 0**, **callback movie clipped
samples 0**, and **producer movie clipped samples 0**. Both final WAV spans have
zero samples at the existing 32256 threshold as well as zero s16 rails. The raw
source's seven rail samples are inherent ADPCM decoding saturation; this patch
does not pretend to recover already-lost source peaks. Offline whole-reference
cubic audits found 10282 intermediate saturation samples with the wrong layout,
and 12 with the corrected layout, including 10 overshoots whose source neighbours
were below the rails. Those audit totals cover the entire reference, not just
this 119-second WAV section, and are not mislabeled as WAV rail counts.

Machine-readable evidence:

- `build/movaudio/loudness-baseline.json`: original, before, prior-after and fight
  section levels, exact sample counts, paths and gap definitions.
- `build/movaudio/after-native-level/device-linear-reference.json`
- `build/movaudio/after-native-level/mix-linear-reference.json`
- Corresponding `mix.wav`, `device.wav`, `stdout.txt`, `stderr.txt`, `params.txt`
  and `result.txt` under each capture folder.
- `build/movie-audio/catmull-audit.json` and `catmull-audit-512.json`: earlier
  offline overshoot audits, explicitly separate from output WAV rail counts.

## Continuous delivery, stereo, rate and video

The final independent comparison checks 12 separated stereo windows and then
**all 5712000 stereo frames** over the 119-second span against linear source
interpolation at the externally verified gain. It uses one fixed waveform onset;
it does not refit lag or gain inside the span. Maximum absolute sample error is
**1.00803 LSB**, residual RMS **-95.0787 dBFS**, and **0 samples exceed 4 LSB**.
This establishes no dropped/repeated content in that measured span within the
stated tolerance, complementing the zero-silence and queue counters.

Mean mono correlation improves **0.106205 -> 0.999999998987** on the callback;
strong stereo windows improve **0/12 -> 12/12**. Separate L/R checks and a
swapped-channel negative control are retained. Final fitted drift is **0 ms/s**
and residual lag spread **0 ms** at the tool's resolution. Source playback is
**44144.144 Hz**, the existing deliberate **+1.7321 cents** correction for the
port's 30.000 versus 29.970 fps presentation. A whole-capture timing fit including
baseline gaps is not described as pitch.

The same 3643 pictures take **129.199 s /28.189 fps before**, versus
**121.398 s /30.0005 fps final**. Host presentation hitches remain: the final
maximum served-picture interval is 258.434 ms. Zero audio gaps do not claim
perfectly smooth rendering. The existing player serves 3643 of 3675 file
pictures and closes with trailing audio queued; that end-of-movie behavior is
unchanged.

The ordinary SPU producer queue is distinct from the movie callback queue. The
retained fight-after captures show roughly 41..47 fps and ordinary host output
starvation. In the repeat, callback WAV seconds 45..62 have 51 digital-zero gaps
>=2 ms totaling 3889.40 ms. That older statistic uses a different threshold and
is not the requested movie >5 ms/min metric. This change does not solve slow-fight
output starvation or its adaptive-rate pitch modulation. Fight BGM/voices use
the original IOP per-channel DMA path, not the erroneous movie deinterleaver.

## Every game/build run

All game runs use isolated APPDATA, LOCALAPPDATA and OPENRECOMP_HOME, muted
playback (`PS3_AUDIO_MUTE=1`), background windows and BelowNormal priority. Two
heavy slots were atomically acquired for timing runs and released afterwards;
each build used one slot. The owner's launcher config SHA-256 stayed unchanged
before/after every successful game run. No live or local network game was needed
because no simulated guest state or protocol was changed.

| Run | Local result path | Result |
|---|---|---|
| Instrumented baseline relink | `build/movaudio/build-before.log` | Pass; audio object recompiled, cached game objects linked |
| 35 s probe | `build/movaudio/probe/` | Clean mixer WAV; no endpoint, hence no callback WAV |
| Baseline null-clock relink | `build/movaudio/build-before-clock.log` | Pass |
| 150 s full before intro | `build/movaudio/before/` | Completed; wrong layout and 4840 ms callback underrun reproduced |
| 70 s old-layout catch-up=0 A/B | `build/movaudio/catchup0/` | Completed; near 30 fps and zero movie callback underruns |
| Layout + scoped-clock relink | `build/movaudio/build-after.log` | Pass; audio, scheduler and override unity batch recompiled |
| 145 s full after intro | `build/movaudio/after/` | Completed; correct-reference correlation 0.999776, zero callback gaps |
| 65 s original-build fight | `build/movaudio/fight-before/` | Fight verified in frame_50s.bmp; clean close, mixer capture only |
| 65 s fixed-build fight | `build/movaudio/fight-after/` | Fight verified; close exceeded 8 s, killed (-1); valid captured audio |
| 65 s fixed-build fight repeat | `build/movaudio/fight-after-repeat/` | Fight verified; exit 0, producer BGM/voices present; underspeed device gaps remain |

| Continuation run | Local result path | Result |
|---|---|---|
| Volume-probe relink | `build/movaudio/HEAVY2.lock.stdout.log`, `.stderr.log`, `.result.txt`; `build-volume-probe-diagnosis.txt` | Compiler/linker completed; initial wrapper lost exit status and incorrectly reported failure; produced executable verified by succeeding probe; wrapper corrected |
| First volume-probe launch | `build/movaudio/volume-probe/failure-note.txt` | Failed before game start because preceding linker still held executable; no measurement; acquired locks released |
| 20 s actual volume probe | `build/movaudio/volume-probe-actual/` | Exit 0; category2=128 and fade command confirmed; original config hash unchanged |
| Original-level/linear relink | `build/movaudio/build-native-level.{stdout.log,stderr.log,result.txt}` | Exit 0; audio, scheduler and override rebuilt/relinked |
| 145 s final intro | `build/movaudio/after-native-level/` | Exit 0; zero movie underruns or new saturation; all-span reconstruction passes; config hash unchanged |
| Extracted production C++ gain/resampler harness build and execution | `build/movaudio/movie-level-harness.{stdout.log,stderr.log,result.txt}` | Exit 0; 32 native-gain cases, 12 rate/partition/gain cases, two bounds cases, 11 override invocations pass |

Build logs retain the installed vcvars helper's missing-vswhere diagnostic and
existing duplicate CloseWindow/ShowCursor plus /FORCE linker warnings. No new
compiler error remains. One exploratory apply-check against the old normalized
scratch copy failed; the authoritative read-only apply-check against the
unmodified dependency source passes (`build/movaudio/patch-check-followup.txt`).
The patch preserves the original dependency's mixed CRLF/LF context bytes.
No unrelated generated or original owner files were modified.

## Verification and reproduction

- `python -I tools/pss_audio_reference.py --self-test`: **12 pass**;
  `build/movaudio/reference-self-test-followup.json`.
- `python -I tools/test_movie_wav_compare.py`: **13 pass**;
  `build/movaudio/movie-wav-tests.txt`. Covers known delay/gain/drift, stereo
  swapping, silence thresholds including exactly 5 ms versus >5 ms, trailing
  silence, clipping observations, and repeated nonzero content invisible to a
  silence-only check.
- Extracted production C++ harness: pass; command/source provenance in
  `build/movaudio/movie_level_harness.{cmd,cpp}` and
  `movie_level_harness-source.json`. Chunked versus one-pass conversion differs
  by at most 1 LSB from floating-point rounding; signed extremes remain bounded.
- Previous extracted queue, atomic active-flag and diagnostic-clock harnesses
  remain under `build/movaudio/audio_{queue,active,clock}_harness.*`.
- Patch 88: `git apply --check` passes against original dependency tree.
  `git diff --check` passes. No full clean game rebuild or online pair was run.

```powershell
powershell -NoProfile -File tools/run_movie_audio.ps1 -Name verify -Seconds 145 `
  -Iso $iso -Elf $elf -Exe $runner -HeavyRoot $coordinationLocks
python -I tools/pss_audio_reference.py --iso $iso --sector $movieSector --size $movieSize `
  --wav build/movie-audio/reference.wav --json build/movie-audio/reference.json
python -I tools/movie_wav_compare.py --reference build/movie-audio/reference.wav `
  --capture build/movaudio/verify/device.wav --timeline `
  --expected-gain 0.9842848796106409 --json build/movaudio/verify/compare.json
```

The runner rejects an already-recorded run name instead of overwriting evidence.
`TEKKEN4_AUDIO_DEVICE_WAV` records the callback before master mute.
`TEKKEN4_AUDIO_TEST_CLOCK=1` explicitly enables the 48 kHz/10 ms diagnostic clock
only when no endpoint is ready. `TEKKEN4_AUDIO_STATS=1` exposes movie consumption
and saturation counters. All new capture paths remain local and ignored.

## Limits

Windows reported **AUDIO: Failed to initialize playback device** in the final
run. Callback WAVs use the real `onDeviceRequest` path driven by a diagnostic
host clock; they are **not hardware/loopback recordings**. They prove sample
values and host queue behavior, not endpoint-driver behavior. Physical playback,
a listening check and whether the owner still considers the original level too
loud remain unverified. The current evidence cannot honestly call excessive
nominal gain reproduced or claim subjective loudness fixed. Optional gain 0..1
is available, but another arbitrary attenuation is not described as original
volume restoration. Onset/dynamic fades, other movies, ending truncation and
slow-fight starvation have the limits stated above.

## Files and proposed commit

- `.gitignore`
- `runtime/tekken4_overrides.cpp`
- `patches/88-ps2xRuntime-movie-clock-and-device-diagnostics.patch`
- `tools/pss_audio_reference.py`
- `tools/movie_wav_compare.py`
- `tools/test_movie_wav_compare.py`
- `tools/movie_audio_check.py`
- `tools/run_movie_audio.ps1`
- `docs/MUSIC_FIX.md`
- `docs/MOVIE_AUDIO.md`

Patch 88 carries the ignored dependency edits to
`ps2xRuntime/include/runtime/ps2_audio.h`, `ps2xRuntime/src/lib/ps2_audio.cpp`,
and `ps2xRuntime/src/lib/Kernel/EeScheduler.cpp`. The staged override, generated
unity build, objects, executable, PDB and decoded audio remain ignored.

Proposed commit message: **Fix movie stereo decoding and pacing; restore original gain without resampler clipping**

Player-facing changelog lines (CHANGELOG.md was not edited):

- Correct intro-movie stereo decoding and prevent audio gaps after host stalls.
- Restore original sustained movie volume and remove interpolation clipping.

## Intro: the music is heard before the picture (2026-11-10)

Report: the intro's sound starts 2-3 s before its picture; in fights sound and picture are in sync.

What the runtime does (`runtime/tekken4_overrides.cpp`): `movieOpen` clears the queue and remembers the decoder's
picture count; `queueMovieAudio` decodes each unit as `movieRead` reaches it; `pushMoviePcm` holds that sound in
`g_movieHeldPcm` until `sceMpegGetPicture` has handed out the movie's first picture (checked on every push and once per
game frame from the 0x100 sound call) and only then gives it to the output (`ps2PushMoviePcm`). So the sound does not
start at the open. A line now says so on the host clock (QueryPerformanceCounter):
`[tekken4] movie start: open at .. s, first picture handed out at .. s, sound started at .. s`.

What the movie holds (decoded from the disc, picture with the runtime's own avcodec, sound as the runtime does):
pictures 0-52 are plain black (luma 16 everywhere), the scene fades in from picture 53 (1.77 s) to about picture 87
(2.9 s); the sound track is at full level (-1 dBFS peaks) from its first 10 ms. The video is 121.4 s, the sound 123.4 s.
The music over a black screen is in the movie itself.

Measured here (window recorded at 60 fps, no sound device on this PC), 5 runs each, seconds after the game's start:

| Build | movie open | first picture handed out | sound start | first visible (non-black) picture |
|---|---:|---:|---:|---:|
| before this change (5 runs) | - | - | - | 8.82-11.05 (no timing line) |
| this change, default (5 runs) | 6.99-7.11 | +133 ms | same instant as the first picture | 1854-1858 ms after the sound |
| `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` (5 runs) | 6.99-7.24 | +133 ms | 1801-1802 ms after the first picture | 54-61 ms after the sound |

The 1.85 s is the movie's own black lead (53 pictures at the 30 fps the pictures are handed out = 1.77 s) plus the
recording's threshold (a fade is seen 2-3 pictures in) and the display path; there is no hidden decoder delay.

`TEKKEN4_MOVIE_AUDIO_DELAY_MS=<ms>` (0..5000, default 0) holds the sound that long after the first picture. With 1770
the music starts with the first visible picture, but the whole track then sits 1.77 s later against the picture
for the rest of the movie, and the movie's close cuts that much more of the music's end. Default behaviour is
unchanged. Not checked: what a console does at this spot, and the sound at the device (no output device here).
The movie player is host output only; a rollback pair (RTT 60, 5,000 frames) on this build: 168 state hashes
compared, 0 different, match hash as on the integration build.

## Intro: does the delay reach the game, and an early start (2026-11-12, release-t4-016-dev)

Report: the intro's music starts well before the picture with every delay tried (0, 1770, 4000, 4300, 5000 ms).

**Through OpenRecomp-FGC 0.1.8 the setting does reach the game.** Scratch install of the published zips (launcher
v0.1.8, T4 0.1.5-beta built with the launcher's Bauen), started with the launcher's own Play code; the game's
environment was captured at process start.

| config.json `t4_intro_audio_delay_ms` | game env | `movie start` line |
|---|---|---|
| 0 | not set | first picture 133 ms after the open, sound at the same instant |
| 1770 (a JSON number) | `TEKKEN4_MOVIE_AUDIO_DELAY_MS=1770` | sound 1801 ms after the first picture, 2842 ms of sound held |
| 1770 in a file with a UTF-8 BOM | not set | OpenRecomp's `load_config` returns `{}` for such a file: every setting is lost |
| "1770" (a string) | not set | the adapter takes only an int |

New in patch 99n: with `TEKKEN4_MOVIE_SYNC` set, `[audio-device] movie sound reached the device callback at .. s`
(same host clock). It came 0.2-3 ms after `sound started` in every run (test clock, `TEKKEN4_AUDIO_TEST_CLOCK=1`), with
and without the delay: the delay moves the sound in the callback, not only in the queue.

So the owner's runs cannot have used a 0.1.5-beta program with the setting in force. On this PC the 0.1.7 dev
launcher's T4 folder (or017-dev\T4) was replaced by a v0.1.4 install at 22:39 on 2026-11-11 and built at 22:41; its
ps2EntryRunner.exe has no `TEKKEN4_MOVIE_AUDIO_DELAY_MS` at all (0.1.4 predates the switch), and its last run log
(22:48) has no `movie start` line. The dev home's config.json at 22:59 starts with a UTF-8 BOM (the backups made at
22:47/22:48 do not), which 0.1.8 also ignores as a whole. Either one keeps every delay at "too early".

**What the player sees in the first seconds** (`TEKKEN4_MOVIE_SYNC=2`: one line per game frame with pictures handed
out, the movie player's frame/shown words and the brightness of the presented picture; `=3` adds the player's block
0x1ccab00..0x1ccac80): the player takes every picture from the first one on, but shows nothing until its display
counter 0x1ccac20 leaves -1, at its 42nd picture (~1.4 s). The intro's own black lead is 53 pictures, so by default
the screen stays black for ~1.4 s of hidden start-up plus 11 shown black pictures, and the first scene (start of the
fade-in, picture 53) is on screen ~1.9 s after the open, 1.77 s after the music started.

**Prototype `TEKKEN4_INTRO_EARLY=1`** (off by default; runtime hook in patch 99n, policy in tekken4_overrides.cpp):
the MPEG stub drops 11 leading black pictures of the intro before they are handed out, so picture 53 lands on the
player's first shown slot; the sound is held until the player shows its first picture and then starts at that
picture's place (dropped + hidden pictures, 1768 ms of the track). Dropping all 53 black pictures was tried first: the
hidden start-up then swallowed pictures 53..95 (the fade-in), and numbering the guest's frame count with the stream's
own numbers made the game close the intro after one picture.

| Run (same build, launcher Play, test clock) | first scene on screen (brightness 7.8, movie picture 56) | sound at the device callback | music before the first scene |
|---|---|---|---|
| default | 2013 ms after the open | 133 ms after the open (movie picture 0) | ~1.78 s |
| `TEKKEN4_INTRO_EARLY=1` | 1645 ms | 1536 ms (movie picture 53, shown slot 42) | ~0 (the first shown picture is 53) |

The first scene comes 0.37 s sooner and the music starts with it; the remaining ~1.4 s of black after the Namco logo
is the game's own player start-up (it takes pictures but shows none), which this prototype does not change. Needs
the owner's ears: whether the start sounds right on a real device. Default unchanged.

Checks of the prototype: the device-callback capture (`TEKKEN4_AUDIO_DEVICE_WAV`) of the early run is the default
run's track from 84,252 frames on (expected 84,800 = 1768 ms; the difference is the onset detector's 11 ms),
correlation 1.0000 over 2 s, so nothing else in the sound changes. A whole intro with `TEKKEN4_INTRO_EARLY=1`: 3,642
pictures in 121.36 s (30.0 fps, max interval 34 ms), 0 ms sound gaps, 1,536 units, then the title screen and the
attract demo as usual. Runs: D:\t4-night\w018\t4next-runs\runs (p5_*, p6_early_full, intro_rel_*).
