# Fight speed in normal logs

Start and play normally. No environment variable or diagnostic setting is needed. During a fight the game writes
one `[fight-perf]` line about every 30 seconds, then an `event=end` line when that fight ends or the game closes
normally. A forced stop or crash can leave only the earlier interval lines.
The game thread samples counters and queues a record; a background writer formats the line and writes/flushes it.
The queue has a fixed limit. If output stops accepting records long enough to fill it, records can be dropped
and the writer reports the loss. File output latency itself is not bounded; it does not hold the game thread.

The small launcher keeps the last run in `logs\launcher\last_run.log`. Starting another run moves that log to
`logs\launcher\previous_run.log`, replacing the older previous run. Online runs forward these fight lines into
the same last-run log; their separate `NETSUMMARY` session statistics remain separate.

After closing the game, the small launcher's **Last run** area gives one sentence, for example:
"Fights ran at 87 % speed; processor work was the likely limit." It combines recorded fight windows by their
duration. A run without valid fight records says that fight speed was not recorded.

| Field | Meaning |
|---|---|
| `event`, `fight` | Interval or end record, and the fight number within this run |
| `seconds`, `frames` | Wall time and live game frames in this window; rollback replays are not extra live frames |
| `game_fps`, `game_speed` | Live game frames per second, and that rate as a percentage of 59.94 fps; 87 % means the game is running slower than full speed |
| `present_fps` | Pictures presented per second, including repeated pictures; this can stay near 60 while the game runs slower |
| `over20_pct`, `over33_pct` | Share of live frame intervals longer than 20 ms and 33 ms |
| `max_ms` | Longest live frame interval in this window |
| `stage`, `mode` | Stage and mode where known; otherwise `unknown` or a general offline/online label |
| `limit` | Likely busiest local component in a slow window: `EE` (game thread), `VU1`, `GS` (graphics front end), or `GL` (rendering thread); `mixed`/`unknown` gives no clear single component and `none` means near full speed |
| `ee_mcyc`, `vu1_mcyc`, `gs_mcyc`, `gl_mcyc` | CPU thread cycles per live frame, in millions, supporting that coarse diagnosis |

The intervals are separate: an end record covers only the tail after the last interval, not the whole fight again.
If there were no more frames after an interval, the end line is only an `empty_tail=1` marker with no new speed.
Startup, menus and loading outside the fight are excluded. A stall between live fight frames contributes to the
frame time. The old main-loop lines now say **since startup** and include menus/loading; use `[fight-perf]` for
fight speed.

Thread cycles indicate where local CPU work went. They do not measure GPU hardware use or prove the cause of an
online wait, driver stall or other slowdown. The launcher therefore says **likely** limit. A low game speed with
no clear component still needs the logs and a description of what happened. Slow online windows use
`limit=unknown`: the peer or network can hold a frame even when local processor work is low. Stage names are
currently reported only for the known VS stage selection; other modes leave the stage unknown.

After closing the game, press **Save problem report** in the small launcher's **Play offline** tab. The zip includes
the last-run log, the previous-run log if present, the build log if present, and a short summary. The same privacy
scrubbing removes common paths, addresses and credential-like records from each text file. The existing
`tools\collect_test_logs.ps1` collector also keeps the two launcher logs. Send the zip with the stage, mode and what
you noticed. Game data, saves and pictures are not included.
