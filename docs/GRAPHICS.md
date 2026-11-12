# Graphics: progressive 480p, internal resolution, anti-aliasing (US build SLUS-20328, GL GS backend)

Status 2026-10-30. Goal (user): the picture of a real PC port: no interlace lines, no upscaling seams, sharp at high
resolutions, anti-aliased, settings like T5DR Online. All switches are environment variables of the game process
(the launcher, `launcher\t4core.py`, sets them). Defaults are in **bold**.

## Settings (launcher list)

| setting | switch | values | notes |
|---|---|---|---|
| Internal resolution | `TEKKEN4_INTERNAL_RES` | lowest, **native**, 1080p, 1440p, 4k, auto | T5DR's steps. Picture height 448 x scale: lowest 0.5x (224 lines), native 1x (448, the PS2's), 1080p 2.41x, 1440p 3.21x, 4k 4.82x. auto = the step of the window's monitor (largest of 1080p/1440p/4K not taller than its desktop, else native), at most 1080p on integrated graphics (GL renderer string: Intel without Arc, Radeon "Graphics"/Vega APUs, software renderers). |
| (raw override) | `PS2X_GS_HW_SCALE` | a number (0.5 .. 8, fractional ok) or a step name | wins over `TEKKEN4_INTERNAL_RES`; kept for tools and old launchers. The launcher should set `TEKKEN4_INTERNAL_RES` (or put the step name into `PS2X_GS_HW_SCALE`) instead of the old integer scales 1..5. |
| Progressive scan | `TEKKEN4_PROGRESSIVE` | **1**, 0 | 1 = the game's own 480p mode: full 448-line frames, no fields, no line doubling. 0 = NTSC interlaced FRAME mode as on a TV. Netplay always uses the default (both peers the same). |
| Anti-aliasing | `TEKKEN4_AA` | off, **fxaa**, smaa, ssaa2, ssaa3, ssaa4, msaa2, msaa4, msaa8; `+` combines (e.g. `ssaa2+fxaa`); 1/on = fxaa, 0 = off | fxaa = FXAA 3.11 (quality preset) on the presented picture. ssaaN = the scene drawn N times larger per axis and averaged down (true supersampling; costs N^2 the fill rate). msaaN = N samples per pixel done as SSAA (sqrt N per axis), see "Why no MSAA". The drawn size is capped at 8x native (4K + msaa4 draws at 8x = 1.66x per axis). smaa = FXAA (SMAA needs its precomputed lookup textures, not in this tree). `TEKKEN4_FXAA_SUBPIX` = FXAA sub-pixel amount 0..1 (**0.5**). |
| Anisotropic filtering | `TEKKEN4_ANISO` | 1/off, 2, **4**, 8, 16 | filtered taps along the long axis of each pixel's texture footprint for filtered 3D draws (the game has no mipmaps): sharper, less shimmering floors at a distance. 8 cost the 4K step 3.4 fps on the Arena stage (56.6 vs 60.0), hence 4. |
| 2D / HUD | `TEKKEN4_HUD` | **soft**, sharp | sharp = "sharp bilinear" for magnified 2D sprites of game textures (HUD, menus, fonts, portraits): each texel keeps its colour with a one-pixel smooth edge instead of the GS's bilinear blur stretched over several pixels. Only above native. |
| Fullscreen | `TEKKEN4_FULLSCREEN` | **0**, 1/borderless, exclusive | 1 = borderless fullscreen on the window's monitor; exclusive requests exclusive fullscreen at the monitor's resolution. **F11 or Alt+Enter** toggles while playing (patch 83); Enter alone is the pad's Start. No latency saving is established for a player's setup. |
| Window scaling | `TEKKEN4_WINDOW_FILTER` | **area**, sharp, bilinear, nearest | how the picture is scaled to the window: area = averages all picture pixels under a window pixel when the picture is larger (a 4K picture in a 1080p window = supersampling), bilinear when it is smaller; sharp = sharp bilinear when enlarging (native in a big window). |
| Widescreen | `TEKKEN4_WIDESCREEN` | **0**, 1 (on/16:9) | 1 = fights and every other 3D scene at 16:9 with a wider view; the HUD keeps its 4:3 shape in the middle; menus, movies and loading screens stay 4:3 (pillarboxed). Host-side (the GS draws the game's 4:3 3D 3/4 as wide and fills the sides with what the game draws beyond the 4:3 edges); offline the game's stage culling also uses the 16:9 view (`TEKKEN4_WS_CULL`, default on, never online), so railings, glass and shop fronts at the sides no longer pop in. Online the simulation is the same: a 16:9 and a 4:3 player play together. **F9** toggles it in the game. docs/WIDESCREEN.md. |

Developer switches: `PS2X_GL_SPRITE_SNAP=0` (old sprite edges), `PS2X_GL_REGION_LINEAR=0` (CLAMP region modes point
sampled as before), `PS2X_GS_NATIVE_LINES` (picture height the steps are computed from, 448).

Suggested: a strong graphics card at a 1440p screen: `TEKKEN4_INTERNAL_RES=auto` (= 1440p), AA fxaa; for the best
picture `TEKKEN4_INTERNAL_RES=1440p` + `TEKKEN4_AA=ssaa2+fxaa` (draws at 2880 lines; fps not measured yet). Integrated graphics: auto
(1080p at most) or native.

## Online boot input

| setting | switch | values | notes |
|---|---|---|---|
| Automatic Versus boot | `TEKKEN4_NET_AUTO_VS` | **on** (unset or anything except 0), 0 | Netplay only: the host's pad walks title, first-boot difficulty prompt and MODE SELECT to VS character select, each press chosen from the game's scene/menu state; lockstep until select shows, then the players pick. P2 and real pads are neutral meanwhile. Both PCs must agree (checked at HELLO). See `docs/DIRECTFIGHT_T4.md` "Online boot". |
| Automatic Versus bound | `TEKKEN4_NET_AUTO_VS_END` | **3000**, integer 1..3600 | Logical frame at which the players take over if VS select was not reached (unknown screen). Peers must agree. |
| Online memory card | `TEKKEN4_NET_CARD` | **session**, shared | Netplay only: session = mc0/mc1 in the game's working folder (an empty card per match); shared = the game folder's card (offline save; both PCs need the same save). Peers must agree. |

## 2026-11-10 (gfx-015): flicker on AMD -- Shinjuku, Building (PS2Recomp patch 99d)

Player report (AMD PCs, owner confirms): walls, reflective door frames, doors, paintings and phone booths flicker or pop
in on Shinjuku and the Building stage, worse in widescreen; the Building backdrop shows scattered dark dots and
see-through glass. No AMD card here (the 7950X iGPU drives a monitor, but Windows gives the process the ICD of the
primary display: an OpenGL context on it was not possible without changing a Windows graphics setting), so the cause
was found by making this PC behave like another GPU (test hook below) and by finding every place where the picture
depended on undefined or vendor-specific GL behaviour. Three of them, all in `gs_hw_backend.cpp`:

1. **Depth ties (the walls/doors/booths/HUD flicker).** The fight scenes use Z16 (PSMZ16S, Z values 0..~3,700 here).
   The game draws many layers at the same Z with ZTST GEQUAL: the stage backdrop over the layer before it, door frames,
   paintings and glass on their walls, reflection passes, HUD bars and names. On the GS they compare equal (integer Z).
   The renderer kept depth in a 32-bit float buffer, so who won came from the last bits of the GPU's depth
   interpolation, which differ between vendors (the 16:9 squeeze changes every triangle's slopes, so likely also which
   pixels lose -- not measured on AMD).
   `PS2X_GL_ZBIAS_TEST=<steps>` moves each draw's depth by +-that many Z steps (sign per draw), a stand-in for another
   GPU's rounding. At 0.005 steps the old renderer changes up to 91,129 of 286,720 pixels of a frame (Building: the
   backdrop building vanishes; Shinjuku: up to 24,144, the HUD bars, timer and names vanish, lighting passes change);
   picture: `logs\gfx015\evidence\depth_noise_*.png` (old | old + noise | new + noise). Fix: depth buffers in the GS's
   format, fixed point (Z16 -> `GL_DEPTH_COMPONENT16`, Z24 -> `GL_DEPTH_COMPONENT24`, Z32 stays 32-bit float): the GPU
   rounds the incoming depth to the same integer steps before the test, so equal layers are equal on every GPU. The
   format follows ZBUF.PSM of draws that test or write Z (the game also sets Z24 on HUD draws without a Z test; those
   leave it alone, else the buffer would be recreated mid-frame). With the fix the same noise changes at most 134
   (Building) / 203 (Shinjuku) pixels a frame: single pixels where a sloped surface crosses a step, which another GPU
   only meets when two layers have different vertices. `PS2X_GL_ZFORMAT=float` = old buffers.
   A first try rounded the depth in the shader (`gl_FragDepth`): same robustness, but it switches off early depth
   rejection; the 4K fight fell from 39.7 to 18.2 fps. Not used.
