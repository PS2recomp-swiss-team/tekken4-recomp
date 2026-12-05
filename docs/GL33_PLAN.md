# OpenGL 3.3 path for old graphics chips: plan (2026-11-10)

Branch `t4-gl33-018` (from `integration-beta-018` a0c2dfd). Plan and measurements only: no renderer code was changed.
Source read: the patched PS2Recomp tree of the integration build (`ps2xRuntime/src/lib/gs/gpu`, patches 22-99h applied):
`gs_hw_backend.cpp` (4,300 lines, the renderer T4 draws with), `gs_gl.cpp` / `gs_gl.h` (context, function table,
shared presentation), `gs_gl_state_cache.cpp` (redundant-call filter), `ps2_runtime.cpp` (window shader, `#version 330`).

Today: the game asks for an OpenGL 4.6 core context, then 4.5, 4.4, 4.3 (patch 90). Without one, or with one function of
the list missing, it shows a message and ends with exit code 4 (patch 99h). Intel HD 2500 / 4000 offer OpenGL 4.0,
HD 2000 / 3000 offer 3.1 on Windows.

## 1. Every GL feature the backend touches

"Loaded" = `Context::Create` asks the driver for it. **Required** = start-up fails without it today. "Called" = there is
a call site the T4 renderer can reach (section 2 says what a T4 frame really runs).

| Feature (functions) | Core since | 3.3 | 4.0 | 4.2 | 4.3 | Loaded today | Called by the T4 renderer |
|---|---|---|---|---|---|---|---|
| Buffers, VAO, vertex attributes, `glDrawArrays`, shaders/programs, uniforms (1i/1f/2f/4i/4f/1ui/4ui) | 2.0-3.0 | yes | yes | yes | yes | required | yes |
| Framebuffer objects, `glBlitFramebuffer`, `glFramebufferTexture2D`, `glReadPixels` | 3.0 | yes | yes | yes | yes | required (as "raster") | yes |
| `glMapBufferRange`, `glVertexAttribIPointer`, `glBindBufferBase/Range` | 3.0 | yes | yes | yes | yes | required | Map: ring only; the others never |
| Texture formats R8, R16UI, RG16UI, RGBA8, DEPTH16/24/32F; integer samplers; `texelFetch`, `textureSize`, `textureLod`, `flat`/`noperspective`, `dFdx` | 3.0 (GLSL 1.30) | yes | yes | yes | yes | - | yes |
| `glCopyBufferSubData` | 3.1 | yes | yes | yes | yes | required | no (frame-hash diagnostic only) |
| Sync objects (`glFenceSync`, `glClientWaitSync`, `glDeleteSync`) | 3.2 | yes | yes | yes | yes | required | yes (vertex ring quarters, shared picture slots) |
| Dual-source blending (`layout(location = 0, index = 1)`, `SRC1_ALPHA`) | 3.3 | yes | yes | yes | yes | - | yes (every blended draw) |
| `layout(location = n)` on vertex inputs | 3.3 | yes | yes | yes | yes | - | yes |
| Timer queries (`glQueryCounter`, `glGetQueryObjectui64v`, `glBeginQuery` ...) | 3.3 | yes | yes | yes | yes | required | no call site |
| Geometry shaders | 3.2 | yes | yes | yes | yes | no | not used |
| Tessellation shaders | 4.0 | no | yes | yes | yes | no | not used |
| Program binaries (`glProgramBinary`, `glGetProgramBinary`, `glProgramParameteri`) | 4.1 | no | no | yes | yes | required | no call site in the renderer (only the call filter passes it on) |
| `glTexStorage*` (immutable textures) | 4.2 | no | no | yes | yes | no | not used (`glTexImage2D` everywhere) |
| Image load/store (`imageLoad`, `glBindImageTexture`) | 4.2 | no | no | yes | yes | no | not used |
| `layout(binding = n)` | 4.2 | no | no | yes | yes | no | not used (samplers get `glUniform1i`) |
| `glMemoryBarrier` | 4.2 | no | no | yes | yes | required | no (old compute presentation only) |
| Compute shaders (`glDispatchCompute`) | 4.3 | no | no | no | yes | required | no (`PublishShared` frame hash: nothing calls it) |
| Shader storage buffers (SSBO) | 4.3 | no | no | no | yes | - | no (same dead path) |
| `glClearBufferData` | 4.3 | no | no | no | yes | required | no (same dead path) |
| `glFramebufferParameteri` | 4.3 | no | no | no | yes | optional | no call site |
| `glCopyImageSubData` | 4.3 | no | no | no | yes | optional | yes: every picture handed to the window (`PublishSharedTexture`) |
| `#version 430 core` in the 10 shader strings | 4.3 | no | no | no | yes | - | yes, but nothing in them is newer than GLSL 3.30 |
| `glBufferStorage` (persistent vertex ring) | 4.4 | no | no | no | ext. | required | yes; `PS2X_GL_VERTEX_RING=0` already uses `glBufferData` |
| `glTextureBarrier` | 4.5 | no | no | no | ext. | required (as "raster") | yes: draws that read the target they draw into |
| Direct state access (`glCreateTextures`, `glNamed*`) | 4.5 | no | no | no | ext. | no | not used |
| `glMaxShaderCompilerThreadsARB` | extension | - | - | - | - | optional | no call site |

