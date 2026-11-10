# Tekken 4: direct-fight discovery and session results

2026-10-31. Source work for **SLUS-20328 v1.00 only**. Default-off diagnostics and an incomplete
online-session result are implemented; direct fight and a persistent game are plans.
2026-11-10: the rematch is asked in the game ("Rematch question in the game"), real-game pairs measured.
2026-11-04: online games boot straight to VS character select from the game's own scene state
(default on, real-game pairs: "Online boot: straight to VS select").
Nothing was built or run in this working copy. Existing documents report real-game tests elsewhere;
those reports are not new validation of these changes.

The owner reports about 20 seconds of boot for each opponent. Measure that separately from
loading, handshake and the first playable frame before claiming a saving. No T5DR code or address
was copied for this work. Its MIT direct-fight implementation was read for behavior and failures only.

## Evidence: what is known and what is missing

| Area | Evidence in this copy | What it proves / what it does not prove |
|---|---|---|
| Function catalogue | `config/ghidra_functions.csv`, e.g. entries for `FUN_00196940`, `FUN_001969f8`, `FUN_001e2cc0`, `FUN_001e2da0`, `FUN_001ec0a0`, `FUN_001ec350` | Function starts/ranges exist. Generic names do not identify a mode manager, round state, health or winner. |
| Main-loop observation | `runtime/tekken4_overrides.cpp`: `kSoundFrameCall = 0x100`, `g_frames`; `runtime/tekken4_rollback_overrides.cpp`: `boundary` | There is a host observation point for frame progress. The rollback VBlank boundary is the probe's clock, not a proven fight-update boundary. |
| Select availability | `runtime/tekken4_unlock_overrides.cpp`, discovery comments and `kAvailableCheck` | Roster/costume table `0x0030e100`: 112 records of 28 bytes, u16 fighter at +0, u16 costume at +2, availability callback at +24. `FUN_001e2da0` invokes the callback; `FUN_001e2cc0` builds the selectable mask at gp-0x52d4. These are roster metadata, not each side's committed battle selection. |
| Unlock/profile | Same file: callback `0x001ec350`, profile check `FUN_001ec0a0` | Availability depends on bit `<costume>` in byte `0x0036c2b8 + 0x60 + fighter`. The existing override returns 1 without modifying the profile. This is not a health, score, winner or mode field. |
| Mode manager / select transition | Found 2026-11-04: scene manager `FUN_001978d0`, record at `0x357d38` (see "Online boot") | Current/requested/previous scene and the MODE SELECT menu/cursor/game type are proven by probe runs and the online boot pairs. The teardown/setup contract for a direct fight (skipping select) is still TODO. |
| Round / winner / score | [MATCH_RESULT_T4.md](MATCH_RESULT_T4.md) (2026-11-04) | Round wins player +0x8E, rounds to win 0x357d74, the game's match decision 0x2a8bf8+0x2C (FUN_001bbe70 / FUN_001bbb28), proven in scripted fights. |
| Health | [MATCH_RESULT_T4.md](MATCH_RESULT_T4.md) (2026-11-04) | Player +0x6BC (16.16 fixed, 165.0 full), read by the round logic FUN_001bcb08; round timer 0x356064. |
| Broad search range | `runtime/tekken4_overrides.cpp`: existing debug RAM dump at `0x00300000..0x00500000` | This was a debug comparison range containing rodata/bss/buffers. It is not evidence that gameplay fields lie there. |
| Confirmed hash | `tekken4_rollback_overrides.cpp`: `npBoundary`, `hashSubmit`, `hashCollect`, `netHashOf` | Existing net hash jobs use snapshots whose earlier inputs are confirmed after pending corrections. A collected hash can lag the live frame. It is not necessarily the match-deciding hash or proof that the peer compared it. |
| Frame rate | Same file: `npFrameTiming`, `npSummary` | Host live-boundary rate is available. Resimulated boundaries are not new live frames; stalls and time-sync waits affect elapsed time. This is not displayed-picture FPS or fight-only FPS. |

Address warning: `docs/ROLLBACK_PLAN.md`, “Address caveat”, explicitly says older `FUN_` names in
comments/docs may still be PAL names, including the main-loop name `FUN_001969f8`. The CSV alone
does not repair a semantic label. Re-find callers/writers in the actual US build before treating any
such name as a mode-manager anchor. The unlock constants above are explicitly documented US
constants; no guessed gameplay address is published here.

## Online boot: straight to VS select

2026-11-04 (branch `t4-autovs`). Every netplay session (lobby match, Easy Launcher Host/Join,
`tools/net_play.ps1`) boots straight to **VS character select**; the players only pick fighters.
`TEKKEN4_NET_AUTO_VS=0` (Easy Launcher: untick "Start at VS character select"; `net_play.ps1 -NoAutoVs`)
gives the old manual menus. Both PCs must use the same setting: the HELLO fingerprint refuses a peer
with the other switch, bound or card mode ("AUTO_VS script/window differs").

