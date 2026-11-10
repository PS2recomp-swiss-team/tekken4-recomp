# Integration for the beta candidate (branch integration-beta-018)

2026-11-10. Base: `integ-015` at fc79730. Each branch is one merge commit (`--no-ff`); the merged branches are
unchanged. Nothing was pushed, tagged or released.

## Merges, in order

| # | Branch (head) | Merge commit | Conflicts | Tools suite after it |
|---|---|---|---|---|
| 0 | integ-015 (fc79730) | - | - | 183 OK (3 skipped) |
| 1 | perf-016 (94ba536) | 5205df0 | none | 183 OK (3 skipped) |
| 2 | toaster-018 (72cb20a) | c393222 | none | 183 OK (3 skipped) |
| 3 | honmaru-018 (8b2be09) | 4ff69c4 | none | 183 OK (3 skipped) |
| 4 | t4-ingame-rematch-018 (c5f83d4, 6 commits) | 4cdaeeb | none in the text; one test error, see below | 184: 1 error -> 184 OK (3 skipped) after bac9a2d |
| 5 | legal-audit-018 (0a3e4ef; ce6350c, feaab12, 0a3e4ef) | cac22ad | none | 197 OK (3 skipped) |

Suite: `python -B -m unittest discover -s tools -p "test_*.py"` with a venv of its own
(`D:\t4-night\w018\venv-int`, standard library only), never an installed launcher's Python.

## Decisions

1. **perf-016 and toaster-018.** toaster-018 is integ-015 + the perf-016 commit + one commit of its own, so merge 2
   only added docs/TOASTER.md, the README and PERF.md lines and patch 99h. No conflict with merge 1.
2. **Patch names.** No two patches collide: 99f (integ-015), 99g (perf-016), 99h (toaster-018). Nothing was
   renumbered and no old patch was edited. 99h is the last patch of the series. honmaru-018 and the rematch branch
   bring no patch (runtime/ and tools/ only).
3. **honmaru-018 and the rematch branch both changed** docs/MATCH_RESULT_T4.md and docs/status.md, and perf-016 and
   the rematch branch both changed runtime/tekken4_rollback_overrides.cpp. Git merged all three without a conflict;
   both sides are kept (the stage id of the confirmed card and the per-match result files; the 10 ms early rollback
   window and the rematch gate). The merged driver was built and run, see "Game pairs".
4. **Rematch question: the default is the agent's.** In the game it is off: `tekken4_rematch::wantedByEnv()` needs
   `TEKKEN4_INGAME_REMATCH=1` and a netplay session (`TEKKEN4_NET`), and the question is used only when the peer's
   game offers it too. Nothing in this repository sets the switch. The pair without the switch logs
   `REMATCH question in the game: off`.
5. **One fix after merge 4 (bac9a2d).** `test_release_catalogs` failed with "runtime/tekken4_online_result.h:
   personal or machine-specific path": a comment's file-name example was a drive path. The comment now uses a
   relative example; no code changed. The header is part of the build's code id, so the id differs from the rematch
   branch's own builds (it would anyway: other merged files are in it).
6. docs/status.md still says the rematch branch is "not merged" (the branch's own text, kept as it came); this
   file is the record of the merge.
7. **legal-audit-018 (merge 5), added later the same day.** The first integration left it out because the branch
   was still empty; it now has three commits (licence and content audit, packaging clean-up, the VU1 generator under
   GPL-3.0 with its author's permission). Merged whole, no conflict: the packaging clean-up keeps game pictures,
   internal logs and Vita modules out of the player zip, ships only the 14 loaded DLLs and adds the notices for the
   FFmpeg bundle (`tools/release_notices/`, `tools/release_payload.py`, `tools/test_release_cleanup.py`: 13 new
   tests). No player zip was built from the merged tree here.
8. **Known issue corrected.** The intro item said "rough music". What is wrong is the order: the intro's music
   starts before the intro video, sound and picture are not in sync. docs/KNOWN_ISSUES.md says so now, and the same
   words replace "rough" in README.md, docs/BETA_RELEASE_NOTES.md, docs/BETA_GO_NO_GO.md and
   docs/BETA_ANNOUNCEMENTS.md. The other known-issue items are unchanged. Whether the release build still shows it
   is a sound-on check on the owner's PC.

## Left out

- **Launcher part of the rematch** (OpenRecomp-FGC worktree `D:\t4-night\w018\fgc-rematch`, branch
  t4-ingame-rematch-018, uncommitted): it belongs to the launcher repository, not here. What it needs:
  - committed there: new `openrecomp/t4_rematch.py` and `tests/test_t4_ingame_rematch.py`, changes to
    `openrecomp/adapters/t4_online.py` (+162 lines), `tools/package_release.py` (ships `t4_rematch.py`),
    `docs/T4_ONLINE.md`, `CHANGELOG.md`;
  - a T4 game built from this branch (the launcher looks for the text `TEKKEN4_INGAME_REMATCH` in the game's
    program file);
  - a lobby server that offers `ingame_rematch_v1` (`T5L_INGAME_REMATCH`) and answers both votes with
    `match_start {continue: true}`;
  - the opponent's launcher and game having it too; a casual match outside a running set;
  - its default is ON (`T4_INGAME_REMATCH=0` turns it off): once that launcher ships, the question is on for
    players although the game's own default is off. That is a decision for the launcher's release.
- widescreen-edge-018 and playtime-old: not in the list for this integration.

## Game pairs (integrated build)

Runner built from the tree integ-015 + 99f + 99g + 99h with this branch's runtime/ (game-DLL mode, the perf-015
game DLL as in the branches' own proofs). Two games on one PC, 150 ms round trip, 5 ms jitter, 3 % loss, one pair at
a time under the shared heavy-job lock.

| Pair | Switch | Hashes compared / different | Result |
|---|---|---|---|
| rollback | none (default) | 301 / 0 | question off; 3 matches, result files equal on both; frame limit 9000 |
| rollback | `TEKKEN4_INGAME_REMATCH=1` both | 241 / 0 | yes/yes -> match 2 in the running game; no/yes -> both closed, exit 0 |
| lockstep | `TEKKEN4_INGAME_REMATCH=1` both | 241 / 0 | the same decisions on the same frames as the rollback pair |

Scripts and logs (local): `D:\t4-night\w018\int-run`, suite logs `D:\t4-night\w018\int-logs`.

## Not checked here

A full player build (lift + game DLL from this branch), the HON-MARU stage in a pair, the toaster stand-in
measurements with the merged driver, two physical PCs, a real lobby.