2. **Overlapping triangles in a draw that reads its own target (the dots; likely the see-through glass).** Shader blends with Ad
   (`Cs*Ad + Cd`: the glass / reflection quads; `Cd*As` decals), DATE, Z in colour memory and sampling the target get
   one `glTextureBarrier` before the draw. It only makes EARLIER draws visible: a triangle drawn over an earlier
   triangle of the same batch read an undefined value -- NVIDIA returns the old pixel (the earlier layer is lost), AMD
   returns garbage. `PS2X_GL_FBREAD_STATS=1`: in fights 30-85 such draws a frame, about one of them with overlaps:
   on Building the large reflective glass panels of the backdrop (`PS2X_GL_FBREAD_TINT=1` paints them magenta:
   `logs\gfx015\evidence\overlapping_glass_draws_building.png`, the panel of the player's screenshot), on Shinjuku the bank sign.
   Fix: those batches are drawn in runs of non-overlapping triangles (separating axis test, shared edges do not count;
   at most 512 triangles a run) with a barrier between runs; the alpha-test fail pass gets its own barrier.
   On NVIDIA the bank sign gets its glow back (`logs\gfx015\evidence\sign_overlap_before_after.png`). `PS2X_GL_FBREAD_SPLIT=0` =
   old single draw.
3. **Discard before derivatives.** The Z-in-colour and DATE tests discarded before the texture lookup took `dFdx/dFdy`
   (undefined in a 2x2 quad with a discarded fragment; AMD's compiler ends those lanes): the anisotropic/sharp
   footprint of neighbouring pixels was garbage there. They now discard after the lookup. No picture change on NVIDIA.

**Widescreen, not fixed (host-only cannot):** the game culls stage objects against its own 4:3 view, so at the 16:9
sides objects (a floor piece, a wall, a booth) appear only once they reach the 4:3 frustum and disappear again (most
likely the black wedge at the right edge of the player's Mall video, where no floor is drawn; not traced to the culling
code). Fixing it needs the game's culling widened, a guest change (docs/WIDESCREEN.md). This part of "worse in
widescreen" remains.

Checks (exe = 0.1.4 runtime + 99a/99b + 99d, same `ps2_game.dll`; scripted Kazuya vs Paul, `TEKKEN4_RB_MODE=measure`,
LP 16-31, below normal, muted; runner and scripts in `logs\gfx015`):
- Game state: `TEKKEN4_RB_FRAMEHASH=1` full state hash, 4,848 of 4,848 frames identical old vs new exe (Building 16:9).
- Pictures, old exe vs new exe, same script, 4 frames each
  (pixels changed by more than 24 levels per frame, of 286,720):

  | stage | 4:3 | 16:9 | what changes |
  |---|---|---|---|
  | Parking | max 338 | max 359 | single pixels on window and door frame edges (depth ties now integer) |
  | Arena | max 23 | max 20 | nothing visible |
  | Laboratory | max 60 | max 41 | pipe edges |
  | Forest (jungle) | max 2,067 | max 2,772 | sunlight patches on the ground: overlapping light layers now add up (fix 2). With `PS2X_GL_FBREAD_SPLIT=0` the difference falls to 809, about what two runs of the old exe differ by here (886: this stage is not frame-exact) |
  | Building (16:9, 60 frames) | | max 223 | frame edges |
  | Shinjuku (16:9, 60 frames) | | max 2,214 | the bank sign's glow (fix 2), booth frame edges |

  Pictures (old | new | changed pixels): `logs\gfx015\evidence\old_new_*_nvidia.png`.

  The new exe with `PS2X_GL_ZFORMAT=float` + `PS2X_GL_FBREAD_SPLIT=0` gives the old picture (Building 16:9, 30 frames,
  byte-identical).
- Speed (Building fight, frames 3600-4400): native 60.0 fps both; 4K 59.3 (float buffer) vs 60.0 (16-bit buffer).
- Rollback self-test (`TEKKEN4_RB_MODE=test`): not usable on this setup -- the old exe too ends at the test's first
  snapshot (`logs\gfx015\runs\rbtest_base`); the measure-mode state hash above stands in for it.
- Not proven: a real AMD card (none usable here), Intel GPUs, the player's exact frames.

## 2026-11-12 (t4-gfx-016): glass and reflections, 0.1.5-beta report

Player report (0.1.5-beta): the flicker is much better but still shows a little; glass and reflective parts still
disappear or bug out sometimes (Building B glass, Shinjuku A/B/C glass and metal, Garage glass/metal, Mall B/C railings
and glass); owner: also at the widescreen edges outside the 4:3 area.

**Widescreen edges: found and fixed (offline).** The railings, glass panes and shop fronts there were never drawn: the
game culls stage objects against its 4:3 view (FUN_00181108). Offline the culling now uses the 16:9 view; online it
stays 4:3 on both PCs. docs/WIDESCREEN.md "Objects at the sides" and "Measured" (4:3 state hash and pictures identical
to the base exe; at 16:9 the 4:3 centre identical in every compared picture, the sides filled; rollback pair 16:9 vs
4:3 with 0 mismatches).

**Glass and reflections at 4:3: not reproduced on this PC (RTX 3090).** How the stages draw glass (draw dumps,
Building B): a mask pass (`Cs*As + Cd`, ATST NEVER + AFAIL FB_ONLY: colour and alpha, no Z) writes the reflection
strength into destination alpha, then the reflection pass (`Cs*Ad + Cd`, a T8 environment texture) reads it; both test
Z GEQUAL against the pane drawn before. 10-20 such shader-blend draws a picture in fights (`PS2X_GL_FBREAD_STATS`).
Checked, scripted VS fights (Kazuya vs Paul, both pads fuzzed from frame 2700), a picture every 10 frames from 3000 to
6000 (301 per run), runner `D:\t4-night\w018\t4gfx-run` (local):

- Against the runtime's CPU GS renderer (`PS2X_GS_BACKEND=cpu`: integer Z, the GS blend in integers; it has its own
  dots on the fighters and sometimes returns a half-drawn picture, those frames skipped) at native: no frame where glass,
  a reflection or a railing is missing or different. Pixels off by more than 48 levels after a 5x5 median, mean per
  picture: Building B 318, Shinjuku A 2,486, B 639, C 676, Parking (Garage) 174, Mall B 289 (Mall C not run against the CPU renderer); what differs is
  effect glow (the EWGF arc is brighter in GL), frame edges and the CPU renderer's own dots.
- 1080p (scaled down to native for the comparison): Building B mean 443, the same picture.
- Consecutive pictures (Building B, frames 3880-4000, every frame): the panes show the same reflection from frame to
  frame; the only one-frame outliers are fast fighter limbs.
- Texture barrier vs forced copies (PS2X_GL_TEXTURE_BARRIER=0 on the OpenGL 3.3 path of patch 99l, built on this base
  for the test only): Building B 301 of 301 pictures byte-identical to the 4.6 path, Shinjuku B 287 of 301 (the other 14
  differ by 1-3 pixels). The feedback handling does not change the picture on NVIDIA.
- Vertex Z beyond the Z16 range (the renderer wraps it to the low 16 bits, the GS clamps): in fights only the shadow
  map (Z test ALWAYS) and HUD draws at 0x0FFFFFF0 (GEQUAL, wins either way). Not the cause.
- Pass/fail order of alpha-tested draws: the stages draw nearly everything with ATST EQUAL 0x80 + AFAIL FB_ONLY, and the
  renderer draws all passing fragments of a batch before the failing ones, where the GS goes triangle by triangle.
  About a third of those batches have overlapping triangles (Shinjuku A: 24,428 of 75,900 per 300 pictures). The
  difference only ever adds a translucent (failing) layer in front of an opaque one of the same batch that the GS would
  have painted over; it never removes glass, and the CPU comparison shows no visible case. Left as it is.

So on this GPU the glass is drawn like the reference in every compared picture. What remains for the report is a GPU
difference (the player's card is not known here; 99d's report came from AMD) or a moment the scripted fights do not
reach.

Which layers still depend on the GPU's depth rounding (the "tiny bit" of flicker left after 99d): the same runs with
`PS2X_GL_ZBIAS_TEST=0.05` (every draw's depth moved by +-0.05 Z step, a stand-in for another GPU's interpolation) change
up to 805 pixels a picture on Building B and up to 5,531 on Shinjuku B (> 24 levels; 0 of 301 pictures identical). What
changes are thin diagonal stripes of the floors' shine layer and dots of the fighters' highlight pass: layers drawn over
a surface with ZTST GEQUAL but with other vertices (a sloped plane interpolated from other corners), so a tie is decided
by the last bits of the interpolation on any GPU. The glass panes and shop windows did not change
(`D:\t4-night\w018\t4gfx-run\pics\zb05_shinb_f3780.png`, `..._f5260.png`). Not changed: a depth tolerance for such
layers (+x step on Z-masked GEQUAL draws) would fix the stripes but also lets a layer through that the GS hides by one
Z step (HUD parts are stacked that way), and a half step rounds differently per GPU; it needs a check on an AMD card
first.

With the owner's settings (his launcher: internal resolution auto = 1440p, scale 3.214, FXAA, aniso 4, 4:3,
progressive), same scripted fights, RTX 3090: this branch, the 0.1.5 renderer with 99d switched off
(`PS2X_GL_ZFORMAT=float`, `PS2X_GL_FBREAD_SPLIT=0`) and a copy of the owner's installed 0.1.4 runtime (`C:\T4`, read
only) all match the CPU renderer like at native (Building B mean 174-176 pixels a picture, Shinjuku A 454-582); 0.1.4
gives byte-identical pictures to the 0.1.5 renderer with 99d off (301 of 301). Per game frame, the samples the
Ad-blend draws write (`PS2X_GL_GLASS_LOG=1`, an occlusion query per draw, summed per back -> display copy) never drop
for one frame (8,340 frames Shinjuku A, 0 drops). A live window capture (PrintWindow, ~28 pictures a second for 15 s
of the Shinjuku A fight) shows the glass in every picture. So the owner's flicker was not reproduced by these captures
either; it needs his own capture of the moment (stage, time, a phone video is enough).

