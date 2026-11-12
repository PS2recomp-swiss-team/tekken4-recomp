# Widescreen 16:9 (US build SLUS-20328)

Setting `TEKKEN4_WIDESCREEN` = **0** / 1 (also `on`, `16:9`); Easy Launcher: Settings, "Widescreen 16:9"; OpenRecomp:
Tekken 4 settings, Display, "Aspect ratio" 4:3 / 16:9. **F9** switches it while playing. Runtime patch 89.

What the player sees: fights (and every other scene with 3D) at 16:9 with a wider view: the sides show what lies
beyond the 4:3 picture. The HUD (life bars, timer, names) keeps its 4:3 shape in the middle. Menus, movies and
loading screens stay 4:3 with black bars at the sides. The window opens 16:9.

Online: each player picks their own. A 16:9 player and a 4:3 player play together; nothing of the setting reaches
the game's simulation (below), so there is no desync and no build difference.

## How it works: host side only (offline also the stage culling, below)

The game runs its own 4:3 code; no guest instruction, guest memory word, IOP state or EE cycle changes. All of it is
in the GS frontend (`GS::widescreenAdjust`, `gs_frontend.cpp`) and the window (`ps2_runtime.cpp`):

- **3D** (VU1 = GIF PATH1 draws into a 640-wide target): x squeezed to 3/4 around the screen centre. The 4:3 view then
  fills the middle 480 pixels of the target and the sides fill with geometry the game draws beyond the 4:3 edges.
  This works because the game's VU1 microprograms map their vertices straight to GS screen coordinates and clip
  only against the GS's 4096-unit guard band (the test after the perspective divide), not against the screen:
  the geometry beyond the 4:3 edges already reaches the GS, where the 640-pixel scissor used to drop it.
- **EE 2D** (PATH2/PATH3) into a target that holds 3D of this or the last picture: squeezed the same way. The HUD
  keeps its shape and place, the hit sparks the EE projects itself as sprites stay on the fighters.
- Not squeezed: draws that read a render target (frame-buffer format texture >= 512 texels wide whose base lies in a
  recent target: the back->display copy, post effects; they pass the "3D" mark on to their own target) and draws
  spanning the whole width or >= 400 lines (fills, fades, flashes; the game clears the screen with ten 64-pixel
  columns, which squeezed would leave the sides uncleared).
- **Window**: a latched picture whose display circuit or display source holds 3D of this or the last picture is
  shown at 16:9, anything else at 4:3. With shared GL presentation (no pixels read back) the targets come from the
  presentation request (display circuits, preferred display source).

`PS2X_WS_DEBUG=1` prints a `[ws]` line every 120 pictures (3D draws, squeezed 2D, skipped by reason, targets).

## Why not the PCSX2 patch's instruction words

The PCSX2 widescreen patch for SLUS-20328 (six words: the camera's and a second projection's aspect argument
0x216EA0 / 0x1F6BF8, a viewport width 0x18D408, a matrix builder 0x200D84..94) was tried first as runtime-switchable
guest instructions. Offline, same input script, words on vs off:

| part | first difference |
|---|---|
| guest RAM | frame 1056 (menus) |
| EE cycle at the frame boundary | frame 1862 |
| IOP state | frame 1890 |
| fighter blocks 0x2A95B0 / 0x2AA4D0 | +0xDA8 from the first fight frames, whole blocks by frame 4200: the fight diverged |

Cause: FUN_00182A80 projects each fighter with the camera matrix and stores the fighter's screen position
(`cvt.w.s`) at player +0xDA8 / +0xDAC; 0x1D2B04 / 0x1D2BD4 compare the two fighters' values and the camera code
(0x216500) reads them. A wider projection changes gameplay, and the extra visible geometry costs the EE ~5 ms per
fight frame. So the words would make a 16:9 and a 4:3 player desync. They are not used.

## Objects at the sides: the game's culling (offline: 16:9 culling; online: as before)

The game culls stage objects against its own 4:3 view, so at the 16:9 sides an object (railings, glass panes, shop
fronts, palm trees, booths, floor pieces) was drawn only while some of it was inside the 4:3 frustum: it appeared and
disappeared there as the camera moved (player report 0.1.5-beta: "glass and railings at the edges outside the 4:3 area";
Mall B/C railings, Shinjuku shop fronts).

