# The HON-MARU stage (SLUS-20328)

2026-11-10. The US build has an eleventh VS/Practice stage, HON-MARU (Heihachi's hall, the Arcade boss stage). The
game unlocks it when TEKKEN FORCE is cleared. `runtime/tekken4_unlock_overrides.cpp` puts it on the stage select
without the save, like the fighters (`TEKKEN4_UNLOCK_ALL`, on by default).

## What the game has (headless Ghidra, `tools\ghidra_decomp.cmd`)

| What | Where | Notes |
|---|---|---|
| Stage names | `0x2c8748`, 26 pointers | ids 0..25 = the letters A..Z: 0 AIRPORT .. 9 ARENA, 10 STATUE, 16 HON-MARU, every other id "err(L)" .. "err(Z)" |
| Stage table | `0x2bc390`, 26 x 12 bytes | +0 variants, +4 callback of the Arcade order (FUN_001e9e28), +8 callback "on the stage select?" (FUN_001e9e60) |
| Select callbacks (+8) | ids 0..9 `0x1e9e98` (1), 11..15 and 17..25 `0x1e9ea0` (0), 10 `0x1e9ea8`, 16 `0x1e9ec8` | the last two read the save: bit `<id>` of the u64 at profile `0x36c2b8` + 0x58 (FUN_001ec0e8) |
| Card list | FUN_001e3618 (VS), FUN_001e5768 (Practice) | every id whose callback answers 1, then the random card `0x1a`; list `0x36c424`, count `0x36c498`, cursor `0x36c490`, random card's index `0x36c420` |
| Card picture | FUN_0027f788, table `0x32dbd0` | id 16 has its own picture (0x1c4); ids 10..15 share one |
| Unlock | FUN_001ec3b0 sets bit 16 | called by FUN_001e9808 (result handler of game mode 9 = TEKKEN FORCE, when the last stage is cleared) and FUN_001be060 (the fight side of the same mode, stage counter `0x2a8c28` >= 3) |
| STATUE (id 10) | FUN_001ec400 would set bit 10 | nothing calls it and no unlock list holds a stage: not reachable in this build, left alone |
| Random draws | FUN_001e6fe0 (CPU/demo fights) | leaves id 16 out; the stage select's random card cycles over the whole card list, HON-MARU included when it is listed |

Music: the sound test table at `0x313040` has a HON-MARU track (0xe).

## What the override does

`0x1e9ec8` (the callback of id 16) answers 1. Nothing else changes: the save profile, the card list code and the
stage loading are the game's. The card order becomes AIRPORT .. ARENA, HON-MARU, random card (12 cards; 11 with
`TEKKEN4_UNLOCK_ALL=0` and no TEKKEN FORCE clear on the card).

- Offline: on with `TEKKEN4_UNLOCK_ALL` (default); `TEKKEN4_UNLOCK_ALL=0` = the game's rule (TEKKEN FORCE cleared).
- Online: the card list is guest RAM, so both PCs must build the same list. The stage is listed only when the game
  has a build id (`TEKKEN4_NET_BUILD` / `t4net_build.txt`): HELLO then refuses a peer with another build, i.e. every
  peer without the stage. Without a build id (tests) the game's rule applies; with the default session card (empty
  on both PCs) that means not listed on either side.
- Results: `stage` is the stage id of the confirmed card (16 for HON-MARU), `runtime/tekken4_match_state.h`. The
  lobby's stage names need an entry for id 16.

Scripts that count presses from the random card: Left once is now HON-MARU, Left twice ARENA
(`tools/run_fixed_fight.ps1`, `tools/perf_fight.ps1` know it; `-Stage honmaru`).

## Checked

Build: integ-015 fc79730 + this change, the scripted VS of the rollback harness (Kazuya vs Paul, P2 picks the stage
with Left once from the random card), muted, LPs 16-31, BelowNormal; other agents' games ran beside every run.

| Run | What | Result |
|---|---|---|
| hm_vs | offline VS (measure mode, both pads scripted) | stage line "HON-MARU" at frame 1990, the fight runs in the hall (frames 3000, 3600, 4200) |
| hm_off | the same with `TEKKEN4_UNLOCK_ALL=0`, empty card | Left once = ARENA: 11 cards, the game's rule |
| hm_r100 | rollback pair, RTT 100 jitter 3, 6000 frames, build id set | both PCs on HON-MARU; 199 compared hashes per side, 0 mismatching, last hash equal (f9a31d3e8e4a7e7a at 6030); rollbacks 76 host / 948 joiner (depth up to 9), no desync line |

`python -I tools/test_match_state.py`: card 10 of a 12-card list = stage 16, card 11 = random, the 11-card list as before.

Not checked: the Practice stage select (same callback and list code, FUN_001e5768, own card picture 0x1c4), a peer
without a build id on one side only, the stage's fps on its own (the runs shared their processors).

## How a player reaches it (checked 2026-11-12 on the published 0.1.5-beta through OpenRecomp-FGC 0.1.8)

Report: the owner did not find the stage in VS. Checked with the published files only (OpenRecomp-v0.1.8.zip, sha
170d9ac1..., and OpenRecomp-Tekken4-v0.1.5-beta.zip, built with the launcher's own Bauen in a scratch folder), started
through the launcher's own Play code (adapter `start()`), default settings (`TEKKEN4_UNLOCK_ALL=1` reaches the game:
the log says `HON-MARU stage unlocked (override of 0x1e9ec8)`). Pads scripted (`TEKKEN4_RB_MODE=measure`), frame dumps
with `TEKKEN4_RB_SHOTS`.

- **VS BATTLE: the stage is chosen by the 2P side.** After both fighters are picked, "SELECT A STAGE" stands under 2P
  and "PLEASE WAIT" under 1P, also when 1P confirmed last. 1P's Left/Right do nothing there. The stage is a name on a
  bar at the bottom right (no picture card); the starting entry is the random one, whose name keeps changing. From it,
  with the 2P pad: Left once = HON-MARU; Right goes AIRPORT A, BUILDING A, MALL A, JUNGLE, SHINJUKU A, BEACH A,
  LABORATORY, PARKING AREA, UNDERGROUND, ARENA, HON-MARU (11 presses), then random again. Confirmed with 2P's button:
  the match line says `stage=16` and the fight runs in the hall.
- **PRACTICE: 1P chooses** (picture card at the bottom left). From the random card Left once = the HON-MARU card;
  confirmed -> `stage=16`. (The Practice check that was open above is done.)
- So with one pad on 1P the VS stage cannot be moved; the random entry can land on HON-MARU by chance. A second pad
  (or the keyboard as 2P) chooses it, or use Practice.

Not the cause here, but seen in the 0.1.7 dev launcher's T4 folder on this PC (or017-dev\T4): it was replaced by a
v0.1.4 install on 2026-11-11 22:39 and built at 22:41; that program has neither HON-MARU nor the intro delay switch
(neither string is in its ps2EntryRunner.exe). A test started there shows 11 stages.