Next test for the glass report: the player's GPU, a screenshot or short video of the moment, and the same moment with
`PS2X_GL_FBREAD_SPLIT=0` and with `PS2X_GL_ZFORMAT=float` (99d's switches: if the picture then changes, the report is
the overlapping-triangle or the depth path). Once the OpenGL 3.3 path (99l, branch t4-gl33-020) is in a build,
`PS2X_GL_TEXTURE_BARRIER=0` (copies instead of the texture barrier) tells whether the driver's barrier is the cause.

## What was wrong and what changed

### 1. Interlace lines -> the game's own progressive mode (runtime/tekken4_overrides.cpp)
The US game runs NTSC interlaced in FRAME mode: it draws a 640x448 frame, and its vsync handler (0x22a178) copies the
even or odd lines (CSR.FIELD) into a 224-line display buffer; the runtime showed that field line-doubled with a
one-line field offset (patches 03/06): visible line structure and edge flicker. The ELF already has the 480p path
(the PAL release offers "Progressive Scan"): the video-mode setup `FUN_0022a598(keep, index)` takes entry `index` of
the 6-byte table at 0x31e970 (interlace, omode, double-buffer psm, display FBP):

| index | interlace | omode | psm | display FBP | copy packets (0x2ce550) |
|---|---|---|---|---|---|
| 0 | 0 | 2 NTSC | CT24 | 0xd2 | same both fields |
| 1, 2 | 1 | 2 NTSC | CT24 | 0xd2 (640x224 field) | even / odd lines (what the US game uses: index 1) |
| 3, 4 | 1 | 3 PAL | CT24 / CT16 | 0xd2 | per field |
| **5** | 0 | 0x50 DTV480P | CT24 | 0x8c (640x448) | **one packet, whole frame** |
| 6, 7 | 0 | 0x50 | CT16 | 0xd2 | 6: per field, 7: one |