Summary: 93 entry points are loaded, 59 are called by the renderer (62 with the shared presentation), and of those only
three are newer than OpenGL 3.3:
`glBufferStorage` (has a fallback), `glCopyImageSubData` (one call per picture) and `glTextureBarrier` (the real work).
Compute shaders, SSBOs, image load/store, memory barriers, `glClearBufferData`, program binaries and timer queries are
start-up requirements with no caller: left-overs of the first (compute) presentation path.

## 2. What a T4 frame really uses (measured)

No GL call trace exists in the runtime (`PS2X_GL_TRACE` does not exist). Used instead: the renderer's own counters,
`GOW_GS_HW_STATS=1` and `PS2X_GL_FBREAD_STATS=1` (draws that read their own target), one offline run of the integration
build (`D:\t4-night\w018\int-run\rt_integ`), boot, menus, character select, VS fight Kazuya vs Paul, laboratory,
6,250 game frames, 4K internal resolution, RTX 3090, LPs 16-23, BelowNormal
(`D:\t4-night\w018\runs\gl33_use1\stderr.txt`).

| What | Per 300 pictures | Meaning for 3.3 |
|---|---|---|
| Batches (draw calls) | menus 700-44,000 per 5 s, fights 112,000-166,000 per 5 s = about 370-550 a picture | plain 3.0-level draws |
| Draws reading their own target, Z kept in colour memory (`zalias`) | 293-325 = **1 a picture** (one 280-triangle pass) | needs the barrier or a copy |
| Draws reading their own target, shader blend (`soft`) | 0 in menus, 93-1,169 in fights = **0-4 a picture** | same |
| Destination alpha test (`date`) | 0 | - |
| A target sampled as its own texture (`self`) | 0 | - |
| Overlapping triangles inside such a draw (`split`) | 0 | no per-run barriers needed in these scenes |
| Channel shuffles | 0 | - |
| Palette read back from a render target | 0 | - |
| A target used as a texture of another draw | yes (tbp 0 and 0x2440: back-to-display copy, post pass) | ordinary sampling, fine in 3.3 |
| Depth formats | 16-bit (`zpsm 3a`) on fbp 0 | DEPTH_COMPONENT16, 3.0 |
| Vertex ring | persistent mapping, 64 MB | fallback exists |
| Picture to the window | `glCopyImageSubData`, once a picture | needs a replacement |

Not counted by the switch: draws with the wrapping blend (COLCLAMP = 0), which today get one barrier **per triangle**
("only the shadow-volume passes" in the source). Whether T4 has them and how many triangles they hold must be counted
before the copy fallback is sized (one line in `fbStats`).

So in play the features above OpenGL 3.3 are: the barrier before 1-5 draws a picture, one image copy a picture, the
persistent ring. Nothing else.

## 3. Minimal change set for an OpenGL 3.3 core path