Where it happens (t4-gfx-016, headless Ghidra): FUN_00181108 draws one stage object. It transforms the object's
bounding sphere into view space and tests it against the screen frustum planes at 0x2c67f0 (x, plane 0) and 0x2c6820
(y, plane 3): outside -> not drawn (the object's visibility byte is 0), inside -> 1, partly -> 2 (then the guard-band
planes at 0x2c6830 decide about clipping). The planes are rebuilt every frame by FUN_00200ed8 -> FUN_00200d58(640, 448,
focal length 0x2c6870): plane 0 = (1, 0, k, 0) / sqrt(1 + k^2) with k = 320 / focal. The same planes are also read by
FUN_00200f40 / FUN_00201130, which FUN_001b9e50 uses for the fighters; that is why the planes themselves are not changed.

`runtime/tekken4_overrides.cpp` (`stageObjectDraw`, `TEKKEN4_WS_CULL`, default on): offline, while widescreen is on, plane
0 holds k * 4/3 (the 16:9 view) only for the duration of FUN_00181108 and is put back right after it; the y plane, the
guard band and every other reader see the game's values. Log: `[tekken4] widescreen stage culling: ...`.

This is a guest change: the object's visibility byte, the VU1 packets and the EE time differ from a 4:3 game, so it is
**never active online** (`TEKKEN4_NET` set: the override is not even registered; both PCs simulate the game's own 4:3
culling whatever their aspect, as before). A 16:9 player and a 4:3 player still play together. Offline the fight itself
does not change (same KO frames and health, the 4:3 centre of every compared picture identical, see Measured), only what
is drawn at the sides. `TEKKEN4_WS_CULL=0` = the old 4:3 culling at 16:9.

The flicker of walls, door frames and booths on AMD in BOTH aspect ratios was a renderer bug: docs/GRAPHICS.md
"flicker on AMD" (patch 99d).

## Evidence

Offline (measure mode, same script, NETHASH every 30 frames, RDRAM dumps): widescreen on vs off: see the table in
"Measured" below. Netplay pairs on one PC (tools\net_pair.ps1, RTT 150, jitter 5, 3 % loss): see "Measured".

## Measured

(filled in by the runs below)

### 16:9 stage culling (t4-gfx-016, 2026-11-12)

Build: release-t4-016-dev ed81c81 runtime (PS2Recomp series up to 99n) + this override, the 0.1.5 game DLL; scripted VS
Kazuya vs Paul, both pads fuzzed from frame 2700, measure mode with the full state hash per frame, a picture every 10
or 30 frames from 3000 to 6000, RTX 3090, BelowNormal, LPs 16-23; runner and pictures in `D:\t4-night\w018\t4gfx-run`
(local, not in git).

| run | compared | result |
|---|---|---|
| 4:3, this build vs the base exe, Building B | 8,958 frames state hash, 301 pictures | 0 different, 301 byte-identical |
| 4:3, this build vs the base exe, Mall C | 9,000 frames, 301 pictures | 0 different, 301 byte-identical |
| 16:9, culling on vs `TEKKEN4_WS_CULL=0`, Building B | 301 pictures | 4:3 centre identical in 301 of 301; 261,080 pixels changed at the sides (statue base, wall, light beam appear) |
| same, Parking (Garage) | 301 pictures | centre identical 301/301; 628,474 side pixels (glass doors and lift at the left edge, was black) |
| same, Mall C (diag build, same override) | 101 pictures | centre identical 101/101; 89,893 side pixels (palm tree, railing posts) |
| same, Shinjuku B (diag build) | 101 pictures | centre identical 101/101; 95,177 side pixels (shop fronts left, booth right) |
| 16:9 culling on vs off, the fight itself | KO frames, winner, health | identical in all four stages (e.g. Building B KO at 4440 and 6139, Paul 41 / 135) |
| rollback pair, host 16:9 / joiner 4:3, RTT 60, jitter 5, 3 % loss, Mall, 6,000 frames | 199 hashes per side | 0 mismatches; both sides log "4:3 view (online ...)"; 782 rollbacks on the joiner, depth up to 9 |

The 16:9 game's state hash differs from the 4:3 game's (the visibility bytes and VU1 packets): that is why the
override is offline only. Pictures (old | new | changed pixels magenta): `D:\t4-night\w018\t4gfx-run\pics\fin_ws_*.png`,
`wsmall_*.png`, `wsshinb_*.png`.