`index` comes from the request table at 0x31e4e0 (request -> index) and is 1 for the US game. The override maps 1/2
to 5 (`TEKKEN4_PROGRESSIVE`, default on). Index 5 calls sceGsResetGraph(0, 0, 0x50, 1), sets the 480p flag
(0x1ccafb4: the vsync handler then toggles its "field" itself instead of reading CSR.FIELD, and the copy packet is
the same for both), builds a 640x448 CT24 display buffer and DISPLAY with DH 447, MAGH 1, SMODE2 2.
Second fix needed: sceGsResetGraph is the runtime's stub, which never wrote libgraph's sceGsGParam (0x3018c0:
interlace, omode, ffmode; the ELF data holds 1, 2, 1). FUN_0022a370 reads omode there and took the interlaced
double-buffer setup (SMODE2 3, DH 895: line doubling again). The override now stores the three values on reset
mode 0 like the real function (interlaced mode writes the values that were there anyway).
Game logic and timing: the vsync handler and the 60 Hz pacing are the same; only the display buffer, its copy packets
and the 480p flag differ (all in RDRAM, part of the state hash: both netplay peers must use the same mode, which
netplay forces). Rollback self-test with the final build: see "Checks".

### 2. Upscaling seams (PS2Recomp patch 70, docs\gfx\patches)
The game's full-screen pass copies the back buffer into the display buffer as 64-px wide sprite columns from X 64k to
64k + 63.5. The GS covers pixels 64k .. 64k + 63 (pixel n is covered when x0 <= n < x1) and the next column starts at
64k + 64; at scale n the GL quad covered host pixels only up to 64k + 63.5, so the host pixels of [63.5, 64) stayed
unpainted: a thin black line every 64 PS2 pixels through the picture and HUD (at 5x, 2 host pixels). In interlaced
mode the field copy's 16-row bands added steps every 32 output lines.
Fix (like PCSX2's "align sprite" for upscaled copies, done exactly): every sprite quad is snapped to the PS2 pixels the
GS covers, [ceil(x0), ceil(x1)), with the texture coordinates continued linearly to those edges (the same sampling
function, so native is unchanged: static menu frames are bit-identical with and without). Shared strip sides are now
found among the last 48 sprites of a batch (a copy drawn as columns of bands has its left neighbour several sprites
back) and the texture clamp opens there. With integer edges, fractional scales (1080p = 2.41x ...) are watertight.

### 3. PC options (PS2Recomp patches 71-73; patch 73 = fullscreen + aniso default 4)
- Internal resolution steps, `auto` from the monitor and the GL renderer (integrated graphics).
- Uploads into render targets at scales other than 1 (the intro movie writes its pictures straight into the back
  buffer): staged at native size and blitted filtered into the scaled target; before, the movie stayed black above
  native.
- FXAA / SSAA post passes in the GS presentation (`Present`): compose the display circuits at the internal
  resolution, FXAA, then an area resolve to the step's size; the window gets that picture (shared texture).
- Anisotropic taps, sharp 2D, bilinear filtering of the CLAMP region modes in the draw shader. The region modes
  (REGION_CLAMP / REGION_REPEAT, ~95% of the stage draws) were point sampled even when the game asks for bilinear;
  now they filter like the GS (the wrap applies to each of the four texels).
- The window draws the picture through a filter shader (area / sharp / bilinear / nearest); the shared picture used
  to be drawn nearest, so a picture larger than the window aliased.

### Why no MSAA
The GS emulation reads its render targets back in many ways: the destination colour in the shader for GS blends that
fixed-function blending cannot express, the destination alpha test (DATE) and Z kept in colour memory (texture
barrier feedback), sampling a target as a texture in another format (16-bit views, channel shuffles, CLUTs from
targets), and downloads to GS memory. With multisampled targets every one of these needs a resolve or per-sample
shading, and the GS's exact per-pixel results (shadow volumes, Z inversion passes) would change at edges. So the
`msaaN` values give the same sample count as supersampling (N samples per pixel, sqrt N per axis), which is exact
and works with every pass; FXAA is the cheap option.

## Checks (final build: t4-gfx 702a93a = t4-us 25265d7 + patches 70-73, RTX 3090, 2560x1440 monitor)

Every step, Story Battle Kazuya vs Paul on the beach (tools\gfx_sweep.ps1; fps = game frames per second over the fight
seconds 36..60; seams = mean |gradient| on the 64-column / 32-row page grid vs. elsewhere, equal = no lines). Sheets
`logs\gfx
es_<step>.png` (movie, menu, character select, fight, 1:1 HUD crop), numbers in `res_<step>.txt`.

| step | picture | fight fps (min) | seam grid vs elsewhere (cols / rows) | movie, menus, char select |
|---|---|---|---|---|
| lowest | 320x224 | 60.0 (59) | 20.3/18.5, 28.8/33.5 | ok |
| native | 640x448 | 60.0 (60) | 10.7/10.9, 20.4/21.2 | ok |
| 1080p | 1543x1080 | 60.0 (60) | 4.7/5.6, 12.3/11.9 | ok |
| 1440p | 2058x1440 | 60.0 (60) | 7.1/6.9, 11.9/11.9 | ok |
| 4k | 3086x2160 | 60.0 (60) | 2.7/3.1, 7.2/7.2 | ok |
| auto (= 1440p on this monitor) | 2058x1440 | 60.0 (59) | 6.1/7.0, 12.4/11.8 | ok |
| before (5x, old build, logs\scale5) | 3200x2240 | - | **161 / 4.4** (cols) | lines every 64 px |

Heaviest stage (Practice, Arena, sound on, tools\gfx_perf.ps1 -> perf_fight.ps1; AA fxaa, aniso 4):
native 60.0 (min 60), 1080p 60.1 (60), 1440p 60.0 (60), 4k 60.1 (59); integer scales with the build before the aniso
default change (aniso 8): 2x 60.0, 3x 60.0, 4x 59.8 (another game ran for a second), 4k 56.6 (aniso 8) -> 60.0 with 4.
Building (native) 56.5 fps as before these changes (EE-bound, docs\PERF.md). Raw tables: logs\gfx\perf	able.md.

Rollback self-test with the final build (p2c: TEKKEN4_RB_MODE=test, all cuts, mispredict, sound off; progressive on,
FXAA, aniso 4): **232 rollbacks, 514 re-simulated frames compared, 0 mismatches**, restores 232/232
(logs\perf
b\gfx_p2c, logs\gfx\perf
b_selftest.txt).

Native, static menu: identical pixels with and without the sprite snapping (PS2X_GL_SPRITE_SNAP=0).

Fullscreen: TEKKEN4_FULLSCREEN=1 gives a 2560x1440 borderless window and the fight still runs at 60 fps
(logs\gfx\sweep_final_1440p_*); GDI captures (PrintWindow, CopyFromScreen) of the fullscreen window come back black
(flip presentation of a window covering the monitor), so the fullscreen picture itself still needs a look by a person.

Evidence (logs\gfx\evidence): seams_5x_hud.png and seams_5x_vs_4k_mid.png (before/after crops of the old seam areas),
native_interlaced_vs_progressive.png (line doubling gone), hud_native_vs_4k_sharp.png (TEKKEN4_HUD=sharp at 4K with
ssaa1.5+fxaa), res_*.png per step, after_4k_sharp_ssaa_fxaa.png, final_1440p_fight_frame.png.

## Reproduce

Patches: docs\gfx\patches8..73 (against PS2Recomp t4-us 25265d7; checked: t4-us + 70..73 = the tree of t4-gfx);
the video-mode override as docs\gfx	ekken4_overrides-video-mode.patch (against HEAD of runtime	ekken4_overrides.cpp;
the same block is in the working copy next to the movie-audio edits).

```
:: build the graphics worktree (D:\tekken4-fork-gfx, branch t4-gfx) with the committed overrides + the video-mode override
::   (tools\gfx_stage.py stages HEAD's runtime\*_overrides.cpp plus the progressive block of the working copy)
:: every step: fight run (fps from TEKKEN4_PERF_LOG, seconds 36..60) + intro movie run, sheet + seam numbers
powershell -ExecutionPolicy Bypass -File tools\gfx_sweep.ps1
powershell -ExecutionPolicy Bypass -File tools\gfx_sweep.ps1 -Steps 1080p,1440p -Env "TEKKEN4_AA=ssaa2+fxaa" -Label _ssaa2
python tools\gfx_sheet.py <step> <fight run> <movie run> <out.png>   (Pillow + numpy: the system Python)
```