### The game state it reads (US SLUS-20328 v1.00, found 2026-11-04)

Scene manager `FUN_001978d0` (getter `FUN_001978a0`, both read/write `lui 0x35` + `0x7D38`):

| Address | Meaning | Values seen |
|---|---|---|
| `0x357d38` | current scene | 0 boot, 5 Namco logo, 8 title, 1 (one frame) then 2 MODE SELECT, 7 VS character select, 6 Story's select, 4 the next mode's load/fight (VS) or Story's prologue |
| `0x357d3c` | requested scene | 14 = none; the manager moves it to current at the next update |
| `0x357d40` | previous scene | |
| `0x357d44` | phase inside the scene | resets to 0 at every scene change |
| `0x357724` | active menu in MODE SELECT | 1 = SET GAME DIFFICULTY (only shown when no save was loaded), 2 = the mode list, 0 after it |
| `0x357720` | that menu's cursor | mode list: 0 Story, 1 Arcade / Time Attack, 2 VS Battle, 3 Team, ... 8 Options |
| `0x2a8bf8` | game type, written by the mode list's confirm | 2 Story, 3 VS Battle |

Found with the read-only probe (below) over `.data`/`.sdata`/`.sbss`/the start of `.bss` and frame
shots of the same pair, then confirmed in the lifted code (the manager's store) and by the runs below.

### How it works

- Lockstep from the start until VS select shows (`TEKKEN4_NET_RBSTART` still sets the earliest
  rollback start, default 600). Every boundary is final in lockstep, so both PCs see the same state.
- Only the host's pad (P1) presses; P2 and both PCs' real pads/keyboards are neutral meanwhile.
- Every `max(24, input delay + 16)` target frames the host decides one press for 4 frames from the
  state at the boundary where that input is sampled: scene 5 or 8 -> Start; scene 2 with the difficulty
  prompt -> Start (keeps the default); scene 2 with the mode list -> Down / Up towards cursor 2, Cross
  on it; anything else -> nothing. A press that was not taken is simply decided again.
- Hand-over: at the first boundary with scene 7 and game type 3 (`NETAUTO_VS select f=...` in
  `rb_frames.log`, the same frame on both PCs) every input not yet sampled is normal input; test scripts
  only apply from there on. If no VS select by `TEKKEN4_NET_AUTO_VS_END` (default 3000 frames, ~50 s),
  `NETAUTO_VS timeout` names the scene/menu it stopped in and the players take over.
- Peer lost or handshake failed during the window: the session ends and the native pad comes back
  (unchanged from the earlier version).

### Memory card online (`TEKKEN4_NET_CARD`)

The runtime's memory card is `game\disc\mc0` next to the ELF, shared with offline play (the `mc0`/`mc1`
folders net_pair/net_play create in the run directory were never used). A save there changes the boot
path (no difficulty prompt; the old fixed script then walked into Story Battle and King's prologue,
run `av_save1`) and loads that player's options and records into the game: two PCs with different saves
would not start from the same state. Online games now use `mc0`/`mc1` in their working directory
(`session`, default): `net_play.ps1` and the lobby start every match in a new run directory, so both PCs
boot with an empty card. `TEKKEN4_NET_CARD=shared` keeps the game folder's card (both PCs then need the
same save). Characters are unaffected (`TEKKEN4_UNLOCK_ALL`).

### Timing

Boot to VS select (frame 241 at RTT 0-60, process start to select ~4-6 s) instead of ~1100 frames
(~19 s) with the old fixed script: Start at the Namco logo skips logo and title.
### Pairs (this PC, 2026-11-04, build `out\avs` id 237631523a2b1e8d, `tools/net_pair.ps1 -AutoVs`)

Each pair: two games over loopback with the in-process network simulator, host + join, P1/P2 confirm
fighter, handicap and stage with Cross after the hand-over (frames 1500/1700/1900), then pseudo-random
fight input from 2400; frame shots and the host's state probe show the screens. "Fight" = the VS load
scene (4) after select, then READY/FIGHT/KO/replay in the shots.