| # | Change | Replaces | Cost |
|---|---|---|---|
| 1 | Context ladder 4.6, 4.5, 4.4, 4.3, then **3.3 core**; remember "old path"; `PS2X_GL_MAX_MAJOR=3` test hook next to `PS2X_GL_MAX_MINOR` | 4.3 minimum | 0.25 day |
| 2 | Function table: the unused 4.x loads become optional (compute, memory barrier, `glClearBufferData`, program binary, queries, `glBufferStorage`, `glTextureBarrier`); `hwRaster` no longer needs the barrier | hard start-up requirements | 0.25 day |
| 3 | Shader header chosen at run time: `#version 330 core` on the old path (10 strings; the bodies compile as 3.30: checked by reading, to be proven by compiling with the hook) | `#version 430 core` | 0.25 day |
| 4 | Vertex ring: old path = the existing `glBufferData` per batch (`PS2X_GL_VERTEX_RING=0` code), or one orphaned buffer per frame with `glMapBufferRange(INVALIDATE | UNSYNCHRONIZED)` if the per-batch call is slow on Intel | `glBufferStorage` | 0 (exists) to 0.5 day |
| 5 | **Barrier fallback**: before a draw that reads its own target, copy the target's colour (scissor box of the draw) into a scratch texture of the same size with `glBlitFramebuffer`, bind the scratch as `uDest` / as the sampled texture. 7 call sites; the per-triangle and per-run cases copy per run. At 640x448 a copy is small; 1-5 a picture measured | `glTextureBarrier` | 1-1.5 days |
| 6 | Picture to the window: `glBlitFramebuffer` between two framebuffers of the shared textures when `glCopyImageSubData` is missing (the RAM read-back fallback of patch 87 stays as the last resort) | `glCopyImageSubData` | 0.25 day |
| 7 | Message of patch 99h, README / TOASTER / PERF / launcher texts: "OpenGL 3.3"; exit code 4 only below that; log line `[gs-gl] OpenGL 3.3 core context (old path)` | texts | 0.25 day |
| 8 | Proof on this PC with the hook: picture parity old path vs 4.6 path (frame dumps, all stages, movie, menus, 16:9, every internal resolution), speed, rollback pairs old-vs-new path (pictures are host side: the state hash must not move) | - | 1 day |
| 9 | A real Intel HD 4000 / 2500 PC: driver bugs, speed | - | 1-2 days, needs the hardware |