| Run | Path | Card | Mode | Select at (both) | Mismatching hashes | Fight |
|---|---|---|---|---|---|---|
| av_n1 | RTT 0 | session (empty) | rollback | f 241 | 0 / 119 | yes |
| av_n2_saved | RTT 0 | shared, existing save | rollback | f 241 | 0 / 89 | yes |
| av_m1_r17 | RTT 17 j3 | session | rollback | f 241 | 0 / 119 | yes |
| av_m1_r60l1 | RTT 60 j5 loss 1 % | session | rollback | f 241 | 0 / 119 | yes |
| av_m1_r150l3 | RTT 150 j5 loss 3 % | session | rollback | f 241 | 0 / 119 | yes |
| av_m1_r150l3sv | RTT 150 j5 loss 3 % | shared, existing save | rollback | f 241 | 0 / 119 | yes |
| av_m1_r250l5 | RTT 250 j10 loss 5 % (lock delay 10) | session | rollback | f 261 | 0 / 139 | yes |
| av_m1_ls_r100 | RTT 100 j5 | session | lockstep | f 241 | 0 / 119 | yes |
| av_m1_ls_r150sv | RTT 150 j5 loss 2 % | shared, existing save | lockstep | f 241 | 0 / 119 | yes |
| av_m1_ls_r0 | RTT 0 | session | lockstep | f 241 | 0 / 119 | yes |
| av_m1_r30 | RTT 30 j3 | session | rollback | f 241 | 0 / 119 | yes |
| av_m1_r150l3b | RTT 150 j5 loss 3 % | session | rollback | f 241 | 0 / 119 | yes |
| av_m1_r0sv | RTT 0 | shared, existing save | rollback | f 241 | 0 / 119 | yes |

13 of 13: both games at VS select at the same frame, 0 mismatching hashes, 0 NETDESYNC, a fight after.
Lockstep = `TEKKEN4_NET_RBSTART=1000000`. Rollback pairs had 4-505 rollbacks per side.

Refusals and the bound (`av_neg_*`): host on / joiner `TEKKEN4_NET_AUTO_VS=0` -> the two never connect
(protocol v5 with the fingerprint vs v1: both keep "waiting for the opponent's game to answer", no
explicit message: an older behaviour of the transport); session card vs `shared` -> `auto_vs_mismatch`
on both sides, "use the same settings on both PCs"; `TEKKEN4_NET_AUTO_VS_END=150` -> both
`NETAUTO_VS timeout f=150 ... (scene=2 menu=1 ...)`, players take over at 152, in sync.

Before (old fixed script, `av_disc1` / `av_save1`): fresh card reached select at ~1082 (18 s of
frames); with an existing save the same presses chose Story Battle and started King's prologue.

Not covered: two physical PCs (the owner's next test), physical pads pressed during the boot window
(the code returns before any device is sampled).

## Default-off read-only probe

The probe observes host boundaries and RDRAM only. It does not set modes, force health, select
fighters, inject pads or change the simulation. Candidate labels are hypotheses. Correlation in a
trace narrows the search; field writers and controlled gameplay changes must establish semantics.
The hook excludes logical re-simulation, including rollback tails that draw and tests that use
wrong input. Draw-cut state alone would not be a sufficient guard.

Use `TEKKEN4_RB_MODE=measure`, `TEKKEN4_RB_FRAMEHASH=0` and `TEKKEN4_STATE_PROBE=1` for the discovery run. The probe uses the existing rollback boundary hook and therefore requires an enabled rollback mode; the probe switch alone installs no hook. Unset or any other probe-switch value is off. The file is
`TEKKEN4_STATE_PROBE_FILE` or `t4_state_probe.log` in the run directory. It appends a new
`PROBE version=1` section for each process. Use a fresh path to simplify analysis.

No mode/round/health addresses are selected by default: none are proven. Optional environment lists
`TEKKEN4_STATE_PROBE_MODE`, `TEKKEN4_STATE_PROBE_ROUND` and `TEKKEN4_STATE_PROBE_HEALTH` accept
comma-separated `physical_address[:width]` hypotheses; width is 1, 2 or 4 bytes, default 4. These log
raw little-endian integers every observed frame. Labels do not make a hypothesis a known field.

Discovery ranges use `TEKKEN4_STATE_PROBE_RANGES=address:size,address:size`; physical addresses,
hexadecimal allowed, nonoverlapping, at most 64 ranges and 32 MiB total. The default
`0x300000:0x200000` follows the existing debug dump range only. `none` disables range scanning.
`0:0x2000000` covers all 32 MiB RDRAM when the maintainer needs broader discovery; it is expensive
and logs raw game memory, so keep this output outside the clean copy. Default coverage cannot
promise discovery of any gameplay field.

Each `F` row marks the sampled frame and host milliseconds since probe initialization, for correlation
with the observation sheet. `C` rows give category, address, byte width and raw value.
`B` rows contain baseline address/length/hex bytes; `D` rows contain changed 16-byte blocks in the
same format. Reconstruct the range by applying B/D records in order, then inspect bytes, words or
float interpretations offline. Every changed byte in a configured range is retained; this does not
prove its meaning. The first baseline can be large, and changed graphics/buffers can make logs
large. Scan/write overhead affects FPS; do not use a discovery trace as a performance benchmark.
Invalid configuration or output errors are reported to stderr and disable the probe. Rows show the first live visit, which may contain predicted input in netplay; corrected re-simulation is deliberately absent. These rows cannot establish a confirmed online result by themselves.

## Maintainer's probe run

Perform these steps in the real project's approved game setup, outside this clean copy. Do not put
game data, generated code, RAM dumps, BIOS, saves, keys or screenshots in this working copy.

1. Build the reviewed source in the real project. Record the exact US game/build identity, effective
   runtime switches, round/time settings, unlock setting and input configuration. Start with a local
   two-player VS observation run; network delay is an unnecessary discovery variable at this stage.
2. Enable the probe using the settings above and a fresh output path in the real run directory.
   Preserve the probe header and effective configuration with the trace. Start an observation timer
   when the probe enables and use the `F` elapsed-millisecond column to align observations.
   Set up an observation sheet: frame or host time, visible screen, both picks/costumes, stage,
   round counters, displayed health, action and expected result.
3. Hold at title, main menu, VS entry, each player's select/confirm and stage confirm long enough to
   distinguish stable state from transition state. Change one choice at a time. Include a cancel
   followed by confirm and mirror picks. Mark loading, intro, READY and first controllable frame.
4. In the first round leave both players idle, then land isolated known hits on P1 and on P2 with
   pauses between them. Observe visible damage and round reset. Avoid assigning semantics merely
   because a small value falls; animation, timer, HUD drain and unrelated counters also change.
5. Exercise pause/resume locally and mark the frames. Then win rounds on alternating sides to
   expose each score, round start, KO, replay, next-round load, final result and return to select.
   Obtain 3-0, 3-1 and 3-2 when rounds-to-win is 3; record the actual configured rule if different.
6. Include timeout with unequal health, timeout with equal health, and double KO where possible.
   Record draw behavior, score changes and whether a result flag remains set on select or rematch.
   A single ordinary KO cannot establish winner encoding or match completion.
7. Narrow candidate addresses, then follow their actual US writers/callers in Ghidra. Verify type,
   alignment, signedness/float encoding, pointer lifetime, P1/P2 mapping/stride and reset conditions.
   Separate current mode from requested mode; highlight/preview from committed selection; live HP
   from HUD smoothing; round win from match win. If the first run's coverage misses the fields,
   use its phase markers and writer investigation to configure the next run. Do not invent addresses.
8. Repeat the same transitions with probe OFF and ON. A real rollback self-test must remain at
   zero mismatches with sound enabled. In test/selfnet/net logs, verify that the probe has no rows
   for `R`/`W` passes and no duplicate rows produced by a corrected replay of a logical frame.
   Compare timing separately: logging overhead is not a performance improvement.
9. After the local map is proven, use two physical PCs. Force delayed-input KO undo, timeout,
   double KO, disconnect near KO, late hashes and rematch. A predicted KO must never commit a
   result or automatic skip. Pin the corrected deciding input prefix and compare the exact final
   boundary hash before a future verified result is published.

Keep a small evidence table per field: US build, physical address or pointer chain, width/encoding,
writers, P1/P2 mapping, trace frames for each controlled change and cases still untested. Promote a
candidate to a named runtime constant only after those checks. One well-annotated run can narrow
many candidates; it does not guarantee every semantic field has been found.

## Online-session result file

Since 2026-11-04 the online game writes the match result itself: see [MATCH_RESULT_T4.md](MATCH_RESULT_T4.md)
(addresses with their evidence, how a result is decided on confirmed frames, the file schema
`tekken4-online-session-v2`). Set `TEKKEN4_NET_RESULT=<path>` for an online process (unset, empty or `0` is off;
the parent directory must exist; one path per process). `TEKKEN4_NET_MATCH` names the lobby match in the file.
The session fields of v1 stay (`run_id`, `connected`, `local_slot`, `frame`, `final_hash`, `fps`, `reason`,
`reason_detail`, `reporting_finished`); `winner`/`score` are filled only when `match_result_proven` is true.

## Direct-fight plan after discovery

1. Map the real mode manager and its teardown/setup contract. Find committed fighter/model/costume,
   stage, rounds/options and ready/load completion state. Use the normal manager to release old scene
   resources. Do not call select setup repeatedly in place or write an unverified mode byte.
2. Define versioned setup negotiation: build/game identity, unique match/session IDs, concrete picks,
   stage, seed, round rules, input delay and online profile/options identity. Resolve random choices once
   from shared setup. Both sides validate and acknowledge before entering the fight.
3. Reach a proven ready boundary after movie/loader completion and before gameplay RNG/input begins.
   Slow loading must wait or abort explicitly; elapsed time and the current frame-600 boot threshold are
   not proofs that host decoders and asynchronous loads are quiescent.
4. Initialize synchronized input/hash epochs and RNG through traced T4 mechanisms. Match committed
   state on both peers before enabling rollback. Preserve the whole-RDRAM/EE-cycle hash contract;
   unexplained warm/cold differences must be explained, not hidden behind T5DR masks or address ranges.
5. Add confirmed-result policy, then symmetric pause/skip/rematch input rules. Commit actions only after
   the deciding input prefix is final; retract pending actions if rollback removes the KO. Keep menu
   controls usable and require fresh released/pressed transitions for automatic commands.
6. Accept only after repeated real matches across roster/stages, all score endings, asymmetric loads,
   random/mirror picks, reordered setup and early/late commands. Measure boot-to-ready and rematch-to-ready
   separately from fight pacing. Two PCs are required for network outcome acceptance.

## Rematch question in the game

2026-11-10 (branch `t4-ingame-rematch-018`). After an online match the game itself asks **Rematch?** over its
picture. Both players answer with the pad (or the keys bound to the same buttons). Yes from both: the next match
starts in the running game, with no new process, no new connection and no boot. A No from either side, or no
answer in time: both games end the session and close, and the launcher is back in the lobby. Until now the match
ended, the launcher closed the game and a rematch was a new process and a new session.

It is off unless the launcher starts the game with `TEKKEN4_INGAME_REMATCH=1`, and it is used only when the
opponent's game offers it too. Against an older game, or with the switch at 0, everything is as before.

### What the player sees

```
 REMATCH?                                            7
 You won.
 The opponent is deciding...        (green: "wants a rematch!", red: "does not want a rematch.")
 You want a rematch. Waiting for the opponent...      (after your yes)
 [==============================--------------]       (the time left; red for the last 3 s)
 (X) Cross: Rematch            (O) Circle: No thanks
```

- It opens 2 s after the deciding hit (120 frames) over the win pose and stays at most 7.5 s (450 frames).
- **Cross** = Rematch, **Circle** = No thanks, on this PC's own pad or on the keyboard keys bound to Cross and
  Circle. Other buttons do nothing. Buttons count from 0.7 s after it opens, and a button that was already held
  must be let go first, so mashing after the KO answers nothing by accident.
- One answer per player. A No ends the question at once. Yes + Yes: "Rematch! Get ready..." for 1 s, then both
  players have their pads again and the game goes on by its own VS flow (win pose, character select, fight). No
  rematch: the reason for 2.5 s, then the game closes.
- While the question shows, the game gets no pad input from either player (the answer buttons would otherwise
  pick fighters or skip the win pose). Nothing else of the match changes: rounds, sides, delay and names stay
  as the session started.
- English text only for now (the panel uses the runtime's built-in font).

### How both PCs get the same answer

The question is not a message and has no clock. It is a rule over data both games already share:

1. **The match end.** `tekken4_match::Tracker` decides a match on confirmed frames only (every input before
   them is known on both PCs), so both games see the same deciding frame `E`.
2. **The answers are pad inputs.** Netplay exchanges both players' pad state for every frame. The rule
   (`runtime/tekken4_rematch.h`, class `Question`) reads Cross and Circle from those exchanged inputs, on
   confirmed frames, in frame order: opens at `E + 120`, answers count from `E + 162`, the deadline is
   `E + 570`. The decision frame `D` is the first frame with a No, with two Yes, or the deadline (= no rematch).
   Same inputs, same rule: the same outcome on the same frame on both PCs. A lost packet only delays it.
3. **It is a sync point.** From the opening until the gate ends (`D + 61` for a rematch, `D + 151` otherwise)
   the frames run in lockstep (`npLockstepAt`): a frame runs only when the opponent's input for it is there.
   Nothing in the window is predicted, so no rollback can reach the question, and the next fight can only
   start after both games took the same decision. The 120 frames before the opening are far more than the
   largest prediction window (12) plus input delay, so the match end is always confirmed before any live
   frame reaches the question.
4. **Never in a re-simulated frame.** The rule's state lives outside the rollback snapshots and is advanced
   only at live frame boundaries, from confirmed inputs (`rmTick`). The only thing a re-simulated frame does
   is the same as a live one: `gated(frame)`, a function of the frame number, makes both pads neutral.
5. **The overlay is a picture only.** `tekken4_hud_overrides.cpp` `drawRematch` draws it in the host overlay
   layer of patch 88 (`ps2_host_overlay.h`: window pixels, after the game's picture, on the presenter thread)
   from a small state the game thread publishes at live boundaries. It reads no guest memory and writes
   nothing. State hashes are the same with and without it.

Timeout, in words: no decision by the deadline frame is "no rematch" on both PCs, on that frame. One Yes alone
is no rematch either.

### Both games must have it (and old builds keep working)

The transport got one optional packet, `PKT_FEAT` (type 6): what a game offers (bit 0 = the rematch question)
and, from the host, the verdict for the session. It is sent only by a game that has the switch on, next to
every PING from the connect on. The host decides once, together with the input delay
(`agreedFeatures() = mine & the peer's`); the joiner waits for the host's verdict as it waits for the delay
pick. A game that never sends one (an older build, or the switch off) gives verdict 0 after 400 ms. Older
builds drop unknown packet types, so the wire version and the HELLO are unchanged and an old and a new build
still connect; with verdict 0 the new game behaves exactly as the old one (no question, no lockstep window,
no neutral pads, the session does not end by itself). The log says which: `REMATCH question in the game: on|off`.

### Results, one per match

`tekken4_online_result.h` now keeps a list. Match 1 is `TEKKEN4_NET_RESULT` with the lobby id
`TEKKEN4_NET_MATCH`, as before. Match k >= 2 of the session is written to `<stem>-m<k><ext>` next to it
(`t4_result-m2.json`). Its lobby id is not known when the game starts: the launcher writes
`<stem>-next<ext>` (`{"index": 2, "match": "<id>"}`, id = letters, digits, `-`, `_`) when the lobby made the
rematch, and the game reads it at live frame boundaries (every 30 frames, host file I/O only). A match that
ended before its name arrived is held and written when it comes. Each file has two new fields:
`match_index` and `rematch` = `off` (no question in this session), `pending`, `rematch`, `declined`,
`timeout`. The session report ends with reason `rematch_declined` or `rematch_timeout` when the question
ended it. The session's own fields (`reason`, `frame`, `fps`, `final_hash`) are kept current in the newest
match's file; an earlier match's file keeps what they were when it was last written. The files are written, and
the `-next` file is read, by a thread of their own (`t4-result`): never on the game thread, where one write
stopped both games for up to seconds (see "Measured"). At process exit the queue is written out.

### Launcher and lobby

Same capability and default as T5DR: the launcher announces `ingame_rematch_v1` and starts the game with
`TEKKEN4_INGAME_REMATCH=1` unless its own switch `T4_INGAME_REMATCH=0` says no, and only if the game file
contains the marker `TEKKEN4_INGAME_REMATCH` (an older game does not). After the result it does not close the
game while `rematch` is `pending`. `rematch: rematch` -> each launcher sends its own vote
`rematch(match, accept=True, keep=True)`; the server answers both with `match_start {continue: true}` and the
launcher writes the `-next` file with the new match id. `declined` / `timeout` -> the vote is a decline, the
game closes by itself. If the server does not make the rematch (old server, vote too late, a set that starts
its own next game) the launcher closes the game and the players are in the lobby as before: the
leave-and-enter path stays the fallback everywhere.

| Switch | Default | |
|---|---|---|
| `TEKKEN4_INGAME_REMATCH` (game) | off | `1`: offer the question in a netplay session |
| `T4_INGAME_REMATCH` (launcher) | on | `0`: no cap, no game switch; the launcher asks as before |
| `T5L_INGAME_REMATCH` (server) | on | the server's own switch, as for T5DR |
| `TEKKEN4_REMATCH_TEST` (game, tests) | - | this side's answers per match: `y`, `n`, `-` (none), `m` (leave the script's input), optional `@frames` after the opening (default 90); e.g. `y,n@200` |

### Log lines (`rb_frames.log`)

`REMATCH question match=K end=E open=.. deadline=..`, `REMATCH decided match=K f=D outcome=rematch|declined|timeout
p1=yes@f p2=no@f gate_end=..`, `REMATCH go` (pads back), `REMATCH session end`, `REMATCH next` (lobby id taken),
`REMATCH aborted` (the opponent left during the question: "The opponent left", then the game closes).

### Tests

- `python -I tools/test_rematch_question.py` (`tools/rematch_question_test.cpp`): the rule without the game --
  both yes, one no, timeout, a yes on the deadline frame, the input lock, held buttons, yes+no together, and
  3,000 random mashing sessions fed to two "PCs" in different chunkings (same outcome, same frame); the
  per-match result files and the `-next` file.
- Real game pairs: see "Measured" below.

### Measured

2026-11-10, branch `t4-ingame-rematch-018`, runtime built from this branch on integ-015 (fc79730) with the
integ-015 game DLL. Two real games on one PC (host on processors 16-23, joiner on 24-31, below normal priority,
sound muted), the in-process network simulator at **150 ms round trip, +-5 ms jitter, 3 % loss** on both sides
unless the row says otherwise, 1 round to win, packets keyed. Scripted VS (Kazuya vs Paul, Laboratory), both pads
random from frame 2700; the answers come from `TEKKEN4_REMATCH_TEST` as pad presses on each side. "Lockstep" =
`TEKKEN4_NET_RBSTART=1000000`. Compared: the state hash of every 30th confirmed frame (host's log against the
joiner's), `NETDESYNC` lines, the `REMATCH` log lines, the result files.

| Run | Netcode | What happened | Hashes compared / different | Rollbacks host / joiner | End |
|---|---|---|---|---|---|
| a | rollback | match 1 -> host yes @4534, joiner yes @4674 -> rematch on frame 4674 -> match 2 in the same two games -> host no @7283, joiner yes @7193 -> declined on frame 7283 | 247 / 0 | 876 / 1,118 | both closed themselves on frame 7434, exit code 0 |
| b | lockstep | the same answers: host yes @4534, joiner yes @4674 -> rematch on frame 4674; host no @7283, joiner yes @7193 -> declined on frame 7283 | 247 / 0 | 0 / 0 | both closed themselves on frame 7434, exit code 0 |
| c | rollback | one side declines: host yes @4534, joiner no @4604 -> declined on frame 4604 | 158 / 0 | 543 / 507 | both closed themselves on frame 4755, exit code 0 |
| c | lockstep | the other side declines: host no @4574, joiner yes @4544 -> declined on frame 4574 | 157 / 0 | 0 / 0 | both closed themselves on frame 4725, exit code 0 |
| d | rollback | nobody answers: host no answer, joiner no answer -> time out on frame 4924 | 169 / 0 | 545 / 523 | both closed themselves on frame 5075, exit code 0 |
| d | lockstep | one yes, no second answer: host yes @4554, joiner no answer -> time out on frame 4924 | 169 / 0 | 0 / 0 | both closed themselves on frame 5075, exit code 0 |
| e | rollback | **integ-015 build hosts**, this build joins with the switch on: no question (`REMATCH question in the game: off`), the session plays on by the game's own flow as it always did | 303 / 0 | 1,627 / 1,593 | frame limit 9000 |
| e | rollback | this build hosts, **integ-015 build joins**: no question | 303 / 0 | 1,776 / 1,713 | frame limit 9000 |
| e | lockstep | this build hosts, integ-015 build joins: no question | 304 / 0 | 0 / 0 | frame limit 9000 |
| f | rollback | both pads mash at random through the question: host no @4524, joiner no answer -> declined on frame 4524 | 155 / 0 | 543 / 523 | both closed themselves on frame 4675, exit code 0 |
| g | rollback | this build on both sides, the joiner with `TEKKEN4_INGAME_REMATCH=0`: no question on either | 302 / 0 | 1,438 / 1,479 | frame limit 9000 |
| pictures | rollback, no simulator | as run a, the panel photographed on both games: host yes @4534, joiner yes @4674 -> rematch on frame 4674; host no @7283, joiner yes @7193 -> declined on frame 7283 | 247 / 0 | 0 / 239 | both closed themselves on frame 7434, exit code 0 |
| next file | rollback, 60 ms | as run a; the launcher's own function names match 2 (`-next` file) once match 1 says `rematch`: both games log `match 2 of the session is lobby match lobby-match-2` | 247 / 0 | 237 / 26 | both closed themselves on frame 7434, exit code 0 |
| 300 ms | rollback, 300 ms | as run a at 300 ms round trip (input delay 4): host yes @4534, joiner yes @4674 -> rematch on frame 4674; host no @7283, joiner yes @7193 -> declined on frame 7283 | 247 / 0 | 1,192 / 1,166 | both closed themselves on frame 7434, exit code 0 |

All 14 pairs: **3,255 compared state hashes, 0 different, 0 `NETDESYNC`**. The `REMATCH` lines are the same on both
games in every run (same decision frame, same answers, same end frame), and every result file agrees on both PCs
(match 1: P2 won 0-1, compared hash `a75ea53bce796700`; match 2: P1 won 1-0, `9f9e77025fb65cd9`; the same two
hashes in every run that got there, also against the integ-015 build). 20 games closed themselves with exit
code 0.

Pacing around the question (the presenter's vblank stamps, run a, 150 ms): the fight's last 600 frames at
59.8 frames a second, match end to opening 120 frames in 2.01 s, the question 200 frames in 3.47 s (one 0.17 s
gap), decision to pads back 61 frames in 1.02 s. The question's frames are lockstep, so each side samples its pad
`lockDelay` frames ahead inside the window (as the boot does); at 300 ms the same 200 frames took 3.30 s. Before
the result files went to their own thread, each file write stopped both games for 0.4-6.3 s at exactly these
points (two pairs at 150 and 300 ms on that build: match end to opening took 4.5 s and 9.6 s instead of 2 s).

One run that did not pass, one commit before the final build (the two start-up result writes did not wait for
their file there): a lockstep pair of run c whose host had another **IOP** state hash than every other game from
frame 30 on (`iop=1f3e...` instead of `e4ce...`). RAM hash and EE cycle were equal on all 157 compared frames
and both games took the same decisions on the same frames, but the session report closed as `desync` at frame
30, so no match result was written. Frame 30 is the boot, long before the question's code does anything. The
cause was not found. Seen once in about 90 pairs of this branch; not in 142 game logs of other branches' pairs
on integ-015, and not in 52 boot-only pairs (104 games) run on the final build to look for it. Open.

What these runs do not show: two physical PCs, a real lobby (the launcher's part is tested with a fake lobby
client and a fake game, and its file functions against the real game in the "next file" run), a human answering
with a pad, other fighters and stages (every run is the same scripted game), sessions with more than two
matches. Other agents' games ran on the same PC during most runs.

Known behaviour to decide on: a player who keeps mashing Circle (right kick) through the first 0.7 s declines
right after it (run f). T5DR's question has the same rule.

## Persistent game plan

A persistent process must distinguish **rematch within one session** from **a new opponent/session**.
The present T4 transport is process-lifetime oriented: `start()` returns when already running, worker
threads are detached, and `bye()` sends BYE but does not implement full reset/close. See
`runtime/tekken4_net.cpp` and `docs/ROLLBACK_NEXT.md`, “Persistent sessions”. Reusing the current
process without that work would reuse state that a new handshake must not inherit.

Add a bounded host command/state interface with monotonic request IDs and acknowledged idle/loading/
fighting/ended states. Before replacing an opponent, stop new hash work, drain active readers of rollback
slots, cancel waits, shut down/join or safely park socket workers, close the socket and discard delayed
packets. Use session generations to reject old worker completions. Reset keys, peer identity, nonces,
RTT/delay/lead/input/hash histories, pending results, cuts/mute/pacing and session options. Environment
settings cached at startup need an explicit per-session configuration source. Failure should produce an
incomplete result and a defined idle/restart outcome.

Find a canonical guest re-entry state by tracing T4 teardown. Never restore a raw snapshot of active
loader queues, busy flags or live host services. Prove warm-new-opponent state against fresh boot,
including first fight, scene changes, return-to-title and cancellation during load/resim/hash work.
Run many cycles and check resource/task counts, memory, sockets, worker lifetimes, matched hashes and
first-fight pacing. Recovering gracefully or restarting is preferable to reporting a fabricated win.

## T5DR lessons: failures to avoid, not T4 addresses

References below are the owner's read-only T5DR `docs/DIRECTFIGHT.md` and `src/directfight` files.
They are design evidence for T5DR only; they do not prove a T4 field or manager contract.

| T5DR evidence | Failure and lesson for the T4 plan |
|---|---|
| `DIRECTFIGHT.md:44-48,79-83,170-173` | Match IDs prevented stale/voided result reuse; netplay owned online result publication. An early score source always read zero. Read proven live counters, never synthesize score from winner or rounds-to-win. |
| `DIRECTFIGHT.md:38-42,157-164` | Random stage selection required shared resolution before hashed state. Negotiate concrete choices. |
| `DIRECTFIGHT.md:431-487`; `df_fight.cpp` match-end handling | Mashing after KO could auto-start an unauthorized fight with a random stage and desync. A predicted KO could be rolled back. Gate pad suppression/skips/results on a confirmed fresh decision; undo pending actions when the decision disappears. |
| `DIRECTFIGHT.md:544-635` | Persistent commands required acknowledgements, fresh session identity and real transport teardown. Played-versus-fresh state and cache-dependent loading caused mismatches. Separate new opponent from rematch and prove canonical warm start. |
| `DIRECTFIGHT.md:663-689,826-879` | Repeated title/select entry or reset during pending mode change corrupted resources; repeated select setup leaked preview/resource tasks and broke later restarts. Use actual teardown/rebuild through the game manager. |
| `DIRECTFIGHT.md:1510-1531,1621-1639` | Save/unlock grid differences changed cursor targets; saved Difficulty/Round Time leaked into battle state. Agree on effective online profile/options and exposed roster, rather than assuming matching binaries imply matching setup. |
| `DIRECTFIGHT.md:958-1003` | Broad snapshots restored async reader busy/queue state and could stall loading permanently. Exclude active host services, require quiescence and judge watchdogs by real progress as well as time. |

## Validation in this copy

Source inspection and a separate final-diff review only. No compiler, game, networking harness, build
script or runtime test was executed. A real build must check header staging and API compatibility.
A real game must prove all gameplay fields and transitions, probe exclusion during re-simulation,
result-file lifecycle/failure handling, unchanged rollback hashes and acceptable logging overhead.
Direct fight, trusted match results and persistent opponents are not working features claimed here.