Total: **3-4 agent days** for a path that runs here under the hook (items 1-8), plus 1-2 days on real hardware.
That is less than the 8-12 days of the study: the shaders are already GLSL 3.30, the formats are OpenGL 3.0, the ring
already has its fallback and the compute code is dead. The risk sits in item 5 (rare cases: overlapping triangles,
the shadow-volume wrap) and item 9 (Intel's old Windows drivers).

### What the 3.3 path does not reach: HD 2000 / 3000 (OpenGL 3.1)

Sandy Bridge graphics stop at OpenGL 3.1 / GLSL 1.40 on Windows. On top of the list above they need:
`#version 140` shaders with no `layout(location)` (attributes and outputs bound with `glBindAttribLocation` /
`glBindFragDataLocationIndexed`); **dual-source blending**, which is core only in 3.3: if the driver has no
`ARB_blend_func_extended`, every GS blend goes through the shader blend that reads the target (then nearly every
blended draw needs the copy of item 5: hundreds a picture, slow); sync objects from `ARB_sync` or `glFinish`.
Estimate 2-3 more days and it cannot be checked without such a PC. Whether those drivers have the two extensions has
to be read from a real HD 3000 (`glGetStringi(GL_EXTENSIONS)`); it is not known here.
Expected speed there (study, section 2) is low anyway. Recommendation: build the 3.3 path (HD 2500 / 4000, and old
Radeon / GeForce cards with 3.3 drivers), keep the message for 3.1.

## 4. Next steps, in order

1. Count the per-triangle wrapping-blend draws in fights of all stages (one counter).
2. Items 1-4 and 6-7 (one day): the game starts under `PS2X_GL_MAX_MAJOR=3`; pictures are right wherever no draw
   reads its target.
3. Item 5, then the parity proof (item 8).
4. A used HD 4000 laptop or an i5-3570 desktop for item 9. Without it the path ships as "untested on real hardware".

## 4a. Implementation status (branch t4-gl33-020, 2026-11-11)

Branch `t4-gl33-020` from `release-t4-015-final` 2bf211d. Everything is in one PS2Recomp patch,
`patches/99l-GL-OpenGL-3.3-path-for-old-graphics-chips.patch` (applies after 99k; only `gs_gl.cpp`, `gs_gl.h`,
`gs_hw_backend.cpp`). Earlier work not reused as code: branch `t4-gl-old` (3adbd5b, patch 91, Codex, 2026-11-04,
based on patch 90) went further (GLSL 140, no dual-source blend, GL 3.1 for HD 2000/3000) and never reached the
release line; it touches the same files as 99d/99h, so this branch follows the smaller plan above instead.

Done (items 1-6 of section 3):

- Context: 4.6, 4.5, 4.4, 4.3, then **3.3 core** (log `[gs-gl] OpenGL 3.3 core context (old path: ...)`). Test hooks:
  `PS2X_GL_MAX_MAJOR=3` forces the 3.3 path on any PC, `PS2X_GL_MAX_MAJOR=2` asks for nothing (the message).
  The message box and exit code 4 now come only below 3.3 and name OpenGL 3.3.
- On the 3.3 path every entry point above 3.3 is null even when the driver hands it out (NVIDIA does), so this PC
  behaves like a 3.3 driver. Vertex ring -> `glBufferData`; `glCopyImageSubData` -> framebuffer blit into the
  window's shared texture; shaders `#version 330 core` (they compile unchanged on NVIDIA: no shader error).
- Texture barrier: used if the driver lists `GL_ARB_texture_barrier` / `GL_NV_texture_barrier` (the 3090 does);
  `PS2X_GL_TEXTURE_BARRIER=0` never uses it. Without it, every draw that reads its own target reads a copy made with
  `glBlitFramebuffer` at the places the 4.x path calls the barrier (box of the next triangles + 2 px; the whole
  target when the target is sampled as a texture). `[gs-gl33]` lines count draws, copies and pixels a picture.
- `PS2X_GL_SHOTS=<tick>,...`: the composed picture at guest vsync ticks to `gl_shot_t<tick>.ppm` (frame-exact
  picture comparisons). Run harness and tools (local, not in git): `D:\t4-night\w018\gl33-020-run`
  (`run.py`, `compare.py`, `batch1.sh`, `batch2.sh`).

Measured on this PC (RTX 3090, driver 621.14; same scripted offline VS: boot, menus, select, the script's stage,
fuzzed fight; 110 s; LPs 16-23, BelowNormal, other agents' jobs running), 14 pictures per run at fixed vsync ticks:

| comparison | game state hash (rb_frames.log) | pictures byte-identical |
|---|---|---|
| 4.6 vs 3.3 with copies, native | 6,538 frames, 0 different | 13 of 14 (tick 6000: see below) |
| 4.6 vs 3.3 with ARB_texture_barrier, native | 6,579 frames, 0 different | 13 of 14 (same tick 6000 picture as the copy run) |
| 3.3 copies vs 3.3 barrier, native | 6,538 frames, 0 different | 14 of 14 |
| 4.6 vs 3.3 with copies, 4K internal | 6,589 frames, 0 different | 14 of 14 |

| 4.6 vs 3.3 with copies, native, second pair, ticks 3600 and 5997-6003 | 6,582 frames, 0 different | 8 of 8 |
| 4.6 with `PS2X_GL_VERTEX_RING=0` vs 3.3 with copies, same ticks | - | 8 of 8 |

The one different picture (first 4.6 run, tick 6000) is byte-identical to the picture of tick 5999 of the second
4.6 run: that run's present for tick 6000 still showed the previous guest frame (presentation age), not a rendering
difference. So on this GPU the 3.3 path draws every compared picture exactly like the 4.x path, with copies or with
the barrier extension, at native and at 4K.

Draws reading their own target are far more than the plan's 1-5 (counted on the Laboratory): here 1 a picture in
menus, **11-38 a picture in the fight**, 10-99 copies a picture (wrapping-blend draws copy per triangle), 1.9-3.0
Mpixel copied a picture at native, 43-67 Mpixel at 4K. Speed on the 3090: 60-61 presents a second in every mode;
GS worker thread 627 vs 628 ms/s at native, 594 vs 653 ms/s at 4K (+10 %); frame pacing within the run-to-run
noise of this busy PC. That is no proof for an old chip: on an HD 4000 (shared memory, ~25 GB/s) 3 Mpixel a picture
is ~1.4 GB/s of copies at native; at higher internal resolutions the copies grow with the pixel count, so the 3.3
path should stay at native or Lowest there.

Not done:

- The Radeon iGPU of this PC: Windows gives every OpenGL process the primary display's driver (NVIDIA). A window on
  the Radeon's monitor still got NVIDIA 4.6 (`glprobe.py`). Testing on it needs a Windows graphics setting (per-app
  GPU preference, Settings > Display > Graphics; documented for DirectX, not known to steer OpenGL between two
  vendors' cards) that only the owner should set: not done by the agent (2026-11-12). The shaders were read for GLSL 3.30 strictness (explicit
  `uint()` / `u` literals everywhere, no 4.x built-ins), not compiled by a strict driver.
- Item 7 player texts (README, TOASTER.md, launcher, release notes): unchanged on purpose until a real old PC has
  run it. Item 9: an Intel HD 2500/4000 PC (driver bugs, speed).

Follow-up (2026-11-11, 23:40, after OWNER_DONE):

- Message below 3.3: `PS2X_GL_MAX_MAJOR=2` (no context at all) -> `[gs-hw] the game cannot draw on this PC (OpenGL
  3.3 core context unavailable (the graphics driver offers no OpenGL 3.3-4.6)): stopping, exit code 4` after 3 s
  (`PS2X_NO_MESSAGE_BOX=1` in the harness, so the box itself was not looked at; its text is in `gs_gl.cpp`).
- Rollback pairs, one game forced to 3.3 with copies (`PS2X_GL_MAX_MAJOR=3;PS2X_GL_TEXTURE_BARRIER=0`), the other
  on 4.6, same exe; harness `D:\t4-night\w018\pair.py` (scripted VS, both pads fuzzed from 2700, 3 % loss, 5 ms
  jitter, to logical frame 6000), report `tools/net_smooth_report.py`:

| pair | 3.3 side | hashes compared / mismatches (each side) | NETHASH vs the RTT 60 pair | game f/s | frame p50 3.3 / 4.6 side | rollbacks/s, depth 3.3 / 4.6 side |
|---|---|---|---|---|---|---|
| RTT 60 (`runs\gl33_020_rtt60`) | host | 199 / 0 | (reference) | 36.6 / 36.7 | 20.6 / 16.3 ms | 6.0, 6.4 / 0.7, 2.1 |
| RTT 150 (`runs\gl33_020_rtt150`) | joiner | 199 / 0 | 407 frames, 0 differ | 38.8 / 38.8 | 19.6 / 16.4 ms | 8.2, 5.0 / 3.7, 2.3 |

  Same game on both sides and in both pairs (every NETHASH equal to the RTT 60 pair's).

  Speed is not settled. The two mixed pairs (23:38-23:45) ran at 37-39 game f/s; two later 4.6-only pairs at RTT 60
  (00:24-00:35, same exe, same script) ran at 52-53: both games on 4.6 (`runs\gl33_020_rtt60_ctl`: 52.2 / 52.3,
  0 mismatches) and the host on 4.6 with the vertex ring off, i.e. `glBufferData` per batch as on the 3.3 path
  (`runs\gl33_020_rtt60_noring`: 53.2 / 53.2, 0 mismatches) -- so the ring fallback costs nothing measurable here.
  What speaks for outside load during the mixed pairs: the EE thread needed 30-33 Mcycles per live frame on BOTH
  sides there (the 4.6 side included) against 25-26 in the later pairs, and the long GPU waits at the vblank sync
  were on the 4.6 side (p95 94-121 ms) while the 3.3 side's were p95 18 ms. What speaks against: the 3.3 side had
  the higher frame p50 (19.6-20.6 against 16.3-16.4 ms) and the deeper rollbacks. A repeat of the mixed pair right
  after the control was queued and cancelled (the coordinator needed the heavy lock for the release); it is the
  next run: mixed vs 4.6-only, interleaved, two each.

## 5. The three known graphics / intro issues (docs/KNOWN_ISSUES.md)

### Bright dots on the beach at high resolution

Known now (two offline runs of the integration build, same script, VS Kazuya vs Paul on the beach, the displayed
buffer written out at the same picture with `GOW_GS_HW_DISPDUMP=4500`; native 640x448 and 4K 3086x2160; the game
state hash of both runs is equal, e.g. frame 4400 `06426d59fd73d65a`: the internal resolution does not reach the game):

- The sand itself is clean at 4K: no speckles in the sand texture in this picture.
- The dots are the game's own **dust particles** (kicked up when a fighter moves or falls on the sand). Each one is a
  sprite smaller than one PS2 pixel. At native resolution most of them miss every pixel centre and are not drawn; the
  rest are one soft pixel: about 8 visible in the compared area. At 4K every particle covers some host pixels, so all
  of them are drawn (about 25 in the same area) as small sharp bright points. More dots, each sharper: that is what
  "bright dots at high resolution" looks like here.
- So this is not a wrong texture, blend or depth result; it is the effect drawn at a finer grid, like any upscaling
  PS2 renderer does. No renderer change was made: there is no small fix with a clear cause, only a choice
  (draw sub-pixel sprites as the native grid would: fewer, softer dots).
- Also seen in the 4K picture, much fainter: a thin dotted diagonal across a dust cloud (the shared diagonal of a
  quad). Not identified.

Pictures (not in git): `D:\t4-night\w018\gl33\pics\beach_native_p4500.png`, `beach_4k_p4500.png`,
`beach_dust_native_vs_4k.png` (same area side by side), `beach_dots_zoom_native_vs_4k.png`.

Next test: the owner looks at `beach_dots_zoom_native_vs_4k.png` and says whether these are the dots he meant. If yes:
decide between "as it is" and a native-grid rule for sprites under one PS2 pixel (then: a counter of such sprites per
picture, the rule behind a switch, before/after picture of this same frame, rollback pair). If no: a screenshot or the
stage / moment from the owner, then the same two-resolution dump there. The faint diagonal: dump the batches of that
draw (`GOW_GS_HW_RTDUMPAT` with a range around the dust draws) and look at its vertices.

### Widescreen: objects at the picture's sides pop in (16:9)

Known (docs/WIDESCREEN.md): widescreen is host side only (the GS frontend squeezes x); the game still culls stage
objects against its 4:3 view, so an object at a 16:9 side is submitted only while part of it is inside the 4:3 view.
A host-only change cannot draw what the game never submits. Changing the camera words changes gameplay state
(fighter screen positions feed the camera and the fight), so those are not used. Branch `widescreen-edge-018` has no
commit: the report was not reproduced.

Next test: (1) get the stage and moment from the report (the player video: Mall, right edge); (2) run that stage at
16:9 and 4:3 with the same script, `PS2X_WS_DEBUG=1` and picture dumps every few frames while the camera turns, and
find one object that is missing at the side; (3) find the game's visibility test for stage objects (the function that
decides per object before VU1 gets it) and check in a measure run whether widening only that test leaves every state
hash equal (it may write nothing but draw lists; the EE cycle count per frame must stay equal too, or the two aspect
ratios desync online). Only then is a fix possible, and it is a guest change that needs the full pair proof.

### The intro's music starts before the intro video

Known (branch `intro-av-018`, 927ebf2, not in `integration-beta-018`): the movie on the disc opens with 53 black
pictures (1.77 s) and a fade-in while its sound track is at full level from the first 10 ms; the runtime starts sound
with the first picture it hands out, so the music over black is in the movie itself. That branch logs the start times
and adds `TEKKEN4_MOVIE_AUDIO_DELAY_MS` (default 0; 1770 starts the music with the first visible scene but shifts the
whole track against the picture). Not a graphics fault.

Next test: the owner listens with sound on (this PC had no check at the output device), and the same seconds are
compared with PCSX2 or a console: if those also play music over the black lead, the item leaves the known issues;
if not, find what the console does with the first 1.77 s (a later sound start or an earlier picture start).
